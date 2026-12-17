#!/usr/bin/env python3
"""Local regression for label policy and mixed-direction QA synchronization."""
import importlib.util, json, sys
from pathlib import Path
spec=importlib.util.spec_from_file_location('cvt',Path(__file__).with_name('03d_enrich_cvt.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
nodes={k:{'MID':k,'Title':v,'Alias':''} for k,v in [('m.a','Alice'),('m.c','m.c'),('m.b','Bob'),('g.u','g.u'),('m.named','Existing name'),('m.multi','m.multi')]}
med={'people.marriage','government.government_position_held'}
types={'m.c':{'people.marriage','common.topic'},'m.named':{'people.marriage'},'m.multi':med,'m.a':{'people.person'}}
new,ts,changes,cvts,status=m.enrich(nodes,types,med)
titles={r['MID']:r['Title'] for r in new}
assert titles['m.c']=='CVT (Marriage)'
assert titles['m.multi']=='CVT (Government Position Held; Marriage)'
assert titles['g.u']=='g.u' and titles['m.named']=='Existing name'
assert len(changes)==2 and cvts=={'m.c','m.named','m.multi'}
# Distinct unnamed mediator nodes can intentionally share display titles.
shared_nodes={**nodes,'m.c2':{'MID':'m.c2','Title':'m.c2','Alias':''}}
shared_types={**types,'m.c2':{'people.marriage'}}
shared_rows,_,_,shared_cvts,_=m.enrich(shared_nodes,shared_types,med)
shared_titles={r['MID']:r['Title'] for r in shared_rows}
assert shared_titles['m.c']==shared_titles['m.c2']=='CVT (Marriage)'
assert {'m.c','m.c2'} <= shared_cvts and len(shared_rows)==len(shared_nodes)
assert next(x for x in ts if x['MID']=='g.u')['Type-Status']=='no-type-record'
path=[['m.c','r.spouse','m.a'],['m.c','r.spouse','m.b']]
r={'Reference-ID':'q1','Source-Entity':'m.a','Source':'Alice','Answer-Entity':'["m.b"]','Answer':'["Bob"]','Paths':m.js([path]),'Direction':'["<-","->"]','Rel-Key':'["r.spouse","r.spouse"]','Hops':'2','Path-Count':'1','Answer-Count':'1'}
newq,_,roles,distinct=m.synchronize([r],titles,{'r.spouse':'r.spouse'},set(map(tuple,path)),cvts)
assert newq[0]['Paths']==r['Paths'] and newq[0]['Direction']==r['Direction']
assert json.loads(newq[0]['Paths-Label'])==[[[titles['m.c'],'r.spouse','Alice'],[titles['m.c'],'r.spouse','Bob']]]
assert roles['questions_with_cvt_intermediate']==1 and distinct['intermediate']==1
# Final output wraps all paths once, retaining native orientation and label alignment.
old_paths = newq[0]['Paths']
old_labels = newq[0]['Paths-Label']
fields = m.finalize_paths(list(r), newq)
assert fields[fields.index('Multi-Paths')+1]=='Multi-Paths-Label'
assert 'Paths' not in newq[0] and 'Paths-Label' not in newq[0]
assert json.loads(newq[0]['Multi-Paths'])==[json.loads(old_paths)]
assert json.loads(newq[0]['Multi-Paths-Label'])==[json.loads(old_labels)]
assert newq[0]['Direction']==r['Direction']
try: m.synchronize([r],titles,{'r.spouse':'r.spouse'},set(),cvts)
except ValueError: pass
else: raise AssertionError('Missing edge was not rejected')
# Regression for the actual failure: mediator declarations use MIDs while
# memberships use human-readable schema IDs. A dual representation must dedup.
raw={'m.c':{'people.marriage','m.type1'},'m.multi':{'government.government_position_held','people.marriage'},'m.a':{'people.person'},'g.u':{'common.topic'}}
resolved,med2,audit,alias=m.resolve_mediators({'m.type1','m.type2'},[('m.type1','/people/marriage'),('m.type2',m.NS+'government.government_position_held'),('m.type1','/m/type1')],raw)
assert med2==med and resolved['m.c']=={'people.marriage'}
assert all(not x['Canonical-Type'].startswith('m.') for x in audit)
assert m.enrich(nodes,resolved,med2)[3]=={'m.c','m.multi'}
assert m.schema_id('/m/type1') is None and m.schema_id('not a schema ID') is None
try: m.resolve_mediators({'m.type1'},[('m.type1','/people/marriage'),('m.type2','/people/marriage')],raw,{'m.type2'})
except ValueError: pass
else: raise AssertionError('Conflicting aliases were not rejected')
print('PASS: mediator MID/schema ID resolution and conflict detection')
# Optional QA-file regression using existing labels as a fixture (not a KG verification).
if len(sys.argv)>1:
    import csv
    csv.field_size_limit(sys.maxsize)
    _,rows=m.read(Path(sys.argv[1])); labels={}; edges=set(); rels={}
    for row in rows:
        # Accept the final four-layer CSV or a legacy three-layer fixture.
        if 'Multi-Paths' in row:
            for old, new in [('Paths','Multi-Paths'),('Paths-Label','Multi-Paths-Label')]:
                groups=json.loads(row.pop(new))
                assert len(groups)==1
                row[old]=m.js(groups[0])
        for p,pl in zip(json.loads(row['Paths']),json.loads(row['Paths-Label'])):
            for (h,r,t),(hl,rl,tl) in zip(p,pl):
                for x,l in [(h,hl),(t,tl)]:
                    if x in labels: assert labels[x]==l
                    labels[x]=l
                edges.add((h,r,t)); rels[r]=rl
    result,_,_,_=m.synchronize(rows,labels,rels,edges,set())
    assert all(json.loads(a['Paths-Label'])==json.loads(b['Paths-Label']) for a,b in zip(result,rows))
    print(f'PASS: reconstructed original labels and traversal structure for {len(rows)} QA rows (reference-edge fixture, not full KG)')
print('PASS: CVT label policy, forward/backward paths, unchanged IDs and missing-edge rejection')
