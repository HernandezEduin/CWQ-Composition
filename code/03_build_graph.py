#!/usr/bin/env python3
"""Stage 3: build a seed-preserving native MID graph and resolve display labels."""
import argparse, glob, json, re
from pathlib import Path
from cwq_common import *
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--freebase',required=True,help='Quoted Parquet glob')
    p.add_argument('--seeds',type=Path,default=Path('output/seeds'))
    p.add_argument('--initial-nodes',type=Path,default=Path('output/qa_temp/node_data.csv'))
    p.add_argument('--output',type=Path,default=Path('output/link_prediction'))
    p.add_argument('--logs',type=Path,default=Path('logs'))
    p.add_argument('--hops',required=True,type=int,choices=(0,1,2),help='0=seed only; 1/2=incident-edge expansion from seed nodes')
    p.add_argument('--relation-scope',choices=('all','seed'),required=True,help='all MID-to-MID predicates, or seed predicates only')
    p.add_argument('--threads',type=int,default=8);p.add_argument('--memory',default='8GB')
    a=p.parse_args();log=logger('03_graph',a.logs);log.info('Arguments: %s',vars(a))
    import duckdb
    files=sorted(glob.glob(a.freebase))
    if not files:raise ValueError('No Freebase files')
    manifest=json.loads((a.logs/'02_freebase_manifest.json').read_text())
    current=[{'path':str(Path(f).resolve()),'bytes':Path(f).stat().st_size} for f in files]
    if manifest['files']!=current:raise ValueError('Freebase file paths/sizes differ from stage 2 manifest')
    out=fresh(a.output);scratch=out/'scratch';scratch.mkdir()
    db=duckdb.connect(str(scratch/'graph.duckdb'))
    db.execute(f'SET threads={int(a.threads)}')
    db.execute(f'SET memory_limit={sqlstr(a.memory)}')
    db.execute(f'SET temp_directory={sqlstr(scratch/"spill")}')
    db.execute('SET preserve_insertion_order=false')
    seeds=a.seeds/'seed_triplets.txt';raw=f'read_parquet({sqlstr(a.freebase)})'
    db.execute(f"""CREATE TABLE graph AS SELECT DISTINCT h,r,t FROM read_csv({sqlstr(seeds)},delim='\\t',header=false,
      columns={{'h':'VARCHAR','r':'VARCHAR','t':'VARCHAR'}},quote='',escape='')""")
    db.execute("CREATE TABLE seed_rel AS SELECT DISTINCT r FROM graph")
    db.execute("CREATE TABLE nodes AS SELECT h AS mid FROM graph UNION SELECT t AS mid FROM graph")
    db.execute("CREATE TABLE frontier AS SELECT mid FROM nodes")
    count=lambda table:db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
    initial={'triples':count('graph'),'nodes':count('nodes'),'relations':count('seed_rel')}
    if not initial['triples']:raise ValueError('Empty seed graph')
    stages=[dict(depth=0,**initial)]
    ns=sqlstr(NS); n=len(NS)+1
    # Restrict to entity IDs, not schema resources or literal metadata. Preserve all
    # native predicates of admitted edges and both incoming and outgoing edges.
    db.execute(f"""CREATE VIEW rdf_edges AS SELECT substring(subject,{n}) h,substring(predicate,{n}) r,substring(object,{n}) t
      FROM {raw} WHERE object_type='uri'
      AND starts_with(subject,{ns}) AND starts_with(predicate,{ns}) AND starts_with(object,{ns})
      AND regexp_full_match(substring(subject,{n}),'[mg][.][A-Za-z0-9_]+')
      AND regexp_full_match(substring(object,{n}),'[mg][.][A-Za-z0-9_]+')""")
    for depth in range(1,a.hops+1):
        # One scan of the full graph per expansion round, semijoin each endpoint.
        # A second round expands only newly discovered nodes.
        cond="AND r IN (SELECT r FROM seed_rel)" if a.relation_scope=='seed' else ''
        db.execute(f"""CREATE TABLE incident AS SELECT DISTINCT h,r,t FROM rdf_edges
          WHERE (h IN (SELECT mid FROM frontier) OR t IN (SELECT mid FROM frontier)) {cond}""")
        db.execute("CREATE TABLE new_edges AS SELECT * FROM incident EXCEPT SELECT * FROM graph")
        added=count('new_edges')
        db.execute("INSERT INTO graph SELECT * FROM new_edges")
        db.execute("DROP TABLE frontier")
        db.execute("""CREATE TABLE frontier AS SELECT mid FROM
          (SELECT h AS mid FROM new_edges UNION SELECT t AS mid FROM new_edges) EXCEPT SELECT mid FROM nodes""")
        db.execute("INSERT INTO nodes SELECT mid FROM frontier")
        stats={'depth':depth,'new_triples':added,'new_nodes':count('frontier'),'triples':count('graph'),'nodes':count('nodes'),
               'relations':db.execute('SELECT count(DISTINCT r) FROM graph').fetchone()[0]}
        stages.append(stats);log.info('%s',stats)
        db.execute('DROP TABLE incident');db.execute('DROP TABLE new_edges');db.execute('CHECKPOINT')
        if not stats['new_nodes']:break
    db.execute(f"COPY (SELECT h,r,t FROM graph ORDER BY h,r,t) TO {sqlstr(out/'triplets.txt')} (FORMAT CSV, DELIMITER '\\t', HEADER false)")
    # Official RDF English names take priority; deterministic lexicographic tie break.
    # Initial QA names are fallbacks, not evidence of a canonical Freebase name.
    db.execute(f"""CREATE TABLE initial AS SELECT * FROM read_csv({sqlstr(a.initial_nodes)},header=true,all_varchar=true)""")
    db.execute(f"""CREATE TABLE rdf_labels AS SELECT DISTINCT n.mid,substring(predicate,{n}) property,object label
        FROM {raw} rdf JOIN nodes n ON rdf.subject=concat({ns},n.mid)
        WHERE predicate IN ({sqlstr(NS+'type.object.name')},{sqlstr(NS+'common.topic.alias')})
        AND object_type='literal' AND lower(object_language)='en' AND object IS NOT NULL AND trim(object)<>''""")
    db.execute("""CREATE TABLE official AS SELECT mid,min(label) AS title,count(DISTINCT label) AS candidates
         FROM rdf_labels WHERE property='type.object.name' GROUP BY mid""")
    db.execute("""CREATE TABLE titles AS SELECT n.mid,
        coalesce(o.title,nullif(i.Title,''),n.mid) title,
        CASE WHEN o.title IS NOT NULL THEN 'freebase-en-name'
             WHEN i.Title IS NOT NULL AND i.Title<>n.mid AND i.Title<>'' THEN 'qa-fallback'
             ELSE 'mid-fallback' END AS method
        FROM nodes n LEFT JOIN official o USING(mid) LEFT JOIN initial i ON n.mid=i.MID""")
    db.execute("""CREATE TABLE alias_candidates AS SELECT mid,label FROM rdf_labels
         UNION SELECT n.mid,i.Title FROM initial i JOIN nodes n ON i.MID=n.mid WHERE i.Title IS NOT NULL
         UNION SELECT n.mid,a.label FROM initial i JOIN nodes n ON i.MID=n.mid,
                 UNNEST(string_split(coalesce(i.Alias,''),'|')) AS a(label)""")
    db.execute("""CREATE TABLE valid_aliases AS SELECT DISTINCT a.mid,a.label FROM alias_candidates a JOIN titles t USING(mid)
         WHERE a.label<>'' AND a.label<>t.title AND a.label<>a.mid""")
    def export(query,path):
        db.execute(f"COPY ({query}) TO {sqlstr(path)} (FORMAT CSV, HEADER true)")
    export("""SELECT mid AS MID,title AS Title,coalesce(aliases,'') AS Alias FROM titles
        LEFT JOIN (SELECT mid,string_agg(label,'|' ORDER BY label) aliases FROM valid_aliases
            WHERE NOT contains(label,'|') GROUP BY mid) a USING(mid) ORDER BY mid""",out/'node_data.csv')
    export("SELECT DISTINCT r AS RID,r AS Title FROM graph ORDER BY r",out/'relation_data.csv')
    export("SELECT mid AS MID,label AS Alias FROM valid_aliases WHERE contains(label,'|') ORDER BY mid,label",a.logs/'03_alias_delimiter.csv')
    export("SELECT t.mid AS MID,i.Title AS Previous,t.title AS Title,t.method AS Method FROM titles t JOIN initial i ON t.mid=i.MID WHERE t.title<>i.Title ORDER BY t.mid",a.logs/'03_title_changes.csv')
    export("SELECT mid AS MID,title AS Title,method AS Method FROM titles ORDER BY mid",a.logs/'03_title_provenance.csv')
    export("""SELECT r.mid AS MID,r.label AS Candidate,o.title AS Selected FROM rdf_labels r JOIN official o USING(mid)
        WHERE r.property='type.object.name' AND o.candidates>1 ORDER BY r.mid,r.label""",a.logs/'03_multiple_official_names.csv')
    export("""SELECT title AS Title,mid AS MID FROM titles WHERE title IN
        (SELECT title FROM titles GROUP BY title HAVING count(*)>1) ORDER BY title,mid""",a.logs/'03_title_collisions.csv')
    export("SELECT i.MID,i.Title FROM initial i LEFT JOIN nodes n ON i.MID=n.mid WHERE n.mid IS NULL ORDER BY i.MID",a.logs/'03_initial_nodes_absent.csv')
    summary={'seed_sha256':sha(seeds),'qa_sha256':json.loads((a.seeds/'statistics.json').read_text())['qa_sha256'],
        'graph_hops':a.hops,'relation_scope':a.relation_scope,'stages':stages,'triples':count('graph'),'nodes':count('nodes'),
        'relations':db.execute('SELECT count(DISTINCT r) FROM graph').fetchone()[0],
        'title_sources':dict(db.execute('SELECT method,count(*) FROM titles GROUP BY method').fetchall()),
        'triplets_sha256':sha(out/'triplets.txt'),'node_data_sha256':sha(out/'node_data.csv')}
    for path in (out/'statistics.json',a.logs/'03_summary.json'):
        path.write_text(json.dumps(summary,indent=2)+'\n')
    db.close();log.info('%s',json.dumps(summary))
if __name__=='__main__':main()
