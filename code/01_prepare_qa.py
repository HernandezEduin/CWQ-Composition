#!/usr/bin/env python3
"""Stage 1: immutable temporary QA and initial node vocabulary from CWQ source."""
import argparse, collections, json, re
from pathlib import Path
from cwq_common import *
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source',type=Path,default=Path('source'))
    ap.add_argument('--output',type=Path,default=Path('output/qa_temp'))
    ap.add_argument('--logs',type=Path,default=Path('logs'))
    ap.add_argument('--rog',type=Path,help='Optional CSV with id and JSON q_entity; display-label hints only')
    a=ap.parse_args(); log=logger('01_prepare',a.logs); out=fresh(a.output)
    log.info('Arguments: %s',vars(a))
    rows=[]; exclusions=[]; counts=collections.Counter(); names=collections.defaultdict(collections.Counter); aliases=collections.defaultdict(set)
    sources={}; seen=set(); rog={}
    if a.rog:
        for r in read_csv(a.rog):
            if r['id'] in rog: raise ValueError('duplicate RoG id')
            rog[r['id']]=json.loads(r['q_entity'])
        log.info('RoG hint file SHA256: %s',sha(a.rog))
    def add_name(mid,label,weight=1):
        if isinstance(label,str) and label.strip() and not MID.fullmatch(label.strip()):
            names[mid][label.strip()]+=weight;aliases[mid].add(label.strip())
    for split in ('train','dev','test'):
        matches=[a.source/f'ComplexWebQuestions_{split}.json',a.source/f'ComplexWebQuestion_{split}.json']
        files=[x for x in matches if x.exists()]
        if len(files)!=1: raise ValueError(f'Expected exactly one source file for {split}: {matches}')
        path=files[0];sources[split]={'file':str(path),'sha256':sha(path)}
        raw=json.loads(path.read_text(encoding='utf-8-sig'))
        log.info('%s: %d source rows',split,len(raw))
        for r in raw:
            qid=r['ID']
            if qid in seen:raise ValueError('duplicate source ID '+qid)
            seen.add(qid)
            if r['compositionality_type']!='composition':
                counts['non-composition']+=1
                exclusions.append({'Reference-ID':qid,'SplitLabel':split,'Reason':'non-composition','SPARQL':r['sparql']})
                continue
            counts['composition']+=1
            try:
                q=parse_query(r['sparql'])
                ans=r.get('answers') or []
                if split!='test' and (not ans or any(not MID.fullmatch(str(x.get('answer_id',''))) for x in ans)): raise ValueError('non-entity-or-missing-released-answer')
                if split=='test' and ans: raise ValueError('unexpected-test-answers')
            except ValueError as e:
                exclusions.append({'Reference-ID':qid,'SplitLabel':split,'Reason':str(e),'SPARQL':r['sparql']});continue
            mid=q['source']; answers={}
            for x in ans:
                m=x['answer_id'];answers.setdefault(m,x.get('answer') or m);add_name(m,x.get('answer'))
                aliases[m].update(y.strip() for y in x.get('aliases',[]) if isinstance(y,str) and y.strip())
            hint=rog.get(qid,[])
            if isinstance(hint,list) and len(hint)==1: add_name(mid,hint[0])
            rows.append({'Question-Number':len(rows)+1,'Question':r['question'],'Question-Paraphrased':js([r['question']]),'Question-Machine':r.get('machine_question',''),
              'Question-Family-ID':r['webqsp_ID'],'Question-Family-Size':0,'Source':mid,'Source-Entity':mid,
              'Answer':js(list(answers.values())) if split!='test' else '', 'Answer-Entity':js(list(answers)) if split!='test' else '',
              'SPARQL':r['sparql'],'Direction':js(directions(q)),'Rel-Key':js(q['rels']),'Hops':q['hops'],'SplitLabel':split,'Reference-ID':qid,
              'Answer-Annotations':js(ans) if split!='test' else '', 'WebQSP-Question':r.get('webqsp_question',''),'Composition-Answer':r.get('composition_answer',''),'Composition-Type':'composition'})
    if not rows:raise ValueError('no eligible QA')
    families=collections.Counter(r['Question-Family-ID'] for r in rows);fs=collections.defaultdict(set)
    mids={r['Source-Entity'] for r in rows}|{m for r in rows if r['Answer-Entity'] for m in json.loads(r['Answer-Entity'])}
    titles={m:sorted(names[m],key=lambda x:(-names[m][x],x.casefold(),x))[0] if names[m] else m for m in mids}
    node_rows=[]; pipe=[]
    for m in sorted(mids):
        aa=sorted((aliases[m]|set(names[m]))-{titles[m],m})
        pipe.extend({'MID':m,'Alias':x} for x in aa if '|' in x)
        node_rows.append({'MID':m,'Title':titles[m],'Alias':'|'.join(x for x in aa if '|' not in x)})
    for r in rows:
        r['Question-Family-Size']=families[r['Question-Family-ID']];fs[r['Question-Family-ID']].add(r['SplitLabel'])
        r['Source']=titles[r['Source-Entity']]
    if any(len(x)>1 for x in fs.values()):raise ValueError('cross-split family overlap')
    write_csv(out/'cwq_qa_nhop.csv',list(rows[0]),rows)
    write_csv(out/'node_data.csv',['MID','Title','Alias'],node_rows)
    write_csv(a.logs/'01_exclusions.csv',['Reference-ID','SplitLabel','Reason','SPARQL'],exclusions)
    write_csv(a.logs/'01_alias_delimiter.csv',['MID','Alias'],pipe)
    write_csv(a.logs/'01_title_candidates.csv',['MID','Title','Candidates'],({'MID':m,'Title':titles[m],'Candidates':js(dict(names[m]))} for m in sorted(mids)))
    stats={'source_files':sources,'retained':len(rows),'composition':counts['composition'],'excluded_composition':sum(r['Reason']!='non-composition' for r in exclusions),'non_composition':counts['non-composition'],
      'split_hops':{s:dict(collections.Counter(r['Hops'] for r in rows if r['SplitLabel']==s)) for s in ('train','dev','test')},'nodes':len(mids),'predicates':len({x for r in rows for x in json.loads(r['Rel-Key'])}),
      'exclusion_reasons':dict(collections.Counter(r['Reason'].split(':')[0] for r in exclusions))}
    (a.logs/'01_summary.json').write_text(json.dumps(stats,indent=2)+'\n',encoding='utf-8')
    log.info('%s',json.dumps(stats));log.info('Temporary QA and initial node table: %s',out)
if __name__=='__main__':main()
