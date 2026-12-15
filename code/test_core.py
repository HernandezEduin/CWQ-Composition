#!/usr/bin/env python3
"""Local grammar and QA finalization regression with synthetic seed/graph exports."""
import argparse, csv, json, subprocess, sys, tempfile
from pathlib import Path
from cwq_common import NS, FILTERS, parse_query, read_csv, sha, triples, directions, write_csv
ROOT=Path(__file__).resolve().parent
def call(d,script,*args):
    subprocess.run([sys.executable,str(ROOT/script),*map(str,args)],cwd=d,check=True)
def main():
    prefix=f'PREFIX ns: <{NS}>\nSELECT DISTINCT ?x\nWHERE {{\n'
    body='?c ns:r.a ns:m.start .\n?c ns:r.b ?x .'
    standard=prefix+'\n'.join(FILTERS)+'\n'+body+'\n}'
    manual='#MANUAL SPARQL\n'+prefix+body+' # valid inline comment\n}'
    assert parse_query(standard)['cpos']==2
    assert parse_query(manual)['cpos']==0
    one=prefix+'ns:m.one ns:r.one ?x .\n}'
    five=prefix+'ns:m.five ns:r.1 ?a .\n?a ns:r.2 ?b .\n?b ns:r.3 ?d .\n?d ns:r.4 ?e .\n?e ns:r.5 ?x .\n}'
    assert parse_query(one)['hops']==1
    assert parse_query(five)['hops']==5
    assert parse_query(five.replace('?e ns:r.5 ?x .','?e ns:r.5 ?f .\n?f ns:r.6 ?x .'))['hops']==6
    extra_nodes={'q4':['m.one','m.end'],'q5':['m.five','m.a','m.b','m.d','m.e','m.end']}
    extra_edges=[('m.one','r.one','m.end'),('m.five','r.1','m.a'),('m.a','r.2','m.b'),('m.b','r.3','m.d'),('m.d','r.4','m.e'),('m.e','r.5','m.end')]
    extra_titles=[(mid,mid) for mid in sorted({n for ns in extra_nodes.values() for n in ns}-{'m.end'})]
    try:parse_query(standard.replace('?c ns:r.b ?x .','?c ns:r.b ?x .\nORDER BY ?x'))
    except ValueError:pass
    else:raise AssertionError('unsupported query admitted')
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp);(d/'source').mkdir()
        def row(qid,query,split):
            r={'ID':qid,'webqsp_ID':'shared-webqsp-source','question':'question '+('q1' if qid=='q3' else qid),'machine_question':'machine',
               'webqsp_question':'base','compositionality_type':'composition','sparql':query}
            if split!='test':r['answers']=[{'answer_id':'m.end','answer':'Old End','aliases':['Other End']}]
            return r
        for split,rr in [('train',[row('q1',standard,'train'),row('q2',manual,'train'),row('q4',one,'train'),row('q5',five,'train')]),
                         ('dev',[]),('test',[row('q3',standard,'test'),row('q6',standard,'test')])]:
            (d/'source'/f'ComplexWebQuestions_{split}.json').write_text(json.dumps(rr))
        call(d,'01_prepare_qa.py')
        qa=d/'output/qa_temp/cwq_qa_nhop.csv';rows=read_csv(qa)
        assert len(rows)==6 and json.loads(rows[0]['Direction'])==['<-','->']
        assert rows[-1]['Answer-Entity']==''
        call(d,'02a_extract_seeds.py','--validate-only')
        # Simulate independently known exports to exercise stage 4 with no SQL dependency.
        seed=d/'output/seeds';graph=d/'output/kg_pre_cvt';seed.mkdir();graph.mkdir()
        records=[]
        for r in rows:
            q=parse_query(r['SPARQL'])
            for answer in (['m.end'] if r['Reference-ID'] in extra_nodes else ['m.end','m.extra']+(['m.c'] if not q['cpos'] else [])):
                ns=extra_nodes.get(r['Reference-ID'],['m.start','m.c',answer])
                records.append({'Reference-ID':r['Reference-ID'],'Direction':directions(q),'Rel-Key':q['rels'],'Answer-Entity':answer,'Traversal-Nodes':ns,'Path':triples(ns,q['rels'],q['dirs'])})
        seed_edges=sorted({tuple(t) for r in records for t in r['Path']})
        (seed/'reference_paths.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
        (seed/'seed_triplets.txt').write_text(''.join('\t'.join(t)+'\n' for t in seed_edges))
        (seed/'statistics.json').write_text(json.dumps({'qa_sha256':sha(qa)}))
        (graph/'triplets.txt').write_bytes((seed/'seed_triplets.txt').read_bytes())
        write_csv(graph/'node_data.csv',['MID','Title','Alias'],[{'MID':mid,'Title':title,'Alias':''} for mid,title in [('m.start','Start'),('m.c','Center'),('m.end','End'),('m.extra','Extra')]+extra_titles])
        (graph/'statistics.json').write_text(json.dumps({'qa_sha256':sha(qa),'seed_sha256':sha(seed/'seed_triplets.txt'),'triplets_sha256':sha(graph/'triplets.txt'),'node_data_sha256':sha(graph/'node_data.csv')}))
        call(d,'04a_verify_qa.py','--output','output/qa_verified')
        verified=read_csv(d/'output/qa_verified/cwq_qa_nhop.csv'); assert len(verified)==6
        assert all(x['Source']=='Start' for x in verified if int(x['Hops'])==2)
        assert [int(x['Path-Count']) for x in verified]==[2,3,1,1,2,2]
        assert len(read_csv(d/'output/qa_verified/cwq_qa_1hop.csv'))==1
        assert len(read_csv(d/'output/qa_verified/cwq_qa_5hop.csv'))==1
        assert all('End' in json.loads(x['Answer']) for x in verified)
        assert verified[-1]['Released-Answer-Entity']==''
        assert 'graph-derived' in (d/'logs/04_answer_provenance.csv').read_text()
        forbidden={'Question-Family-ID','Question-Family-Size','Question-Paraphrased','WebQSP-Question','Path','Path-Label'}
        assert not forbidden & set(verified[0])
        assert verified[0]['Reference-ID']=='q1' and verified[0]['WebQSP-ID']=='shared-webqsp-source'
        assert 'Paths' in verified[0] and 'Paths-Label' in verified[0]
        call(d,'04b_organize_qa.py','--qa','output/qa_verified/cwq_qa_nhop.csv','--output','output/qa_clean','--logs','logs/qa_clean')
        primary=read_csv(d/'output/qa_clean/cwq_qa_nhop.csv')
        supplement=read_csv(d/'output/qa_clean/cwq_qa_supplementary.csv')
        assert [r['Reference-ID'] for r in primary]==['q1','q2','q4','q5','q6']
        assert [r['Reference-ID'] for r in supplement]==[r['Reference-ID'] for r in primary]
        assert not forbidden & (set(primary[0]) | set(supplement[0]))
        assert 'Paths' in primary[0] and 'Paths-Label' in supplement[0]
        assert 'WebQSP-ID' in supplement[0] and 'WebQSP-ID' not in primary[0]
        assert not (d/'output/qa_clean/cwq_question_families.csv').exists()
        print('PASS: Python-only stages, CWQ identifiers, schema and duplicate handling (mock seed/graph outputs)')
if __name__=='__main__':main()
