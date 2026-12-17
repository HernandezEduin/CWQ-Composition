#!/usr/bin/env python3
"""Add schema-confirmed CVT titles and synchronize finalized CWQ QA display labels."""
import argparse, collections, csv, glob, hashlib, json, logging, re, shutil, sys
from pathlib import Path
NS='http://rdf.freebase.com/ns/'

def sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()
def read(path):
    with open(path,encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f); return list(r.fieldnames or []),list(r)
def write(path,fields,rows):
    with open(path,'w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def js(obj): return json.dumps(obj,ensure_ascii=False,separators=(',',':'))
def q(x): return "'"+str(x).replace("'","''")+"'"
def fresh(path):
    path.mkdir(parents=True,exist_ok=True)
    if any(path.iterdir()): raise ValueError(f'Output directory must be empty: {path}')
def index(rows,key):
    m={r[key]:r for r in rows}
    if len(m)!=len(rows) or '' in m: raise ValueError(f'Invalid or duplicate {key}')
    return m

def label_type(t):
    # Preserve opaque type IDs; readable schema identifiers become labels.
    if t.startswith(('m.','g.')): return t
    return t.rsplit('.',1)[-1].replace('_',' ').title()

def enrich(nodes,types,mediators):
    output=[]; type_rows=[]; changes=[]; cvts=set(); counts=collections.Counter()
    for mid,r in nodes.items():
        ts=sorted(types.get(mid,set())); mt=sorted(set(ts)&mediators)
        old=r['Title']; new=old; unnamed=old==mid or not old.strip()
        if mt:
            cvts.add(mid)
            if unnamed:
                labels=list(dict.fromkeys(label_type(t) for t in mt))
                new=f'CVT ({"; ".join(labels)})'
        status='mediator-type-member' if mt else ('no-mediator-type-match' if ts else 'no-type-record')
        counts[status]+=1
        if new!=old: changes.append(dict(MID=mid,Previous=old,Title=new,**{'CVT-Types':js(mt)}))
        output.append(dict(r,Title=new))
        type_rows.append({'MID':mid,'Is-CVT':int(bool(mt)),'Type-Status':status,'Types':js(ts),'CVT-Types':js(mt)})
    return output,type_rows,changes,cvts,counts

def schema_id(value):
    """Normalize explicit Freebase schema IDs, not entity names or arbitrary keys."""
    if value is None: return None
    v=str(value).strip()
    if v.startswith(NS): v=v[len(NS):]
    elif v.startswith('/'):
        v=v[1:].replace('/','.')
    if v.startswith(('m.','g.')): return None
    return v if re.fullmatch(r'[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+',v) else None

def resolve_mediators(med, id_rows, raw_types, false=()):
    """Resolve explicit MID-to-schema mappings, canonicalize aliases, never infer from names."""
    aliases=collections.defaultdict(set)
    for mid,value in id_rows:
        if mid in med or mid in false:
            norm=schema_id(value)
            if norm: aliases[mid].add(norm)
    # Conflicting declarations are still conflicts after alias resolution.
    positives=set(med)|{x for t in med for x in aliases[t]}
    negatives=set(false)|{x for t in false for x in aliases[t]}
    if positives & negatives: raise ValueError('Conflicting mediator declarations after schema ID resolution')
    observed={t for ts in raw_types.values() for t in ts}
    canonical={}; audit=[]
    for t in sorted(med):
        options=sorted(aliases[t])
        # Prefer an explicitly mapped ID actually used by the RDF memberships.
        chosen=next((x for x in options if x in observed),options[0] if options else t)
        for alias in [t,*options]:
            if alias in canonical and canonical[alias]!=chosen:
                raise ValueError(f'Ambiguous mediator schema mapping: {alias}')
            canonical[alias]=chosen
        audit.append({'Mediator-ID':t,'Schema-IDs':js(options),'Canonical-Type':chosen,
                      'Raw-MID-Observed':int(t in observed),'Mapped-IDs-Observed':js([x for x in options if x in observed])})
    types={mid:{canonical.get(t,t) for t in ts} for mid,ts in raw_types.items()}
    return types,set(canonical.values()),audit,canonical

def extract_types(a,nodes,meta):
    import duckdb
    if sha(a.manifest)!=meta['freebase_manifest_sha256']: raise ValueError('Freebase manifest hash mismatch')
    manifest=json.loads(a.manifest.read_text())
    files=sorted(glob.glob(a.freebase))
    current=[{'path':str(Path(f).resolve()),'bytes':Path(f).stat().st_size} for f in files]
    if not files or current!=manifest['files']: raise ValueError('Freebase files differ from original manifest')
    scratch=a.logs/'scratch';scratch.mkdir()
    db=duckdb.connect(str(scratch/'types.duckdb'))
    try:
        db.execute(f'SET threads={a.threads}');db.execute(f'SET memory_limit={q(a.memory)}')
        db.execute(f'SET temp_directory={q(scratch/"spill")}')
        db.execute('SET preserve_insertion_order=false')
        db.execute('CREATE TABLE nodes(mid VARCHAR PRIMARY KEY)')
        # CSV import avoids per-node SQL inserts.
        db.execute(f"INSERT INTO nodes SELECT MID FROM read_csv({q(a.graph/'node_data.csv')},header=true,all_varchar=true)")
        raw=f'read_parquet({q(a.freebase)})'; pos=len(NS)+1
        hint=NS+'freebase.type_hints.mediator'
        logging.info('Extracting mediator schema declarations')
        db.execute(f'''CREATE TABLE hints AS SELECT DISTINCT substring(subject,{pos}) AS type_id,
            lower(trim(CAST(object AS VARCHAR))) AS value, object_type, object_datatype
            FROM {raw} WHERE predicate={q(hint)} AND starts_with(subject,{q(NS)})''')
        hint_rows=db.execute('SELECT * FROM hints ORDER BY type_id,value,object_type,object_datatype').fetchall()
        write(a.logs/'03d_mediator_hints.csv',['Type','Value','Object-Type','Datatype'],
              (dict(zip(['Type','Value','Object-Type','Datatype'],x)) for x in hint_rows))
        # RDF lexical booleans true/1. Require a literal, not a URI named true.
        med={t for t,v,ot,dt in hint_rows if ot=='literal' and v in ('true','1')}
        false={t for t,v,ot,dt in hint_rows if ot=='literal' and v in ('false','0')}
        if med & false: raise ValueError('Conflicting mediator declarations; inspect 03d_mediator_hints.csv')
        if not med: raise ValueError('No explicit mediator=true declarations found; inspect 03d_mediator_hints.csv')
        logging.info('Found %d mediator types; extracting KG entity memberships',len(med))
        db.execute(f'''CREATE TABLE memberships AS SELECT DISTINCT n.mid,substring(rdf.object,{pos}) AS type_id
          FROM {raw} rdf JOIN nodes n ON rdf.subject=concat({q(NS)},n.mid)
          WHERE rdf.predicate={q(NS+'type.object.type')} AND rdf.object_type='uri'
          AND starts_with(rdf.object,{q(NS)})''')
        types=collections.defaultdict(set)
        for mid,t in db.execute('SELECT mid,type_id FROM memberships').fetchall(): types[mid].add(t)
        if not types: raise ValueError('No type memberships found; inspect RDF encoding')
        # The RDF dump often declares mediators on schema MIDs but uses readable
        # dotted schema IDs in instance membership triples. Resolve explicit IDs.
        db.execute('CREATE TABLE hint_ids(type_id VARCHAR PRIMARY KEY)')
        db.executemany('INSERT INTO hint_ids VALUES (?)',[(t,) for t in sorted(med|false)])
        db.execute(f'''CREATE TABLE schema_ids AS SELECT DISTINCT h.type_id,rdf.object AS raw_id
            FROM {raw} rdf JOIN hint_ids h ON rdf.subject=concat({q(NS)},h.type_id)
            WHERE rdf.predicate={q(NS+'type.object.id')}
            AND rdf.object_type IN ('literal','uri') AND rdf.object IS NOT NULL''')
        ids=db.execute('SELECT type_id,raw_id FROM schema_ids ORDER BY type_id,raw_id').fetchall()
        write(a.logs/'03d_schema_id_records.csv',['Mediator-ID','Raw-ID'],
              ({'Mediator-ID':t,'Raw-ID':v} for t,v in ids))
        resolved,canonical_med,audit,alias_map=resolve_mediators(med,ids,types,false)
        write(a.logs/'03d_mediator_id_mapping.csv',list(audit[0]),audit)
        write(a.logs/'03d_mediator_types.csv',['Type','Display-Label'],
              ({'Type':t,'Display-Label':label_type(t)} for t in sorted(canonical_med)))
        raw_counts=collections.Counter(t for ts in types.values() for t in ts)
        write(a.logs/'03d_raw_type_memberships.csv',['Type','KG-Entities','Mediator-Match','Canonical-Type'],
              ({'Type':t,'KG-Entities':n,'Mediator-Match':int(t in alias_map),
                'Canonical-Type':alias_map.get(t,t)} for t,n in sorted(raw_counts.items())))
        direct=sum(bool(ts&med) for ts in types.values())
        matched=sum(bool(ts&canonical_med) for ts in resolved.values())
        diag={'raw_mediator_declarations':len(med),'mediators_with_schema_ids':sum(bool(json.loads(x['Schema-IDs'])) for x in audit),
              'raw_distinct_membership_types':len(raw_counts),'raw_direct_matches':direct,
              'resolved_canonical_mediator_types':len(canonical_med),'resolved_matched_entities':matched,
              'mediator_aliases':len(alias_map)}
        dump(a.logs/'03d_schema_resolution.json',diag)
        logging.info('Schema resolution: %s',diag)
        if not matched: raise ValueError('No CVT matches after explicit schema ID resolution; inspect 03d_schema_resolution.json, 03d_schema_id_records.csv and 03d_raw_type_memberships.csv')
        return resolved,canonical_med
    finally: db.close()

def synchronize(rows,titles,rel_titles,edges,cvts):
    updated=[]; changes=[]; roles=collections.Counter(); distinct_roles=collections.defaultdict(set)
    for orig in rows:
        r=orig.copy(); rid=r['Reference-ID']; topic=r['Source-Entity']; ans=json.loads(r['Answer-Entity']); paths=json.loads(r['Paths']); dirs=json.loads(r['Direction']); rels=json.loads(r['Rel-Key']); n=int(r['Hops'])
        if not paths or not ans or len(paths)!=int(r['Path-Count']) or len(ans)!=int(r['Answer-Count']) or len(dirs)!=n or len(rels)!=n: raise ValueError(f'Invalid QA counts: {rid}')
        r['Source']=titles[topic]; r['Answer']=js([titles[x] for x in ans]); labeled=[]; endpoints=set(); has_mid=False
        if topic in cvts: roles['topic_questions']+=1; distinct_roles['topic'].add(topic)
        ca=set(ans)&cvts
        if ca: roles['answer_questions']+=1; roles['answer_memberships']+=len(ca); distinct_roles['answer'].update(ca)
        for path in paths:
            if len(path)!=n: raise ValueError(f'Invalid path length: {rid}')
            current=topic; trail=[]; lp=[]
            for i,(h,rel,t) in enumerate(path):
                if (h,rel,t) not in edges or rel!=rels[i]: raise ValueError(f'Missing edge or relation mismatch: {rid}')
                d=dirs[i]
                if d not in ('->','<-'): raise ValueError(f'Unknown direction: {rid}')
                start,end=(h,t) if d=='->' else (t,h)
                if start!=current: raise ValueError(f'Broken traversal: {rid}')
                current=end;trail.append(end);lp.append([titles[h],rel_titles[rel],titles[t]])
            endpoints.add(current); labeled.append(lp)
            inter=[x for x in trail[:-1] if x in cvts]
            if inter: roles['paths_with_cvt_intermediate']+=1; roles['cvt_intermediate_occurrences']+=len(inter); distinct_roles['intermediate'].update(inter); has_mid=True
        if endpoints!=set(ans): raise ValueError(f'Path endpoints do not match answers: {rid}')
        if has_mid: roles['questions_with_cvt_intermediate']+=1
        r['Paths-Label']=js(labeled)
        changed=[k for k in ('Source','Answer') if (json.loads(orig[k])!=json.loads(r[k]) if k=='Answer' else orig[k]!=r[k])]
        if changed: changes.append({'Reference-ID':rid,'Changed-Fields':js(changed),'Old-Source':orig['Source'],'New-Source':r['Source'],'Old-Answer':orig['Answer'],'New-Answer':r['Answer']})
        updated.append(r)
    return updated,changes,dict(roles),{k:len(v) for k,v in distinct_roles.items()}

def finalize_paths(fields, rows):
    """Wrap all paths in a single group for MQuAKE-ST-compatible final QA."""
    names = {'Paths': 'Multi-Paths', 'Paths-Label': 'Multi-Paths-Label'}
    final_fields = []
    for name in fields:
        final_fields.append(names.get(name, name))
        if name == 'Paths':
            final_fields.append('Multi-Paths-Label')
    for row in rows:
        for old, new in names.items():
            row[new] = '[' + row.pop(old) + ']'
    return final_fields

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--freebase',required=True);p.add_argument('--manifest',type=Path,default=Path('logs/02_freebase_manifest.json'))
    p.add_argument('--graph',type=Path,required=True);p.add_argument('--qa-dir',type=Path,required=True);p.add_argument('--seeds',type=Path,default=Path('output/seeds'))
    p.add_argument('--output-graph',type=Path,required=True);p.add_argument('--output-qa',type=Path,required=True);p.add_argument('--logs',type=Path,required=True)
    p.add_argument('--threads',type=int,default=16);p.add_argument('--memory',default='16GB');a=p.parse_args()
    csv.field_size_limit(sys.maxsize)
    dirs=[a.output_graph,a.output_qa,a.logs]
    if len({x.resolve() for x in dirs})!=3 or any(x.resolve() in {a.graph.resolve(),a.qa_dir.resolve(),a.seeds.resolve()} for x in dirs): raise ValueError('Use separate new output directories')
    for x in dirs: fresh(x)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',handlers=[logging.StreamHandler(),logging.FileHandler(a.logs/'03d_enrich.log',encoding='utf-8')])
    meta=json.loads((a.graph/'statistics.json').read_text())
    for name,key in [('triplets.txt','triplets_sha256'),('node_data.csv','node_data_sha256'),('relation_data.csv','relation_data_sha256')]:
        if sha(a.graph/name)!=meta[key]: raise ValueError(f'Graph fingerprint mismatch: {name}')
    if sha(a.seeds/'seed_triplets.txt')!=meta['seed_sha256']: raise ValueError('Seed fingerprint mismatch')
    nf,nr=read(a.graph/'node_data.csv');rf,rr=read(a.graph/'relation_data.csv');nodes=index(nr,'MID');relations=index(rr,'RID')
    if nf!=['MID','Title','Alias'] or rf!=['RID','Title']: raise ValueError('Unexpected KG metadata schema')
    def edgefile(path):
        with open(path,encoding='utf-8',newline='') as f: return [tuple(line) for line in csv.reader(f,delimiter='\t',quoting=csv.QUOTE_NONE)]
    triples=edgefile(a.graph/'triplets.txt');edges=set(triples);seed=set(edgefile(a.seeds/'seed_triplets.txt'))
    if len(edges)!=len(triples) or len(edges)!=meta['triples'] or not seed<=edges: raise ValueError('Graph duplicate/count/seed check failed')
    if {v for h,r,t in edges for v in (h,t)}!=set(nodes) or {r for h,r,t in edges}!=set(relations) or len(nodes)!=meta['nodes'] or len(relations)!=meta['relations']: raise ValueError('Metadata/graph vocabulary mismatch')
    del triples
    types,med=extract_types(a,nodes,meta)
    new_nodes,type_rows,changes,cvts,status=enrich(nodes,types,med)
    if not cvts: logging.warning('No KG nodes matched explicit mediator types; inspect type coverage before accepting result')
    titles={r['MID']:r['Title'] for r in new_nodes};rel_titles={r['RID']:r['Title'] for r in rr}
    qf,qa=read(a.qa_dir/'cwq_qa_nhop.csv'); sf,supp=read(a.qa_dir/'cwq_qa_supplementary.csv')
    idx=index(qa,'Reference-ID');si=index(supp,'Reference-ID')
    if set(idx)!=set(si) or 'Paths' not in qf or 'Paths-Label' not in sf or 'Paths-Label' in qf or 'WebQSP-ID' not in sf or {'Question-Family-ID','Question-Family-Size','Question-Paraphrased','WebQSP-Question','Path','Path-Label'} & (set(qf)|set(sf)): raise ValueError('Expected current Stage 04b primary and supplementary schema')
    train={r['Question'] for r in qa if r['SplitLabel']=='train'}
    if any(r['SplitLabel']=='test' and r['Question'] in train for r in qa): raise ValueError('Train/test duplicate present; run 04b first')
    updated,qchanges,roles,distinct=synchronize(qa,titles,rel_titles,edges,cvts)
    # Preserve immutable IDs and original field serialization except the two display labels.
    for orig,new in zip(qa,updated):
        if any(orig[k]!=new[k] for k in qf if k not in ('Source','Answer')): raise ValueError('Unexpected QA mutation')
    fields=finalize_paths(qf,updated)
    # Move regenerated path labels to the primary table and wrap both path columns.
    # Original Stage 04b files remain untouched; preserve old label values in audit.
    sf=[k for k in sf if k!='Paths-Label']
    write(a.logs/'03d_previous_path_labels.csv',['Reference-ID','Paths-Label'],({'Reference-ID':r['Reference-ID'],'Paths-Label':r['Paths-Label']} for r in supp))
    write(a.output_qa/'cwq_qa_supplementary.csv',sf,({k:r[k] for k in sf} for r in supp))
    write(a.output_qa/'cwq_qa_nhop.csv',fields,updated)
    for n in sorted({int(r['Hops']) for r in updated}): write(a.output_qa/f'cwq_qa_{n}hop.csv',fields,(r for r in updated if int(r['Hops'])==n))
    for tag in ('sa','ma'): write(a.output_qa/f'cwq_qa_{tag}_nhop.csv',fields,(r for r in updated if (int(r['Answer-Count'])==1)==(tag=='sa')))
    write(a.output_graph/'node_data.csv',nf,new_nodes)
    write(a.output_graph/'node_types.csv',['MID','Is-CVT','Type-Status','Types','CVT-Types'],type_rows)
    for name in ('triplets.txt','relation_data.csv'): shutil.copyfile(a.graph/name,a.output_graph/name)
    write(a.logs/'03d_title_changes.csv',['MID','Previous','Title','CVT-Types'],changes)
    write(a.logs/'03d_qa_label_changes.csv',['Reference-ID','Changed-Fields','Old-Source','New-Source','Old-Answer','New-Answer'],qchanges)
    seed_nodes={v for h,r,t in seed for v in (h,t)}
    stats={'nodes':len(nodes),'triples':len(edges),'relations':len(relations),'schema_mediator_types':len(med),'schema_resolution':json.loads((a.logs/'03d_schema_resolution.json').read_text()),'type_status_counts':dict(status),'cvt_type_members':len(cvts),'seed_cvt_type_members':len(cvts&seed_nodes),'nonseed_cvt_type_members':len(cvts-seed_nodes),'titles_changed':len(changes),'unnamed_before':sum(r['Title']==r['MID'] or not r['Title'].strip() for r in nr),'unnamed_after':sum(r['Title']==r['MID'] or not r['Title'].strip() for r in new_nodes),'qa_count':len(updated),'qa_answer_pairs':sum(int(r['Answer-Count']) for r in updated),'reference_paths':sum(int(r['Path-Count']) for r in updated),'qa_source_or_answer_label_changes':len(qchanges),'qa_cvt_roles':roles,'distinct_cvt_nodes_by_qa_role':distinct,'by_split':dict(collections.Counter(r['SplitLabel'] for r in updated)),'input_qa_sha256':sha(a.qa_dir/'cwq_qa_nhop.csv'),'output_qa_sha256':sha(a.output_qa/'cwq_qa_nhop.csv'),'output_node_data_sha256':sha(a.output_graph/'node_data.csv'),'triplets_sha256':sha(a.output_graph/'triplets.txt')}
    if stats['triplets_sha256']!=meta['triplets_sha256']: raise ValueError('Graph topology changed')
    # Keep original title-source statistics explicitly marked as pre-enrichment.
    meta['title_sources_before_cvt_enrichment']=meta.pop('title_sources',{})
    meta['title_sources']=dict(meta['title_sources_before_cvt_enrichment'])
    old_count=meta['title_sources'].get('mid-fallback',0)
    if old_count!=stats['unnamed_before']: raise ValueError('MID fallback count inconsistent with prior summary')
    meta['title_sources']['mid-fallback']=stats['unnamed_after'];meta['title_sources']['cvt-type-label']=len(changes)
    meta['node_data_sha256']=stats['output_node_data_sha256'];meta['node_types_sha256']=sha(a.output_graph/'node_types.csv');meta['cvt_enrichment']=stats
    dump(a.output_graph/'statistics.json',meta);dump(a.logs/'03d_summary.json',stats)
    logging.info('Complete: %s',json.dumps(stats,ensure_ascii=False))

if __name__=='__main__': main()
