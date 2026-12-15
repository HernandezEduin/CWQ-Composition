#!/usr/bin/env python3
"""Split finalized CWQ QA into navigation and supplementary tables, removing test instances whose exact question also occurs in train."""
import argparse
import collections
import csv
import hashlib
import json
import sys
from pathlib import Path

PRIMARY = [
    'Question-Number', 'Reference-ID', 'Question',
    'Question-Family-ID', 'Question-Family-Size', 'Source', 'Source-Entity',
    'Answer', 'Answer-Entity', 'Direction', 'Rel-Key', 'Hops', 'SplitLabel',
    'Path', 'Path-Count', 'Answer-Count',
]
SUPPLEMENT = [
    'Question-Paraphrased', 'Question-Machine', 'SPARQL', 'Answer-Annotations', 'WebQSP-Question',
    'Composition-Answer', 'Composition-Type', 'Released-Answer-Entity', 'Path-Label',
]

def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()

def write(path, fields, rows):
    with path.open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)

def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        r = csv.DictReader(f)
        return r.fieldnames, list(r)

def fresh(path):
    path.mkdir(parents=True, exist_ok=True)
    if any(path.iterdir()):
        raise ValueError(f'Directory must be empty: {path}')

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--qa', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--logs', type=Path, required=True)
    a = p.parse_args()
    csv.field_size_limit(sys.maxsize)
    fields, rows = read(a.qa)
    if not rows or set(fields or []) != set(PRIMARY + SUPPLEMENT) or len(fields) != len(PRIMARY + SUPPLEMENT):
        raise ValueError(f'Unexpected input schema: {fields}')
    ids = [r['Reference-ID'] for r in rows]
    if len(set(ids)) != len(ids) or len({r['Question-Number'] for r in rows}) != len(rows):
        raise ValueError('Nonunique question identifiers')
    # Audit original family integrity before any filtering.
    original_families = collections.defaultdict(list)
    bytext = collections.defaultdict(list)
    for r in rows:
        original_families[r['Question-Family-ID']].append(r)
        bytext[r['Question']].append(r)
    for family, rr in original_families.items():
        if len({r['SplitLabel'] for r in rr}) != 1 or any(
            int(r['Question-Family-Size']) != len(rr) for r in rr):
            raise ValueError(f'Inconsistent input family: {family}')
    input_count = len(rows)
    input_split = dict(collections.Counter(r['SplitLabel'] for r in rows))
    train_text = {r['Question'] for r in rows if r['SplitLabel'] == 'train'}
    removed = [r.copy() for r in rows
               if r['SplitLabel'] == 'test' and r['Question'] in train_text]
    removed_ids = {r['Reference-ID'] for r in removed}
    rows = [r.copy() for r in rows if r['Reference-ID'] not in removed_ids]
    if not rows:
        raise ValueError('No retained rows')
    # Preserve stable identifiers, but update family sizes for affected families.
    retained_sizes = collections.Counter(r['Question-Family-ID'] for r in rows)
    family_changes = []
    for family, rr in sorted(original_families.items()):
        new_size = retained_sizes[family]
        if new_size != len(rr):
            family_changes.append({'Question-Family-ID': family,
                                   'SplitLabel': rr[0]['SplitLabel'],
                                   'Original-Size': len(rr), 'Retained-Size': new_size})
    for r in rows:
        r['Question-Family-Size'] = str(retained_sizes[r['Question-Family-ID']])
    families = collections.defaultdict(list)
    flags = []
    dup = []
    path_flags = []
    totals = collections.Counter()
    for r in rows:
        families[r['Question-Family-ID']].append(r)
        n = int(r['Hops'])
        directions = json.loads(r['Direction'])
        relations = json.loads(r['Rel-Key'])
        paths = json.loads(r['Path'])
        answers = json.loads(r['Answer-Entity'])
        if not paths or not answers or len(paths) != int(r['Path-Count']) or len(answers) != int(r['Answer-Count']):
            raise ValueError(f'Missing evidence or inconsistent counts: {r["Reference-ID"]}')
        if len(directions) != n or len(relations) != n or not set(directions) <= {'->','<-'}:
            raise ValueError(f'Invalid directional chain: {r["Reference-ID"]}')
        if len({tuple(tuple(e) for e in path) for path in paths}) != len(paths):
            raise ValueError(f'Duplicate reference paths: {r["Reference-ID"]}')
        topic = r['Source-Entity']
        cycles = backtracks = 0
        endpoints = set()
        for i, path in enumerate(paths, 1):
            if len(path) != n:
                raise ValueError(f'Path length mismatch: {r["Reference-ID"]}')
            nodes = [topic]
            for (h, rel, t), d, expected in zip(path, directions, relations):
                cur, nxt = (h,t) if d == '->' else (t,h)
                if cur != nodes[-1] or rel != expected:
                    raise ValueError(f'Discontinuous path or relation mismatch: {r["Reference-ID"]}')
                nodes.append(nxt)
            endpoints.add(nodes[-1])
            cycle = len(set(nodes)) != len(nodes)
            back = any(nodes[j] == nodes[j+2] for j in range(len(nodes)-2))
            cycles += int(cycle)
            backtracks += int(back)
            if cycle or back:
                path_flags.append({
                    'Reference-ID': r['Reference-ID'], 'SplitLabel': r['SplitLabel'],
                    'Path-Index': i, 'Repeated-Entity': int(cycle),
                    'Immediate-Node-Backtrack': int(back),
                    'Traversal-Nodes': json.dumps(nodes, ensure_ascii=False),
                })
        if endpoints != set(answers):
            raise ValueError(f'Answer/path endpoint mismatch: {r["Reference-ID"]}')
        in_answers = topic in answers
        sole = in_answers and len(answers) == 1
        totals.update({'topic_among_answers': int(in_answers), 'topic_sole_answer': int(sole),
                       'questions_with_repeated_entity_paths': int(cycles>0),
                       'questions_with_immediate_node_backtrack': int(backtracks>0),
                       'repeated_entity_paths': cycles, 'immediate_node_backtrack_paths': backtracks,
                       'reference_paths': len(paths), 'qa_answer_pairs': len(answers),
                       'one_hop_questions': int(n==1)})
        flags.append({'Reference-ID': r['Reference-ID'], 'Question-Number': r['Question-Number'],
                      'SplitLabel': r['SplitLabel'], 'Hops': n,
                      'Topic-Is-Answer': int(in_answers), 'Topic-Is-Sole-Answer': int(sole),
                      'Repeated-Entity-Path-Count': cycles, 'Immediate-Node-Backtrack-Path-Count': backtracks,
                      'One-Hop': int(n==1), 'Cross-Split-Exact-Duplicate': 0})
    cross_ids = set()
    cross_groups = 0
    for q, rr in sorted(bytext.items()):
        if len({r['SplitLabel'] for r in rr}) > 1:
            cross_groups += 1
            for r in rr:
                cross_ids.add(r['Reference-ID'])
                entry = {k:r[k] for k in ('Question','Reference-ID','Question-Number','Question-Family-ID','SplitLabel')}
                entry['Decision'] = 'removed-test-duplicate' if r['Reference-ID'] in removed_ids else 'retained'
                dup.append(entry)
    for f in flags:
        f['Cross-Split-Exact-Duplicate'] = int(f['Reference-ID'] in cross_ids)
    for family, rr in families.items():
        if len({r['SplitLabel'] for r in rr}) != 1 or any(int(r['Question-Family-Size']) != len(rr) for r in rr):
            raise ValueError(f'Inconsistent family: {family}')
    if a.output.resolve() == a.logs.resolve():
        raise ValueError('Output and logs directories must differ')
    fresh(a.output)
    fresh(a.logs)
    primary = a.output/'cwq_qa_nhop.csv'
    supplement = a.output/'cwq_qa_supplementary.csv'
    write(primary, PRIMARY, rows)
    write(supplement, ['Reference-ID']+SUPPLEMENT, rows)
    for n in sorted({int(r['Hops']) for r in rows}):
        write(a.output/f'cwq_qa_{n}hop.csv', PRIMARY, (r for r in rows if int(r['Hops'])==n))
    for tag, condition in [('sa', lambda n:n==1), ('ma',lambda n:n>1)]:
        write(a.output/f'cwq_qa_{tag}_nhop.csv',PRIMARY,(r for r in rows if condition(int(r['Answer-Count']))))
    write(a.output/'cwq_question_families.csv',
          ['Question-Family-ID','Question-Family-Size','SplitLabel','Question-Numbers','Reference-IDs'],
          ({'Question-Family-ID':f,'Question-Family-Size':len(rr),'SplitLabel':rr[0]['SplitLabel'],
            'Question-Numbers':json.dumps([int(r['Question-Number']) for r in rr]),
            'Reference-IDs':json.dumps([r['Reference-ID'] for r in rr])}
           for f,rr in sorted(families.items())))
    write(a.logs/'04b_question_flags.csv', list(flags[0]),flags)
    write(a.logs/'04b_path_flags.csv',
          ['Reference-ID','SplitLabel','Path-Index','Repeated-Entity','Immediate-Node-Backtrack','Traversal-Nodes'],path_flags)
    write(a.logs/'04b_cross_split_duplicates.csv',
          ['Question','Reference-ID','Question-Number','Question-Family-ID','SplitLabel','Decision'],dup)
    write(a.logs/'04b_removed_test_duplicates.csv', fields, removed)
    write(a.logs/'04b_family_size_changes.csv',
          ['Question-Family-ID','SplitLabel','Original-Size','Retained-Size'], family_changes)
    if any(r['SplitLabel']=='test' and r['Question'] in train_text for r in rows):
        raise ValueError('Train-test exact duplicate survived')
    # Check lossless join of actual serialized output back to retained records with updated family sizes.
    _, pr = read(primary)
    _, sr = read(supplement)
    sm = {r['Reference-ID']:r for r in sr}
    if len(pr)!=len(rows) or len(sr)!=len(rows) or len(sm)!=len(rows) or any(
        dict(r, **sm[r['Reference-ID']]) != original for r,original in zip(pr, rows)):
        raise ValueError('Output join is not lossless')
    stats = {'input_sha256':sha(a.qa), 'primary_sha256':sha(primary),
             'supplementary_sha256':sha(supplement), 'retained':len(rows),
             'input_questions':input_count, 'input_by_split':input_split,
             'removed':len(removed),'removed_test_duplicates':len(removed),
             'affected_families':len(family_changes),'families':len(families),'by_split':dict(collections.Counter(r['SplitLabel'] for r in rows)),
             'cross_split_exact_duplicate_groups':cross_groups,
             'cross_split_exact_duplicate_instances':len(cross_ids),
             'retained_cross_split_exact_duplicate_groups':sum(
                 len({r['SplitLabel'] for r in rr if r['Reference-ID'] not in removed_ids})>1
                 for rr in bytext.values()),
             'lossless_join_verified':True, **dict(totals)}
    (a.logs/'04b_summary.json').write_text(json.dumps(stats,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(stats,indent=2))
if __name__ == '__main__':
    main()
