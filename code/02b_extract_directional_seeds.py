#!/usr/bin/env python3
"""02b: Re-extract observed traversal actions and pairs from verified Stage 2 references."""
import argparse
from cwq_common import *

def write_tsv(path, fields, rows):
    with path.open('w', encoding='utf-8', newline='') as f:
        w=csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerow(fields)
        w.writerows(rows)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--qa',type=Path,default=Path('output/qa_temp/cwq_qa_nhop.csv'))
    ap.add_argument('--seeds',type=Path,default=Path('output/seeds'))
    ap.add_argument('--output',type=Path,default=Path('output/seeds_directional'))
    ap.add_argument('--logs',type=Path,default=Path('logs'))
    a=ap.parse_args()
    log=logger('02b_directional_seeds',a.logs)
    log.info('Arguments: %s',vars(a))
    seedfile=a.seeds/'seed_triplets.txt'
    pathfile=a.seeds/'reference_paths.jsonl'
    seedstats=a.seeds/'statistics.json'
    meta=json.loads(seedstats.read_text(encoding='utf-8'))
    qa_hash=sha(a.qa)
    if qa_hash!=meta['qa_sha256']:
        raise ValueError('Temporary QA differs from Stage 2 input')
    qrows=[parse(r) for r in read_csv(a.qa)]
    qa={q['qid']:q for q in qrows}
    if len(qa)!=len(qrows) or len(qa)!=meta['qa_total']:
        raise ValueError('QA count mismatch or duplicate ID')
    native=set()
    with seedfile.open(encoding='utf-8',newline='') as f:
        for row in csv.reader(f,delimiter='\t'):
            if len(row)!=3 or not MID.fullmatch(row[0]) or not MID.fullmatch(row[2]):
                raise ValueError(f'Malformed seed triple: {row}')
            e=tuple(row)
            if e in native: raise ValueError(f'Duplicate native seed triple: {e}')
            native.add(e)
    if len(native)!=meta['distinct_seed_triples']:
        raise ValueError('Native seed count mismatch')
    native_nodes={v for h,r,t in native for v in (h,t)}
    if len(native_nodes)!=meta['seed_nodes']:raise ValueError('Seed node count mismatch')
    projected=set()
    directed=collections.Counter()
    pair_actions=collections.defaultdict(set)
    pair_occurrences=collections.Counter()
    pair_questions=collections.defaultdict(set)
    pair_splits=collections.defaultdict(set)
    split_paths=collections.Counter()
    split_questions=collections.defaultdict(set)
    split_steps=collections.Counter()
    seen_paths=set()
    with pathfile.open(encoding='utf-8') as f:
        for line_no,line in enumerate(f,1):
            if not line.strip():continue
            rec=json.loads(line)
            q=qa[rec['Reference-ID']]
            nodes=rec['Traversal-Nodes']; dirs=rec['Direction']; rels=rec['Rel-Key']
            if (rec['SplitLabel']!=q['split'] or dirs!=directions(q) or rels!=q['rels']
                or len(nodes)!=q['hops']+1 or nodes[0]!=q['source']
                or rec['Answer-Entity']!=nodes[-1]
                or not all(isinstance(v,str) and MID.fullmatch(v) for v in nodes)):
                raise ValueError(f'QA/reference mismatch at line {line_no}')
            if q['cpos'] and nodes[-1]==nodes[q['cpos']-1]:
                raise ValueError(f'Original inequality violated at line {line_no}')
            expected=triples(nodes,rels,q['dirs'])
            if expected!=rec['Path']:
                raise ValueError(f'Native triple orientation mismatch at line {line_no}')
            key=(q['qid'],tuple(nodes))
            if key in seen_paths:raise ValueError(f'Duplicate path at line {line_no}')
            seen_paths.add(key)
            split_paths[q['split']]+=1
            split_questions[q['split']].add(q['qid'])
            for i,(r,d) in enumerate(zip(rels,dirs)):
                e=tuple(expected[i])
                if e not in native:raise ValueError(f'Non-seed path triple at line {line_no}: {e}')
                projected.add(e)
                action=(nodes[i],r,d,nodes[i+1])
                pair=action[:3]
                directed[action]+=1
                pair_actions[pair].add(nodes[i+1])
                pair_occurrences[pair]+=1
                pair_questions[pair].add(q['qid'])
                pair_splits[pair].add(q['split'])
                split_steps[q['split']]+=1
    if projected!=native:
        raise ValueError(f'Directed projection does not reproduce native seeds: missing={len(native-projected)}')
    for split,stats in meta['by_split'].items():
        if split_paths[split]!=stats['path_count'] or len(split_questions[split])!=stats['with_path']:
            raise ValueError(f'Stage 2 reference coverage mismatch: {split}')
    both_directions={(h,r,'->') for h,r,t in native}|{(t,r,'<-') for h,r,t in native}
    observed=set(pair_actions)
    assert observed<=both_directions
    out=fresh(a.output)
    actionfile=out/'seed_directed_triplets.tsv'
    pairfile=out/'seed_directional_pairs.tsv'
    write_tsv(actionfile,['current_entity','relation','direction','next_entity'],
              sorted(directed))
    write_tsv(pairfile,['current_entity','relation','direction'],sorted(observed))
    fields=['current_entity','relation','direction','reference_action_count',
            'path_step_occurrences','question_count','splits']
    rows=[dict(current_entity=c,relation=r,direction=d,
               reference_action_count=len(pair_actions[(c,r,d)]),
               path_step_occurrences=pair_occurrences[(c,r,d)],
               question_count=len(pair_questions[(c,r,d)]),
               splits='|'.join(sorted(pair_splits[(c,r,d)])))
          for c,r,d in sorted(observed)]
    write_csv(out/'directional_pair_provenance.csv',fields,rows)
    write_csv(a.logs/'02b_directional_pair_provenance.csv',fields,rows)
    unused=[dict(current_entity=c,relation=r,direction=d) for c,r,d in sorted(both_directions-observed)]
    write_csv(out/'unused_reverse_pairs.csv',['current_entity','relation','direction'],unused)
    write_csv(a.logs/'02b_unused_reverse_pairs.csv',['current_entity','relation','direction'],unused)
    bynative=collections.Counter((c,r,n) if d=='->' else (n,r,c)
                                 for c,r,d,n in directed)
    summary=dict(qa_sha256=qa_hash,seed_sha256=sha(seedfile),
                 reference_paths_sha256=sha(pathfile),seed_statistics_sha256=sha(seedstats),
                 directed_triplets_sha256=sha(actionfile),directional_pairs_sha256=sha(pairfile),
                 native_seed_triples=len(native),seed_nodes=len(native_nodes),
                 reference_paths=len(seen_paths),path_step_occurrences=sum(directed.values()),
                 directed_seed_triplets=len(directed),
                 native_triples_observed_in_both_directions=sum(v==2 for v in bynative.values()),
                 directional_seed_pairs=len(observed),
                 forward_pairs=sum(d=='->' for c,r,d in observed),
                 backward_pairs=sum(d=='<-' for c,r,d in observed),
                 both_endpoint_policy_pairs=len(both_directions),
                 unobserved_pairs_removed=len(both_directions-observed),
                 missing_native_seed_triples=len(native-projected),
                 by_split={s:dict(paths=split_paths[s],questions=len(split_questions[s]),
                                  path_step_occurrences=split_steps[s]) for s in sorted(meta['by_split'])})
    for path in (out/'statistics.json',a.logs/'02b_summary.json'):
        path.write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    log.info('%s',json.dumps(summary))
if __name__=='__main__':main()
