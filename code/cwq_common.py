"""Shared, fail-closed grammar for single-topic CWQ entity navigation."""
import csv, json, re, collections, logging, datetime, hashlib, sys
from pathlib import Path
NS='http://rdf.freebase.com/ns/'
MID=re.compile(r'[mg]\.[A-Za-z0-9_]+\Z')
TRIPLE=re.compile(r'(\?\w+|ns:[\w.]+)\s+ns:([\w.]+)\s+(\?\w+|ns:[\w.]+)\s*\.\s*(?:#.*)?\Z')
FILTERS=['FILTER (?x != ?c)', "FILTER (!isLiteral(?x) OR lang(?x) = '' OR langMatches(lang(?x), 'en'))"]
HEADER=[f'PREFIX ns: <{NS}>','SELECT DISTINCT ?x','WHERE {']
def js(x): return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def parse_query(query):
    # Remove only full-line comments; do not strip # inside IRIs or strings.
    lines=[s.strip() for s in query.splitlines() if s.strip() and not s.lstrip().startswith('#')]
    if lines[:3]!=HEADER or lines[-1:]!=['}']: raise ValueError('unsupported-header')
    adj=collections.defaultdict(list); n=0; filters=[]
    for line in lines[3:-1]:
        if line in FILTERS:
            if line in filters: raise ValueError('duplicate-filter')
            filters.append(line); continue
        m=TRIPLE.fullmatch(line)
        if not m: raise ValueError('unsupported-operator-or-triple: '+line)
        h,r,t=m.groups(); adj[h].append((t,r,True)); adj[t].append((h,r,False)); n+=1
    constants=[v for v in adj if not v.startswith('?')]
    if len(constants)!=1 or not MID.fullmatch(constants[0][3:]): raise ValueError('not-single-MID-topic')
    start=constants[0]
    if n < 1: raise ValueError('empty-query-path')
    if len(adj)!=n+1 or '?x' not in adj or any(len(a)!=(1 if v in (start,'?x') else 2) for v,a in adj.items()): raise ValueError('not-linear-chain')
    nodes=[start]; rels=[]; dirs=[]
    while nodes[-1]!='?x':
        opts=[a for a in adj[nodes[-1]] if a[0] not in nodes]
        if len(opts)!=1: raise ValueError('disconnected-or-cyclic')
        v,r,d=opts[0]; nodes.append(v); rels.append(r); dirs.append(d)
    if len(rels)!=n: raise ValueError('disconnected-query')
    if FILTERS[0] in filters and '?c' not in nodes: raise ValueError('unbound-inequality')
    return dict(source=start[3:],hops=n,rels=rels,dirs=dirs,cpos=nodes.index('?c')+1 if FILTERS[0] in filters else 0)
def directions(q): return ['->' if d else '<-' for d in q['dirs']]
def parse(row):
    q=parse_query(row['SPARQL'])
    if (q['source']!=row['Source-Entity'] or q['hops']!=int(row['Hops']) or q['rels']!=json.loads(row['Rel-Key']) or directions(q)!=json.loads(row['Direction'])): raise ValueError('QA/query disagreement: '+row['Reference-ID'])
    answers=json.loads(row['Answer-Entity']) if row['Answer-Entity'] else []
    if not isinstance(answers,list) or not all(isinstance(a,str) and MID.fullmatch(a) for a in answers): raise ValueError('non-MID answer')
    if row['SplitLabel'] not in ('train','dev','test') or (not answers and row['SplitLabel']!='test'): raise ValueError('invalid split/answers')
    if row['SplitLabel']=='test' and answers: raise ValueError('temporary test answers must be withheld')
    return dict(q,qid=row['Reference-ID'],split=row['SplitLabel'],answers=sorted(set(answers)),key=''.join(d+r for d,r in zip(directions(q),q['rels'])))
def read_csv(path):
    with open(path,encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def write_csv(path,fields,rows):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def logger(stage,logs):
    logs=Path(logs);logs.mkdir(parents=True,exist_ok=True)
    log=logging.getLogger(stage);log.setLevel(logging.INFO);log.handlers.clear()
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    for h in (logging.StreamHandler(),logging.FileHandler(logs/f'{stage}_{stamp}.log',encoding='utf-8')):
        h.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'));log.addHandler(h)
    def excepthook(typ,value,tb):
        log.error('Uncaught exception',exc_info=(typ,value,tb))
    sys.excepthook=excepthook
    return log
def sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def fresh(path):
    p=Path(path);p.mkdir(parents=True,exist_ok=True)
    if any(p.iterdir()): raise ValueError(f'Output directory must be empty: {p}')
    return p
def sqlstr(s): return "'"+str(s).replace("'","''")+"'"
def triples(nodes,rels,dirs):
    return [[nodes[i] if d else nodes[i+1],r,nodes[i+1] if d else nodes[i]] for i,(r,d) in enumerate(zip(rels,dirs))]
