#!/usr/bin/env python3
"""Expand native Freebase seed edges by bidirectional BFS, on the QA relation vocabulary."""
import argparse, glob
from cwq_common import *

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--freebase',required=True)
    p.add_argument('--qa',type=Path,default=Path('output/qa_temp/cwq_qa_nhop.csv'))
    p.add_argument('--seeds',type=Path,default=Path('output/seeds'))
    p.add_argument('--output',type=Path,default=Path('output/expanded'))
    p.add_argument('--logs',type=Path,default=Path('logs'))
    p.add_argument('--hops',type=int,default=3)
    p.add_argument('--threads',type=int,default=8)
    p.add_argument('--memory',default='8GB')
    a=p.parse_args(); log=logger('03a_expand',a.logs)
    log.info('Arguments: %s',vars(a))
    if a.hops<0: p.error('--hops must be nonnegative')
    import duckdb
    files=sorted(glob.glob(a.freebase))
    if not files: raise ValueError('No Freebase files')
    manifest=json.loads((a.logs/'02_freebase_manifest.json').read_text())
    current=[{'path':str(Path(f).resolve()),'bytes':Path(f).stat().st_size} for f in files]
    if manifest['files']!=current: raise ValueError('Freebase manifest differs from stage 2')
    stats=json.loads((a.seeds/'statistics.json').read_text())
    qhash=sha(a.qa)
    if qhash!=stats['qa_sha256']: raise ValueError('QA hash differs from stage 2')
    seed=a.seeds/'seed_triplets.txt'; seed_hash=sha(seed)
    vocab=sorted({r for row in read_csv(a.qa) for r in parse(row)['rels']})
    if not vocab: raise ValueError('Empty relation vocabulary')
    dest=fresh(a.output); scratch=dest/'scratch';scratch.mkdir()
    db=duckdb.connect(str(scratch/'expansion.duckdb'))
    db.execute(f'SET threads={a.threads}')
    db.execute(f'SET memory_limit={sqlstr(a.memory)}')
    db.execute(f'SET temp_directory={sqlstr(scratch/"spill")}')
    db.execute('SET preserve_insertion_order=false')
    db.execute('CREATE TABLE vocab(r VARCHAR PRIMARY KEY)')
    db.executemany('INSERT INTO vocab VALUES (?)',[(r,) for r in vocab])
    db.execute(f"""CREATE TABLE seed AS SELECT DISTINCT h,r,t FROM read_csv({sqlstr(seed)},delim='\t',header=false,
        columns={{'h':'VARCHAR','r':'VARCHAR','t':'VARCHAR'}},quote='',escape='')""")
    count=lambda x:db.execute(f'SELECT count(*) FROM {x}').fetchone()[0]
    if not count('seed'): raise ValueError('Empty seed graph')
    if db.execute("SELECT count(*) FROM seed WHERE r NOT IN (SELECT r FROM vocab)").fetchone()[0]:
        raise ValueError('Seed predicate outside QA vocabulary')
    if db.execute("SELECT count(*) FROM seed WHERE NOT regexp_full_match(h,'[mg][.][A-Za-z0-9_]+') OR NOT regexp_full_match(t,'[mg][.][A-Za-z0-9_]+')").fetchone()[0]:
        raise ValueError('Invalid seed entity identifier')
    db.execute('CREATE TABLE edges AS SELECT *,0::INTEGER AS first_depth FROM seed')
    db.execute('CREATE TABLE visited AS SELECT h AS mid FROM seed UNION SELECT t AS mid FROM seed')
    db.execute('CREATE TABLE frontier AS SELECT mid FROM visited')
    if count('seed')!=stats['distinct_seed_triples'] or count('visited')!=stats['seed_nodes']:
        raise ValueError('Seed graph counts differ from stage 2')
    seed_rel=db.execute('SELECT count(DISTINCT r) FROM seed').fetchone()[0]
    rounds=[dict(depth=0,triples=count('seed'),nodes=count('visited'),relations=seed_rel,
        new_triples=count('seed'),new_nodes=count('visited'))]
    log.info('Seed: %s; QA vocabulary=%d',rounds[0],len(vocab))
    raw=f'read_parquet({sqlstr(a.freebase)})'; ns=sqlstr(NS); n=len(NS)+1
    # Filter native URI predicates before expansion. No synthetic inverse edges.
    db.execute(f"""CREATE VIEW rdf_edges AS
      SELECT substring(subject,{n}) h,substring(predicate,{n}) r,substring(object,{n}) t
      FROM {raw}
      WHERE object_type='uri'
        AND predicate IN (SELECT concat({ns},r) FROM vocab)
        AND starts_with(subject,{ns}) AND starts_with(object,{ns})
        AND regexp_full_match(substring(subject,{n}),'[mg][.][A-Za-z0-9_]+')
        AND regexp_full_match(substring(object,{n}),'[mg][.][A-Za-z0-9_]+')""")
    for depth in range(1,a.hops+1):
        log.info('Depth %d: frontier=%d',depth,count('frontier'))
        db.execute("""CREATE TABLE incident AS SELECT DISTINCT h,r,t FROM rdf_edges
           WHERE h IN (SELECT mid FROM frontier) OR t IN (SELECT mid FROM frontier)""")
        db.execute('CREATE TABLE new_edges AS SELECT * FROM incident EXCEPT SELECT h,r,t FROM edges')
        db.execute(f'INSERT INTO edges SELECT *,{depth} FROM new_edges')
        db.execute('DROP TABLE frontier')
        db.execute("""CREATE TABLE frontier AS SELECT mid FROM
          (SELECT h AS mid FROM new_edges UNION SELECT t AS mid FROM new_edges)
          EXCEPT SELECT mid FROM visited""")
        db.execute('INSERT INTO visited SELECT mid FROM frontier')
        rec=dict(depth=depth,triples=count('edges'),nodes=count('visited'),
            relations=db.execute('SELECT count(DISTINCT r) FROM edges').fetchone()[0],
            new_triples=count('new_edges'),new_nodes=count('frontier'))
        rounds.append(rec);log.info('%s',rec)
        db.execute('DROP TABLE incident');db.execute('DROP TABLE new_edges')
        db.execute('CHECKPOINT')
        if not rec['new_nodes']: break
    if db.execute('SELECT count(*) FROM (SELECT * FROM seed EXCEPT SELECT h,r,t FROM edges)').fetchone()[0]:
        raise ValueError('Missing seed triples')
    db.execute(f"COPY (SELECT h,r,t,first_depth FROM edges) TO {sqlstr(dest/'expanded_edges.parquet')} (FORMAT PARQUET, COMPRESSION ZSTD)")
    (dest/'relation_vocabulary.txt').write_text('\n'.join(vocab)+'\n')
    write_csv(dest/'expansion_depths.csv',list(rounds[0]),rounds)
    summary=dict(qa_sha256=qhash,seed_sha256=seed_hash,freebase_manifest_sha256=sha(a.logs/'02_freebase_manifest.json'),
        expanded_sha256=sha(dest/'expanded_edges.parquet'),vocabulary_sha256=sha(dest/'relation_vocabulary.txt'),
        requested_hops=a.hops,completed_hops=rounds[-1]['depth'],qa_predicates=len(vocab),seed_predicates=seed_rel,
        expansion='incident edges from each newly reached frontier; native orientation; no boundary closure',
        rounds=rounds,duckdb_version=duckdb.__version__)
    for path in (dest/'statistics.json',a.logs/'03a_summary.json'):
        path.write_text(json.dumps(summary,indent=2)+'\n')
    db.close(); log.info('%s',json.dumps(summary))

if __name__=='__main__': main()
