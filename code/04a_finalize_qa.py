#!/usr/bin/env python3
"""Stage 4: freeze path-verified QA using the completed graph and canonical node table."""
import argparse, collections, json
from pathlib import Path
from cwq_common import *
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--qa',type=Path,default=Path('output/qa_temp/cwq_qa_nhop.csv'))
    p.add_argument('--seeds',type=Path,default=Path('output/seeds'))
    p.add_argument('--graph',type=Path,default=Path('output/link_prediction'))
    p.add_argument('--output',type=Path,default=Path('output/qa'))
    p.add_argument('--logs',type=Path,default=Path('logs'))
    a=p.parse_args(); log=logger('04_finalize',a.logs); log.info('Arguments: %s',vars(a))
    sstats=json.loads((a.seeds/'statistics.json').read_text())
    gstats=json.loads((a.graph/'statistics.json').read_text())
    if sha(a.qa)!=sstats['qa_sha256'] or sha(a.qa)!=gstats['qa_sha256']:raise ValueError('Temporary QA hash mismatch')
    if sha(a.seeds/'seed_triplets.txt')!=gstats['seed_sha256']:raise ValueError('Seed file hash mismatch')
    if sha(a.graph/'triplets.txt')!=gstats['triplets_sha256'] or sha(a.graph/'node_data.csv')!=gstats['node_data_sha256']:raise ValueError('Graph or node file hash mismatch')
    out=fresh(a.output)
    raw=read_csv(a.qa);byid={r['Reference-ID']:r for r in raw}
    if len(byid)!=len(raw):raise ValueError('duplicate question IDs')
    queries={i:parse(r) for i,r in byid.items()}
    paths=collections.defaultdict(list);seen=set();nodes=set();used=set()
    with (a.seeds/'reference_paths.jsonl').open(encoding='utf-8') as f:
        for line in f:
            rec=json.loads(line);qid=rec['Reference-ID'];q=queries[qid];ns=rec['Traversal-Nodes']
            if len(ns)!=q['hops']+1 or ns[0]!=q['source'] or ns[-1]!=rec['Answer-Entity'] or not all(MID.fullmatch(x) for x in ns):raise ValueError('invalid trajectory: '+qid)
            if q['cpos'] and ns[-1]==ns[q['cpos']-1]:raise ValueError('inequality violation: '+qid)
            if rec['Direction']!=directions(q) or rec['Rel-Key']!=q['rels'] or rec['Path']!=triples(ns,q['rels'],q['dirs']):raise ValueError('path/query mismatch: '+qid)
            k=(qid,tuple(ns))
            if k in seen:raise ValueError('duplicate trajectory: '+qid)
            seen.add(k);paths[qid].append(rec);nodes.update(ns);used.update(tuple(t) for t in rec['Path'])
    # Verify that the seed export and all instantiated paths are consistent, then
    # stream the final graph to check every seed edge is retained, without loading
    # the potentially large neighborhood graph in memory.
    def read_edges(path):
        with path.open(encoding='utf-8') as f:
            for line in f:
                t=tuple(line.rstrip('\n\r').split('\t'))
                if len(t)!=3:raise ValueError('malformed triple in '+str(path))
                yield t
    seed=set(read_edges(a.seeds/'seed_triplets.txt'))
    if seed!=used:raise ValueError('seed triples do not equal union of reference paths')
    missing=set(seed)
    for t in read_edges(a.graph/'triplets.txt'):missing.discard(t)
    if missing:raise ValueError(f'Final graph missing {len(missing)} seed triples')
    title={};aliases={}
    with (a.graph/'node_data.csv').open(encoding='utf-8',newline='') as f:
        for r in csv.DictReader(f):
            if r['MID'] in nodes:
                if r['MID'] in title:raise ValueError('duplicate MID in node data')
                title[r['MID']]=r['Title'];aliases[r['MID']]=r['Alias']
    if set(title)!=nodes:raise ValueError('path node missing from node_data')
    rows=[];excluded=[];changes=[];provenance=[]
    for r0 in raw:
        r=dict(r0);qid=r['Reference-ID'];q=queries[qid];gold=set(q['answers']);pp=paths[qid];found={x['Answer-Entity'] for x in pp}
        if not found or gold-found:
            excluded.append({'Reference-ID':qid,'SplitLabel':q['split'],'Reason':'no-entity-path' if not found else 'missing-released-answer','Missing-Released-Answers':js(sorted(gold-found)) if q['split']!='test' else ''})
            continue
        # Use all complete query-consistent entity answers. Original released
        # annotations are retained verbatim; test answers are not official gold.
        answers=sorted(found);m=q['source'];new=title[m]
        if new!=r['Source']:changes.append({'Reference-ID':qid,'MID':m,'Previous':r['Source'],'Title':new,'Field':'Source'})
        old_answer=dict(zip(json.loads(r['Answer-Entity'] or '[]'),json.loads(r['Answer'] or '[]')))
        for mid in answers:
            if mid in old_answer and old_answer[mid]!=title[mid]:changes.append({'Reference-ID':qid,'MID':mid,'Previous':old_answer[mid],'Title':title[mid],'Field':'Answer'})
            provenance.append({'Reference-ID':qid,'SplitLabel':q['split'],'Answer-Entity':mid,'Answer-Source':'graph-derived' if q['split']=='test' else 'released' if mid in gold else 'graph-additional'})
        r['Source']=new;r['Answer']=js([title[x] for x in answers]);r['Answer-Entity']=js(answers)
        r['Released-Answer-Entity']=r0['Answer-Entity']
        r['Path']=js([x['Path'] for x in pp])
        r['Path-Label']=js([[[title[h],rel,title[t]] for h,rel,t in x['Path']] for x in pp])
        r['Path-Count']=len(pp);r['Answer-Count']=len(answers)
        rows.append(r)
    if not rows:raise ValueError('no valid final QA')
    family=collections.Counter(r['Question-Family-ID'] for r in rows)
    for r in rows:r['Question-Family-Size']=family[r['Question-Family-ID']]
    # Preserve original temporary Question-Number (may have gaps) as stable ID.
    fields=list(rows[0]);write_csv(out/'cwq_qa_nhop.csv',fields,rows)
    for h in sorted({int(r["Hops"]) for r in rows}):write_csv(out/f'cwq_qa_{h}hop.csv',fields,[r for r in rows if int(r['Hops'])==h])
    for name,fn in [('sa',lambda n:n==1),('ma',lambda n:n>1)]:
        write_csv(out/f'cwq_qa_{name}_nhop.csv',fields,[r for r in rows if fn(r['Answer-Count'])])
    grouped=collections.defaultdict(list)
    for r in rows:grouped[r['Question-Family-ID']].append(r)
    write_csv(out/'cwq_question_families.csv',['Question-Family-ID','Question-Family-Size','SplitLabel','Question-Numbers','Reference-IDs'],
      ({'Question-Family-ID':f,'Question-Family-Size':len(rr),'SplitLabel':rr[0]['SplitLabel'],'Question-Numbers':js([int(r['Question-Number']) for r in rr]),'Reference-IDs':js([r['Reference-ID'] for r in rr])} for f,rr in sorted(grouped.items())))
    write_csv(a.logs/'04_exclusions.csv',['Reference-ID','SplitLabel','Reason','Missing-Released-Answers'],excluded)
    write_csv(a.logs/'04_canonicalization.csv',['Reference-ID','MID','Previous','Title','Field'],changes)
    write_csv(a.logs/'04_answer_provenance.csv',['Reference-ID','SplitLabel','Answer-Entity','Answer-Source'],provenance)
    stats={'temporary_questions':len(raw),'retained':len(rows),'excluded':len(excluded),'seed_triples_verified':len(seed),
        'families':len(family),'canonicalization_changes':len(changes),
        'by_split':{s:{'questions':sum(r['SplitLabel']==s for r in rows),'hops':dict(collections.Counter(int(r['Hops']) for r in rows if r['SplitLabel']==s)),
           'single_answer':sum(r['SplitLabel']==s and r['Answer-Count']==1 for r in rows),
           'multi_answer':sum(r['SplitLabel']==s and r['Answer-Count']>1 for r in rows),
           'paths':sum(r['Path-Count'] for r in rows if r['SplitLabel']==s)} for s in ('train','dev','test')}}
    for path in (out/'conversion_metadata.json',a.logs/'04_summary.json'):path.write_text(json.dumps(stats,indent=2)+'\n',encoding='utf-8')
    log.info('%s',json.dumps(stats))
if __name__=='__main__':main()
