#!/usr/bin/env python3
"""Sweep CWQ graph pruning with observed traversal-direction seed pairs."""
import argparse
from cwq_common import *

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--expanded',type=Path,default=Path('output/expanded'))
    p.add_argument('--seeds',type=Path,default=Path('output/seeds'))
    p.add_argument('--directed-seeds',type=Path,default=Path('output/seeds_directional'))
    p.add_argument('--depths',type=int,nargs='+',default=[2,3])
    p.add_argument('--thresholds',type=int,nargs='+',default=[0,1,2,5,10,20,40])
    p.add_argument('--output',type=Path,default=Path('output/graph_sweep'))
    p.add_argument('--logs',type=Path,default=Path('logs'))
    p.add_argument('--policy', choices=['frequency','hybrid','seed-relation','seed'],
                   default='frequency', help='Retention policy; default preserves original behavior')
    p.add_argument('--export-all',action='store_true',help='Export triples for every variant; default statistics only')
    p.add_argument('--threads',type=int,default=8)
    p.add_argument('--memory',default='8GB')
    a=p.parse_args();log=logger('03b_directional_prune',a.logs);log.info('Arguments: %s',vars(a))
    if min(a.depths)<0 or min(a.thresholds)<0:p.error('Depths and thresholds must be nonnegative')
    if a.policy in ('hybrid','seed-relation') and min(a.depths)<1:
        p.error('Seed-relation protection requires expansion depth >= 1')
    if a.policy=='seed' and (set(a.depths)!={0} or set(a.thresholds)!={0}):
        p.error('Use --depths 0 --thresholds 0 for seed control')
    if a.policy=='seed-relation' and (set(a.depths)!={1} or set(a.thresholds)!={0}):
        p.error('Use --depths 1 --thresholds 0 for seed-relation control')
    import duckdb
    meta=json.loads((a.expanded/'statistics.json').read_text())
    seeds=a.seeds/'seed_triplets.txt'; src=a.expanded/'expanded_edges.parquet'
    if sha(src)!=meta['expanded_sha256'] or sha(seeds)!=meta['seed_sha256']:
        raise ValueError('Expansion or seed fingerprint mismatch')
    if max(a.depths)>meta['requested_hops']: raise ValueError('Requested depth not expanded')
    if sha(a.expanded/'relation_vocabulary.txt')!=meta['vocabulary_sha256']:
        raise ValueError('Relation vocabulary fingerprint mismatch')
    dest=fresh(a.output);scratch=dest/'scratch';scratch.mkdir()
    db=duckdb.connect(str(scratch/'sweep.duckdb'))
    db.execute(f'SET threads={a.threads}')
    db.execute(f'SET memory_limit={sqlstr(a.memory)}')
    db.execute(f'SET temp_directory={sqlstr(scratch/"spill")}')
    db.execute('SET preserve_insertion_order=false')
    db.execute(f"""CREATE TABLE seed AS SELECT DISTINCT h,r,t FROM read_csv({sqlstr(seeds)},delim='\t',header=false,
        columns={{'h':'VARCHAR','r':'VARCHAR','t':'VARCHAR'}},quote='',escape='')""")
    db.execute('CREATE TABLE protected AS SELECT h AS mid FROM seed UNION SELECT t AS mid FROM seed')
    count=lambda x:db.execute(f'SELECT count(*) FROM {x}').fetchone()[0]
    seed_n=count('protected');seed_e=count('seed')
    if not seed_n:raise ValueError('Empty seed graph')
    db.execute(f'CREATE VIEW expansion AS SELECT * FROM read_parquet({sqlstr(src)})')
    if db.execute('SELECT count(*) FROM (SELECT * FROM seed EXCEPT SELECT h,r,t FROM expansion WHERE first_depth=0)').fetchone()[0]:
        raise ValueError('Missing seed triples at depth 0')
    # Only actual reference traversal contexts are eligible for pair protection.
    dmeta=json.loads((a.directed_seeds/'statistics.json').read_text())
    actions=a.directed_seeds/'seed_directed_triplets.tsv'
    pairs=a.directed_seeds/'seed_directional_pairs.tsv'
    if (dmeta['seed_sha256']!=meta['seed_sha256'] or dmeta['qa_sha256']!=meta['qa_sha256']
        or dmeta['directed_triplets_sha256']!=sha(actions) or dmeta['directional_pairs_sha256']!=sha(pairs)):
        raise ValueError('Directed seed fingerprints disagree with expansion')
    if dmeta['reference_paths_sha256']!=sha(a.seeds/'reference_paths.jsonl'):
        raise ValueError('Reference path fingerprint mismatch')
    db.execute(f"""CREATE TABLE directed AS SELECT * FROM read_csv({sqlstr(actions)},
      delim='\\t',header=true,columns={{'current_entity':'VARCHAR','relation':'VARCHAR',
        'direction':'VARCHAR','next_entity':'VARCHAR'}})""")
    db.execute(f"""CREATE TABLE observed_pairs AS SELECT * FROM read_csv({sqlstr(pairs)},
      delim='\\t',header=true,columns={{'current_entity':'VARCHAR','relation':'VARCHAR','direction':'VARCHAR'}})""")
    if count('directed')!=dmeta['directed_seed_triplets'] or count('observed_pairs')!=dmeta['directional_seed_pairs']:
        raise ValueError('Directed seed count mismatch')
    if db.execute("SELECT count(*) FROM directed WHERE direction IS NULL OR direction NOT IN ('->','<-')").fetchone()[0]:
        raise ValueError('Invalid direction')
    db.execute("""CREATE TABLE projected AS SELECT DISTINCT
        CASE WHEN direction='->' THEN current_entity ELSE next_entity END h,
        relation r, CASE WHEN direction='->' THEN next_entity ELSE current_entity END t FROM directed""")
    for left,right in [('projected','seed'),('seed','projected')]:
        if db.execute(f'SELECT count(*) FROM (SELECT * FROM {left} EXCEPT SELECT * FROM {right})').fetchone()[0]:
            raise ValueError('Directed seeds do not reproduce native seed triples')
    db.execute("""CREATE TABLE derived_pairs AS SELECT current_entity,relation,direction,
        count(DISTINCT next_entity) reference_action_count FROM directed GROUP BY ALL""")
    for left,right in [('derived_pairs','observed_pairs'),('observed_pairs','derived_pairs')]:
        if db.execute(f'SELECT count(*) FROM (SELECT current_entity,relation,direction FROM {left} EXCEPT SELECT current_entity,relation,direction FROM {right})').fetchone()[0]:
            raise ValueError('Directional pair mismatch')
    # seed_count includes all native seed edges in the observed context, including
    # edges annotated only in reverse. reference_action_count is traversal-specific.
    db.execute("""CREATE TABLE seed_hr AS SELECT s.h,s.r,count(*) seed_count,
      p.reference_action_count FROM seed s JOIN derived_pairs p
      ON s.h=p.current_entity AND s.r=p.relation AND p.direction='->' GROUP BY ALL""")
    db.execute("""CREATE TABLE seed_rt AS SELECT s.r,s.t,count(*) seed_count,
      p.reference_action_count FROM seed s JOIN derived_pairs p
      ON s.t=p.current_entity AND s.r=p.relation AND p.direction='<-' GROUP BY ALL""")
    if count('seed_hr')+count('seed_rt')!=count('observed_pairs'):
        raise ValueError('Missing observed contexts')
    db.execute('''CREATE TABLE neighborhood AS
        SELECT e.h,e.r,e.t FROM expansion e
        LEFT JOIN seed_hr hr ON e.h=hr.h AND e.r=hr.r
        LEFT JOIN seed_rt rt ON e.r=rt.r AND e.t=rt.t
        WHERE e.first_depth<=1 AND (hr.h IS NOT NULL OR rt.t IS NOT NULL)''')
    neighborhood_e=count('neighborhood')
    if db.execute('SELECT count(*) FROM (SELECT * FROM seed EXCEPT SELECT * FROM neighborhood)').fetchone()[0]:
        raise ValueError('Seed neighborhood is missing original seed triples')
    log.info('Observed directional seed pairs: forward=%d backward=%d; cached protected triples=%d',
             count('seed_hr'),count('seed_rt'),neighborhood_e)
    rules={
        'frequency':'seed exempt; retain nonseed iff head+tail frequency > threshold; single pass',
        'hybrid':'frequency union observed directional seed-pair neighborhood; triple-only nonrecursive protection',
        'seed-relation':'observed directional seed-pair neighborhood only; nonrecursive',
        'seed':'original seed triples only',
    }
    # Audit complete available alternatives before any frequency pruning.
    db.execute("""CREATE TABLE full_pair_stats AS
      SELECT '->' direction,p.h mid,p.r,p.seed_count,p.reference_action_count,count(n.t) available_actions
      FROM seed_hr p LEFT JOIN neighborhood n ON p.h=n.h AND p.r=n.r GROUP BY ALL
      UNION ALL
      SELECT '<-' direction,p.t mid,p.r,p.seed_count,p.reference_action_count,count(n.h) available_actions
      FROM seed_rt p LEFT JOIN neighborhood n ON p.r=n.r AND p.t=n.t GROUP BY ALL""")
    both_e=db.execute("""SELECT count(*) FROM expansion e
      LEFT JOIN (SELECT DISTINCT h,r FROM seed) f ON e.h=f.h AND e.r=f.r
      LEFT JOIN (SELECT DISTINCT r,t FROM seed) b ON e.r=b.r AND e.t=b.t
      WHERE e.first_depth<=1 AND (f.h IS NOT NULL OR b.t IS NOT NULL)""").fetchone()[0]
    available_contexts=db.execute('SELECT count(*) FROM full_pair_stats WHERE available_actions>seed_count').fetchone()[0]
    audit_sql='SELECT *,available_actions-seed_count AS nonseed_alternatives FROM full_pair_stats ORDER BY nonseed_alternatives DESC,direction,mid,r'
    for path in (dest/'seed_pair_audit.csv',a.logs/'03b_directional_seed_pair_audit.csv'):
        db.execute(f"COPY ({audit_sql}) TO {sqlstr(path)} (FORMAT CSV,HEADER true)")
    db.execute(f"COPY ({audit_sql} LIMIT 100) TO {sqlstr(dest/'top_seed_pairs.csv')} (FORMAT CSV,HEADER true)")
    log.info('Directional neighborhood %d vs former both-endpoint neighborhood %d; removed %d',
             neighborhood_e,both_e,both_e-neighborhood_e)
    rows=[]
    for depth in sorted(set(a.depths)):
        log.info('Computing pre-pruning frequencies at depth %d',depth)
        db.execute(f'CREATE TABLE edges AS SELECT h,r,t FROM expansion WHERE first_depth<={depth}')
        # Count head and tail positions, including both positions of a self-loop.
        # Fixed counts per expansion depth; no iterative k-core removal.
        db.execute("""CREATE TABLE freq AS SELECT mid,sum(hc)::BIGINT head_count,sum(tc)::BIGINT tail_count,
          (sum(hc)+sum(tc))::BIGINT total_count FROM (
          SELECT h mid,count(*) hc,0 tc FROM edges GROUP BY h
          UNION ALL SELECT t mid,0 hc,count(*) tc FROM edges GROUP BY t)
          GROUP BY mid""")
        db.execute("""CREATE TABLE flags AS SELECT f.*,p.mid IS NOT NULL AS is_seed
          FROM freq f LEFT JOIN protected p USING(mid)""")
        # Each edge gets the minimum frequency of its non-protected endpoints.
        # NULL = seed-to-seed, exempt at every threshold.
        db.execute("""CREATE TABLE scored AS SELECT e.*,
          CASE WHEN h.is_seed AND t.is_seed THEN NULL
               WHEN h.is_seed THEN t.total_count WHEN t.is_seed THEN h.total_count
               ELSE least(h.total_count,t.total_count) END AS score
          , (hr.h IS NOT NULL OR rt.t IS NOT NULL) AS pair_protected
          FROM edges e JOIN flags h ON e.h=h.mid JOIN flags t ON e.t=t.mid
          LEFT JOIN seed_hr hr ON e.h=hr.h AND e.r=hr.r
          LEFT JOIN seed_rt rt ON e.r=rt.r AND e.t=rt.t""")
        expanded_e=count('edges'); expanded_n=count('flags')
        db.execute(f"""COPY (SELECT mid AS MID,head_count,tail_count,total_count,is_seed
           FROM flags ORDER BY mid) TO {sqlstr(dest/f'entity_frequency_h{depth}.parquet')} (FORMAT PARQUET,COMPRESSION ZSTD)""")
        db.execute(f"""COPY (SELECT is_seed,total_count,count(*) AS entities FROM flags GROUP BY is_seed,total_count
           ORDER BY is_seed,total_count) TO {sqlstr(dest/f'frequency_histogram_h{depth}.csv')} (FORMAT CSV,HEADER true)""")
        for threshold in sorted(set(a.thresholds)):
            baseline=f'(score IS NULL OR score>{threshold})'
            pred={'frequency':baseline,'hybrid':f'({baseline} OR pair_protected)',
                  'seed-relation':'pair_protected','seed':'TRUE'}[a.policy]
            db.execute(f'CREATE VIEW kept AS SELECT h,r,t FROM scored WHERE {pred}')
            frequency_e,kept_protected,restored=db.execute(f'''SELECT
                count(*) FILTER (WHERE {baseline}),
                count(*) FILTER (WHERE ({pred}) AND pair_protected),
                count(*) FILTER (WHERE ({pred}) AND NOT {baseline})
                FROM scored''').fetchone()
            missing_neighborhood=db.execute(
                'SELECT count(*) FROM (SELECT * FROM neighborhood EXCEPT SELECT * FROM kept)'
            ).fetchone()[0]
            if a.policy in ('hybrid','seed-relation') and missing_neighborhood:
                raise ValueError('Seed-relation neighborhood lost protected triples')
            if a.policy in ('hybrid','seed-relation') and kept_protected!=neighborhood_e:
                raise ValueError('Protected neighborhood count inconsistent with cached first-hop edges')

            db.execute("""CREATE TABLE degrees AS SELECT mid,sum(hc)::BIGINT out_degree,sum(tc)::BIGINT in_degree,
                (sum(hc)+sum(tc))::BIGINT actions FROM (
                SELECT h mid,count(*) hc,0 tc FROM kept GROUP BY h
                UNION ALL SELECT t mid,0 hc,count(*) tc FROM kept GROUP BY t) GROUP BY mid""")
            triples,rels=db.execute('SELECT count(*),count(DISTINCT r) FROM kept').fetchone()
            n=count('degrees')
            eligible=db.execute(f'SELECT count(*) FROM flags WHERE is_seed OR total_count>{threshold}').fetchone()[0]
            seed_low=db.execute(f'SELECT count(*) FROM flags WHERE is_seed AND total_count<={threshold}').fetchone()[0]
            seed_missing=db.execute('SELECT count(*) FROM (SELECT * FROM seed EXCEPT SELECT * FROM kept)').fetchone()[0]
            if seed_missing:raise ValueError('Pruning removed a seed triple')
            if a.policy=='seed' and triples!=seed_e:raise ValueError('Depth-zero cache contains non-seed triples')
            if a.policy=='hybrid' and triples!=frequency_e+restored:
                raise ValueError('Hybrid union count mismatch')
            mean,med,p90,p99,mx=db.execute('SELECT avg(actions),median(actions),quantile_cont(actions,0.9),quantile_cont(actions,0.99),max(actions) FROM degrees').fetchone()
            sm,sp90,smax=db.execute('SELECT avg(actions),quantile_cont(actions,0.9),max(actions) FROM degrees JOIN protected USING(mid)').fetchone()
            # Hybrid may keep entities below threshold via protected triples.
            # Count missing eligible nodes explicitly instead of subtracting all kept nodes.
            eligible_present,below_threshold=db.execute(f'''SELECT
                count(*) FILTER (WHERE f.is_seed OR f.total_count>{threshold}),
                count(*) FILTER (WHERE NOT f.is_seed AND f.total_count<={threshold})
                FROM degrees d JOIN flags f USING(mid)''').fetchone()
            # Directional seed-pair statistics: a non-seed alternative is a retained
            # triple not in the original seed set for that pair (not necessarily wrong).
            db.execute('''CREATE TABLE pair_stats AS
                SELECT '->' AS direction,p.h AS mid,p.r,p.seed_count,p.reference_action_count,
                    count(k.t) AS actions
                FROM seed_hr p LEFT JOIN kept k ON p.h=k.h AND p.r=k.r
                GROUP BY p.h,p.r,p.seed_count,p.reference_action_count
                UNION ALL
                SELECT '<-' AS direction,p.t AS mid,p.r,p.seed_count,p.reference_action_count,
                    count(k.h) AS actions
                FROM seed_rt p LEFT JOIN kept k ON p.t=k.t AND p.r=k.r
                GROUP BY p.t,p.r,p.seed_count,p.reference_action_count''')
            pair_n,alt_n,alt_mean,alt_med,alt_p90,alt_max,per_action_mean=db.execute('''
                SELECT count(*),count(*) FILTER (WHERE actions>seed_count),
                    avg(actions-seed_count),median(actions-seed_count),
                    quantile_cont(actions-seed_count,0.9),max(actions-seed_count),
                    sum(reference_action_count*(actions-1))::DOUBLE/sum(reference_action_count)
                FROM pair_stats''').fetchone()
            if db.execute('SELECT count(*) FROM pair_stats WHERE actions<seed_count').fetchone()[0]:
                raise ValueError('A directional seed pair lost seed actions')
            row=dict(depth=depth,threshold=threshold,policy=a.policy,
                expanded_triples=expanded_e,expanded_nodes=expanded_n,
                frequency_only_triples=frequency_e,protected_neighborhood_triples=neighborhood_e,
                previous_both_endpoint_neighborhood_triples=both_e,
                previous_both_endpoint_pairs=dmeta['both_endpoint_policy_pairs'],
                unobserved_pairs_removed=dmeta['unobserved_pairs_removed'],
                available_alternative_contexts=available_contexts,
                pair_context_coverage=alt_n/available_contexts if available_contexts else None,
                retained_protected_triples=kept_protected,missing_protected_triples=missing_neighborhood,
                restored_triples=restored,retained_below_threshold_nonseed_nodes=below_threshold,
                directional_seed_pairs=pair_n,pairs_with_nonseed_alternative=alt_n,
                pair_nonseed_alternative_fraction=alt_n/pair_n,
                mean_nonseed_alternatives_per_pair=alt_mean,median_nonseed_alternatives_per_pair=alt_med,
                p90_nonseed_alternatives_per_pair=alt_p90,max_nonseed_alternatives_per_pair=alt_max,
                mean_same_relation_alternatives_per_seed_action=per_action_mean,
                triples=triples,nodes=n,relations=rels,seed_triples=seed_e,seed_nodes=seed_n,missing_seed_triples=seed_missing,
                protected_nodes_at_or_below_threshold=seed_low,frequency_eligible_nodes=eligible,
                eligible_nodes_without_retained_edges=eligible-eligible_present,removed_triples=expanded_e-triples,removed_nodes=expanded_n-n,
                triple_retention=triples/expanded_e,node_retention=n/expanded_n,avg_out_degree=triples/n,
                mean_actions=mean,median_actions=med,p90_actions=p90,p99_actions=p99,max_actions=mx,
                seed_mean_actions=sm,seed_p90_actions=sp90,seed_max_actions=smax)
            rows.append(row); log.info('%s',row)
            pairpath=dest/f'pair_stats_h{depth}_t{threshold}.csv'
            db.execute(f"""COPY (SELECT p.direction,p.mid,p.r,p.seed_count,p.reference_action_count,
                p.actions,p.actions-p.seed_count AS nonseed_alternatives,f.available_actions,
                f.available_actions-p.actions AS missing_alternatives
                FROM pair_stats p JOIN full_pair_stats f USING(direction,mid,r)
                ORDER BY missing_alternatives DESC,p.direction,p.mid,p.r)
                TO {sqlstr(pairpath)} (FORMAT CSV,HEADER true)""")
            # For each selected variant, write a metadata-compatible manifest;
            # labels are fetched only for the chosen graph in stage 03c.
            if a.export_all:
                v=dest/f'h{depth}_t{threshold}';v.mkdir()
                db.execute(f"COPY (SELECT h,r,t FROM kept ORDER BY h,r,t) TO {sqlstr(v/'triplets.txt')} (FORMAT CSV,DELIMITER '\t',HEADER false)")
                db.execute(f"COPY (SELECT direction,mid,r,seed_count,actions,actions-seed_count AS nonseed_alternatives FROM pair_stats ORDER BY direction,mid,r) TO {sqlstr(v/'seed_pair_stats.csv')} (FORMAT CSV,HEADER true)")
                info=dict(row,seed_sha256=meta['seed_sha256'],qa_sha256=meta['qa_sha256'],
                    freebase_manifest_sha256=meta['freebase_manifest_sha256'],expanded_sha256=meta['expanded_sha256'],
                    triplets_sha256=sha(v/'triplets.txt'),rule=rules[a.policy],
                    directional_pairs_sha256=dmeta['directional_pairs_sha256'],
                    directed_triplets_sha256=dmeta['directed_triplets_sha256'],
                    reference_paths_sha256=dmeta['reference_paths_sha256'])
                (v/'statistics.json').write_text(json.dumps(info,indent=2)+'\n')
            db.execute('DROP TABLE pair_stats');db.execute('DROP TABLE degrees');db.execute('DROP VIEW kept')
        for name in ('scored','flags','freq','edges'):db.execute(f'DROP TABLE {name}')
        db.execute('CHECKPOINT')
    for path in (dest/'sweep.csv',a.logs/'03b_sweep.csv'):
        write_csv(path,list(rows[0]),rows)
    (a.logs/'03b_summary.json').write_text(json.dumps(dict(
        expanded_sha256=meta['expanded_sha256'],seed_sha256=meta['seed_sha256'],
        policy=a.policy,rule=rules[a.policy],directional_pairs_sha256=dmeta['directional_pairs_sha256'],
        reference_paths_sha256=dmeta['reference_paths_sha256'],exported=a.export_all,depths=sorted(set(a.depths)),thresholds=sorted(set(a.thresholds)),variants=rows),indent=2)+'\n')
    db.close();log.info('Sweep complete: %d variants',len(rows))
if __name__=='__main__':main()
