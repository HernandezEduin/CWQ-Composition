#!/usr/bin/env python3
"""Extract ALL CWQ query-consistent entity paths from CleverThis/freebase Parquet.
Requires Python >=3.10, duckdb >=1.2. No network access during extraction.
The original QA is read-only. Output triples always use native RDF direction.
"""
import argparse
import collections
import csv
import json
import re
from pathlib import Path

from cwq_common import *
def read_qa(path):
    rows=[parse(r) for r in read_csv(path)]
    if not rows or len({r['qid'] for r in rows})!=len(rows):
        raise ValueError('Empty QA or duplicate Reference-ID')
    return rows

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--qa', type=Path, default=Path('output/qa_temp/cwq_qa_nhop.csv'))
    p.add_argument('--logs', type=Path, default=Path('logs'))
    p.add_argument('--freebase', help='Parquet glob, e.g. freebase/data/*.parquet')
    p.add_argument('--output', type=Path, default=Path('output/seeds'))
    p.add_argument('--threads', type=int, default=8)
    p.add_argument('--memory', default='8GB')
    p.add_argument('--materialize', action='store_true', help='Cache relation-filtered edges on disk')
    p.add_argument('--names', action='store_true', help='Extract English names and aliases of seed nodes')
    p.add_argument('--baseline', type=Path, help='Optional previous extraction directory containing reference_paths.jsonl')
    p.add_argument('--validate-only', action='store_true')
    a = p.parse_args()
    log=logger('02_seeds',a.logs); log.info('Arguments: %s',vars(a)); log.info('QA SHA256: %s',sha(a.qa))
    rows = read_qa(a.qa)
    predicates = sorted({r for q in rows for r in q['rels']})
    log.info('Validated %d queries, %d predicates',len(rows),len(predicates))
    if a.validate_only: return
    if not a.freebase: p.error('--freebase required unless --validate-only')
    import duckdb, glob
    files=sorted(glob.glob(a.freebase))
    if not files: raise ValueError('No Freebase parquet files matched')
    (a.logs/'02_freebase_manifest.json').write_text(json.dumps({'duckdb':duckdb.__version__,'files':[{'path':str(Path(f).resolve()),'bytes':Path(f).stat().st_size} for f in files]},indent=2)+'\n')
    out = a.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()): raise SystemExit(f'Output directory must be empty: {out}')
    scratch = out / 'scratch'; scratch.mkdir()
    db = duckdb.connect(str(scratch/'work.duckdb'))
    db.execute(f'SET threads={int(a.threads)}')
    db.execute(f'SET memory_limit={sqlstr(a.memory)}')
    db.execute(f'SET temp_directory={sqlstr(scratch/"spill")}')
    db.execute('SET preserve_insertion_order=false')
    db.execute('CREATE TABLE qa(qid VARCHAR, source VARCHAR, hops INTEGER, rels VARCHAR[], dirs BOOLEAN[], cpos INTEGER)')
    db.executemany('INSERT INTO qa VALUES (?,?,?,?,?,?)',
                   [(q['qid'],q['source'],q['hops'],q['rels'],q['dirs'],q['cpos']) for q in rows])
    uris = ','.join(sqlstr(NS+r) for r in predicates)
    raw = f'read_parquet({sqlstr(a.freebase)})'
    db.execute(f'''CREATE {'TABLE' if a.materialize else 'VIEW'} edges AS
        SELECT substring(subject,{len(NS)+1}) AS h,
               substring(predicate,{len(NS)+1}) AS r,
               substring(object,{len(NS)+1}) AS t
        FROM {raw}
        WHERE predicate IN ({uris}) AND object_type='uri'
          AND regexp_full_match(substring(subject,{len(NS)+1}), '[mg][.][A-Za-z0-9_]+')
          AND regexp_full_match(substring(object,{len(NS)+1}), '[mg][.][A-Za-z0-9_]+')
          AND starts_with(subject,{sqlstr(NS)}) AND starts_with(object,{sqlstr(NS)})''')
    if a.materialize: db.execute('CHECKPOINT')
    log.info('Edge source ready')

    # Group equivalent query structures; questions sharing a topic, ordered
    # predicates/directions and inequality-variable position have the same
    # formal answers. Expand once, then restore question-level provenance.
    db.execute("""CREATE TABLE patterns AS
        SELECT row_number() OVER (ORDER BY source,hops,rels,dirs,cpos) AS pid, *
        FROM (SELECT DISTINCT source,hops,rels,dirs,cpos FROM qa)""")
    db.execute("""CREATE TABLE membership AS
        SELECT q.qid,p.pid FROM qa q JOIN patterns p
        USING(source,hops,rels,dirs,cpos)""")
    n_patterns = db.execute('SELECT count(*) FROM patterns').fetchone()[0]
    log.info('%s distinct query structures',n_patterns)
    db.execute('CREATE TABLE state AS SELECT pid,[source] AS nodes FROM patterns')
    db.execute('CREATE TABLE pattern_paths(pid BIGINT,nodes VARCHAR[])')
    for depth in range(1,max(q['hops'] for q in rows)+1):
        db.execute(f"""CREATE TEMP TABLE requests AS
            SELECT s.pid,s.nodes,s.nodes[-1] AS cur,
                p.rels[{depth}] AS rel,p.dirs[{depth}] AS forward
            FROM state s JOIN patterns p USING(pid) WHERE p.hops >= {depth}""")
        db.execute("""CREATE TABLE next_state AS
            SELECT DISTINCT pid,nodes FROM (
                SELECT a.pid,list_append(a.nodes,e.t) AS nodes
                FROM requests a JOIN edges e ON e.r=a.rel AND e.h=a.cur WHERE a.forward
                UNION ALL
                SELECT a.pid,list_append(a.nodes,e.h) AS nodes
                FROM requests a JOIN edges e ON e.r=a.rel AND e.t=a.cur WHERE NOT a.forward
            )""")
        db.execute('DROP TABLE state')
        db.execute('DROP TABLE requests')
        # Apply ?x != ?c and the entity-only restriction exactly at the terminal
        # hop. The standard CWQ literal-language filter is true for URI answers.
        db.execute(f"""INSERT INTO pattern_paths
            SELECT s.pid,s.nodes FROM next_state s JOIN patterns p USING(pid)
            WHERE p.hops={depth} AND (p.cpos=0 OR s.nodes[-1]<>s.nodes[p.cpos])
              AND regexp_full_match(s.nodes[-1], '[mg][.][A-Za-z0-9_]+')""")
        db.execute(f"""CREATE TABLE state AS SELECT s.pid,s.nodes
            FROM next_state s JOIN patterns p USING(pid) WHERE p.hops>{depth}""")
        count = db.execute('SELECT count(*) FROM next_state').fetchone()[0]
        db.execute('DROP TABLE next_state')
        log.info('Depth %d: %s partial paths',depth,count)
        db.execute('CHECKPOINT')
    db.execute('DROP TABLE state')
    db.execute("""CREATE VIEW paths AS
        SELECT m.qid,p.nodes FROM pattern_paths p JOIN membership m USING(pid)""")
    db.execute("""CREATE TABLE seed_edges AS SELECT DISTINCT
        CASE WHEN q.dirs[i] THEN p.nodes[i] ELSE p.nodes[i+1] END AS h,
        q.rels[i] AS r,
        CASE WHEN q.dirs[i] THEN p.nodes[i+1] ELSE p.nodes[i] END AS t
        FROM pattern_paths p JOIN patterns q USING(pid),
            UNNEST(range(1,q.hops+1)) AS u(i)""")
    db.execute(f"COPY (SELECT h,r,t FROM seed_edges ORDER BY h,r,t) TO {sqlstr(out/'seed_triplets.txt')} (FORMAT CSV, DELIMITER '\t', HEADER false)")
    db.execute('CREATE TABLE seed_nodes AS SELECT h AS mid FROM seed_edges UNION SELECT t AS mid FROM seed_edges')
    db.execute('CHECKPOINT')

    byid = {q['qid']:q for q in rows}
    released = {q['qid']:set(q['answers']) for q in rows}
    # For the current CWQ input, only the test split has withheld answers.
    # An empty test annotation is unknown, never evidence of an empty gold set.
    def provenance(qid, answer):
        return ('graph-derived' if not released[qid] else
                'released' if answer in released[qid] else 'graph-additional')

    baseline = set()
    if a.baseline:
        with (a.baseline/'reference_paths.jsonl').open(encoding='utf-8') as f:
            for line in f:
                if not line.strip(): continue
                r=json.loads(line)
                qid=r['Reference-ID']
                if qid not in byid: raise ValueError(f'Unknown baseline question {qid}')
                if r.get('Path-Key', ''.join(d+r for d,r in zip(r.get('Direction',[]),r.get('Rel-Key',[])))) != byid[qid]['key']:
                    raise ValueError(f'Baseline Path-Key mismatch {qid}')
                baseline.add((qid,tuple(r['Traversal-Nodes'])))
    baseline_count=len(baseline)
    recovered=collections.defaultdict(collections.Counter)
    counts=collections.Counter()
    path_sources=collections.Counter()
    cur=db.execute('SELECT qid,nodes FROM paths ORDER BY qid,nodes')
    with (out/'reference_paths.jsonl').open('w',encoding='utf-8') as f:
        while batch := cur.fetchmany(10000):
            for qid,nodes in batch:
                q=byid[qid]; answer=nodes[-1]
                source=provenance(qid,answer)
                recovered[qid][answer]+=1; counts[qid]+=1
                path_sources[(q['split'],source)]+=1
                baseline.discard((qid,tuple(nodes)))
                record={'Reference-ID':qid,'SplitLabel':q['split'],'Direction':directions(q),'Rel-Key':q['rels'],
                        'Answer-Entity':answer,'Answer-Source':source,
                        'Traversal-Nodes':nodes,'Path':triples(nodes,q['rels'],q['dirs'])}
                f.write(json.dumps(record,ensure_ascii=False)+'\n')
    if a.baseline:
        with (a.logs/'02_baseline_missing_paths.jsonl').open('w',encoding='utf-8') as f:
            for qid,nodes in sorted(baseline):
                f.write(json.dumps({'Reference-ID':qid,'Traversal-Nodes':nodes})+'\n')

    # Preserve separate released, recovered, additional, missing and expanded sets.
    # Fields comparing with released annotations are blank for withheld test gold.
    def js(x): return json.dumps(sorted(x),ensure_ascii=False)
    with (out/'coverage.csv').open('w',encoding='utf-8',newline='') as f, \
         (out/'answer_provenance.csv').open('w',encoding='utf-8',newline='') as ap, \
         (a.logs/'02_answer_recovery.csv').open('w',encoding='utf-8',newline='') as lp:
        w=csv.writer(f)
        w.writerow(['Reference-ID','SplitLabel','Hops','Released-Answers','Recovered-Answers',
                    'Missing-Released-Answers','Path-Count','Status','Released-Answer-Status',
                    'Recovered-Released-Answers','Graph-Additional-Answers','Graph-Derived-Answers',
                    'Expanded-Answers','Graph-Answer-Count','Expanded-Answer-Count'])
        aw=csv.writer(ap); lw=csv.writer(lp)
        header=['Reference-ID','SplitLabel','Hops','Direction','Rel-Key','Answer-Entity','Answer-Source','Path-Count']
        aw.writerow(header);lw.writerow(header)
        for q in rows:
            qid=q['qid']; known=bool(released[qid]); gold=released[qid]; found=set(recovered[qid])
            missing=gold-found; extra=found-gold
            status=('no-path' if not found else 'partial' if missing else
                    'all-released-covered' if known else 'graph-derived')
            w.writerow([qid,q['split'],q['hops'],js(gold) if known else '',js(found),
                        js(missing) if known else '',counts[qid],status,'available' if known else 'withheld',
                        js(found&gold) if known else '',js(extra) if known else '',
                        js(found) if not known else '',js(gold|found),len(found),len(gold|found)])
            for answer in sorted(gold|found):
                source=provenance(qid,answer) if answer in found else 'released-missing'
                row=[qid,q['split'],q['hops'],js(directions(q)),js(q['rels']),answer,source,recovered[qid][answer]]
                aw.writerow(row)
                if source!='released': lw.writerow(row)

    if a.names:
        db.execute(f"""CREATE TEMP TABLE names AS
          SELECT DISTINCT n.mid, substring(predicate,{len(NS)+1}) AS property, object AS label
          FROM {raw} rdf JOIN seed_nodes n ON rdf.subject=concat({sqlstr(NS)},n.mid)
          WHERE predicate IN ({sqlstr(NS+'type.object.name')},{sqlstr(NS+'common.topic.alias')})
            AND object_type='literal' AND lower(object_language)='en' AND object<>'' """)
        db.execute(f"COPY (SELECT * FROM names ORDER BY mid,property,label) TO {sqlstr(out/'seed_node_names.csv')} (HEADER true)")
    summary={'qa_sha256':sha(a.qa),'qa_total':len(rows),'qa_processed':len(rows),'predicates':len(predicates),
             'distinct_query_structures':n_patterns,'include_unreleased':True,
             'answer_mode':'all-query-consistent-entity-answers',
             'distinct_seed_triples':db.execute('SELECT count(*) FROM seed_edges').fetchone()[0],
             'seed_nodes':db.execute('SELECT count(*) FROM seed_nodes').fetchone()[0],
             'by_split':{}}
    if a.names:
        summary['seed_nodes_with_english_name']=db.execute(
            "SELECT count(DISTINCT mid) FROM names WHERE property='type.object.name'").fetchone()[0]
    if a.baseline:
        summary['baseline_paths']={'total':baseline_count,'retained':baseline_count-len(baseline),
                                   'missing':len(baseline)}
    for split in sorted({q['split'] for q in rows}):
        qs=[q for q in rows if q['split']==split]; known=[q for q in qs if released[q['qid']]]
        ids=[q['qid'] for q in qs]; kids=[q['qid'] for q in known]; uids=[i for i in ids if not released[i]]
        summary['by_split'][split]={
            'processed':len(ids),'with_path':sum(bool(recovered[i]) for i in ids),
            'without_path':sum(not recovered[i] for i in ids),
            'released_answer_annotations_available':len(kids),
            'released_answer_annotations_withheld':len(uids),
            'all_released_answers_covered':sum(released[i]<=set(recovered[i]) for i in kids) if kids else None,
            'released_answers_total':sum(len(released[i]) for i in kids) if kids else None,
            'released_answers_recovered':sum(len(released[i]&set(recovered[i])) for i in kids) if kids else None,
            'missing_released_answers':sum(len(released[i]-set(recovered[i])) for i in kids) if kids else None,
            'questions_with_additional_answers':sum(bool(set(recovered[i])-released[i]) for i in kids) if kids else None,
            'graph_additional_answers':sum(len(set(recovered[i])-released[i]) for i in kids) if kids else None,
            'graph_derived_answers':sum(len(recovered[i]) for i in uids) if uids else None,
            'graph_answers_total':sum(len(recovered[i]) for i in ids),
            'expanded_answers_total':sum(len(released[i]|set(recovered[i])) for i in ids),
            'path_count':sum(counts[i] for i in ids),
            'released_path_count':path_sources[(split,'released')],
            'graph_additional_path_count':path_sources[(split,'graph-additional')],
            'graph_derived_path_count':path_sources[(split,'graph-derived')]}
    (out/'statistics.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    db.close()
    (a.logs/'02_summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    log.info('%s',json.dumps(summary))
    log.info('Scratch retained at %s',scratch)
    if a.baseline and baseline:
        raise SystemExit('WARNING: baseline paths missing; inspect logs/02_baseline_missing_paths.jsonl')

if __name__=='__main__': main()
