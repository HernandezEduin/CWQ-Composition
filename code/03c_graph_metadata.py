


    
  
#!/usr/bin/env python3
"""Resolve canonical node metadata for one selected pruned graph; compatible with stage 4."""
import argparse,glob,shutil
from cwq_common import *
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--freebase',required=True)
    p.add_argument('--variant',type=Path,required=True)
    p.add_argument('--seeds',type=Path,default=Path('output/seeds'))
    p.add_argument('--initial-nodes',type=Path,default=Path('output/qa_temp/node_data.csv'))
    p.add_argument('--output',type=Path,default=Path('output/link_prediction'))
    p.add_argument('--logs',type=Path,default=Path('logs'))
    p.add_argument('--threads',type=int,default=8)
    p.add_argument('--memory',default='8GB')
    a=p.parse_args();log=logger('03c_metadata',a.logs);log.info('Arguments: %s',vars(a))
    import duckdb
    variant=json.loads((a.variant/'statistics.json').read_text())
    source=a.variant/'triplets.txt'
    seeds=a.seeds/'seed_triplets.txt'
    if sha(source)!=variant['triplets_sha256'] or sha(seeds)!=variant['seed_sha256']:
        raise ValueError('Variant or seed fingerprint mismatch')
    if json.loads((a.seeds/'statistics.json').read_text())['qa_sha256']!=variant['qa_sha256']:
        raise ValueError('QA fingerprint mismatch')
    mpath=a.logs/'02_freebase_manifest.json'
    if sha(mpath)!=variant['freebase_manifest_sha256']:raise ValueError('Manifest fingerprint mismatch')
    manifest=json.loads(mpath.read_text())
    files=sorted(glob.glob(a.freebase))
    current=[{'path':str(Path(f).resolve()),'bytes':Path(f).stat().st_size} for f in files]
    if not files or current!=manifest['files']:raise ValueError('Freebase files differ from stage 2 manifest')
    out=fresh(a.output);scratch=out/'scratch';scratch.mkdir()
    db=duckdb.connect(str(scratch/'metadata.duckdb'))
    db.execute(f'SET threads={a.threads}')
    db.execute(f'SET memory_limit={sqlstr(a.memory)}')
    db.execute(f'SET temp_directory={sqlstr(scratch/"spill")}')
    db.execute('SET preserve_insertion_order=false')
    raw=f'read_parquet({sqlstr(a.freebase)})';ns=sqlstr(NS);n=len(NS)+1
    def edgeview(name,path):
        db.execute(f"""CREATE VIEW {name} AS SELECT h,r,t FROM read_csv({sqlstr(path)},delim='\t',header=false,
          columns={{'h':'VARCHAR','r':'VARCHAR','t':'VARCHAR'}},quote='',escape='')""")
    edgeview('graph',source);edgeview('seed',seeds)
    count=lambda table:db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
    if count('graph')!=variant['triples']:raise ValueError('Variant triple count mismatch')
    if db.execute('SELECT count(*) FROM (SELECT * FROM seed EXCEPT SELECT * FROM graph)').fetchone()[0]:
        raise ValueError('Missing seed triples')
    db.execute('CREATE TABLE nodes AS SELECT h AS mid FROM graph UNION SELECT t AS mid FROM graph')
    if count('nodes')!=variant['nodes']:raise ValueError('Variant node count mismatch')
    shutil.copyfile(source,out/'triplets.txt')
    # Official names in all languages are eligible. English (en/en-*) takes
    # priority; otherwise sort by label, then normalized language, deterministically.
    # Untagged names are eligible but are not assumed to be English.
    # Initial QA names are fallbacks, not evidence of a canonical Freebase name.
    db.execute(f"""CREATE TABLE initial AS SELECT * FROM read_csv({sqlstr(a.initial_nodes)},header=true,all_varchar=true)""")
    db.execute(f"""CREATE TABLE rdf_labels AS SELECT DISTINCT n.mid,substring(predicate,{n}) property,object label,
        lower(trim(coalesce(object_language,''))) AS lang
        FROM {raw} rdf JOIN nodes n ON rdf.subject=concat({ns},n.mid)
        WHERE predicate IN ({sqlstr(NS+'type.object.name')},{sqlstr(NS+'common.topic.alias')})
        AND object_type='literal' AND object IS NOT NULL AND trim(object)<>''""")
    db.execute("""CREATE TABLE official AS
        WITH names AS (
            SELECT mid,label,lang,
                CASE WHEN lang='en' OR lang LIKE 'en-%' THEN 0 ELSE 1 END AS priority
            FROM rdf_labels WHERE property='type.object.name'
        ), ranked AS (
            SELECT *,row_number() OVER (PARTITION BY mid ORDER BY priority,label,lang) AS rn
            FROM names
        ), counts AS (
            SELECT mid,count(DISTINCT label) AS candidates FROM names GROUP BY mid
        )
        SELECT r.mid,r.label AS title,r.lang,r.priority,c.candidates
        FROM ranked r JOIN counts c USING(mid) WHERE r.rn=1""")
    db.execute("""CREATE TABLE titles AS SELECT n.mid,
        coalesce(o.title,nullif(i.Title,''),n.mid) title,
        CASE WHEN o.title IS NOT NULL AND o.priority=0 THEN 'freebase-en-name'
             WHEN o.title IS NOT NULL AND o.lang='' THEN 'freebase-untagged-name'
             WHEN o.title IS NOT NULL THEN 'freebase-other-name'
             WHEN i.Title IS NOT NULL AND i.Title<>n.mid AND i.Title<>'' THEN 'qa-fallback'
             ELSE 'mid-fallback' END AS method,
        o.lang AS lang
        FROM nodes n LEFT JOIN official o USING(mid) LEFT JOIN initial i ON n.mid=i.MID""")
    db.execute("""CREATE TABLE alias_candidates AS SELECT mid,label FROM rdf_labels
         UNION SELECT n.mid,i.Title FROM initial i JOIN nodes n ON i.MID=n.mid WHERE i.Title IS NOT NULL
         UNION SELECT n.mid,a.label FROM initial i JOIN nodes n ON i.MID=n.mid,
                 UNNEST(string_split(coalesce(i.Alias,''),'|')) AS a(label)""")
    db.execute("""CREATE TABLE valid_aliases AS SELECT DISTINCT a.mid,a.label FROM alias_candidates a JOIN titles t USING(mid)
         WHERE a.label<>'' AND a.label<>t.title AND a.label<>a.mid""")
    def export(query,path):
        db.execute(f"COPY ({query}) TO {sqlstr(path)} (FORMAT CSV, HEADER true)")
    export("""SELECT mid AS MID,title AS Title,coalesce(aliases,'') AS Alias FROM titles
        LEFT JOIN (SELECT mid,string_agg(label,'|' ORDER BY label) aliases FROM valid_aliases
            WHERE NOT contains(label,'|') GROUP BY mid) a USING(mid) ORDER BY mid""",out/'node_data.csv')
    export("SELECT DISTINCT r AS RID,r AS Title FROM graph ORDER BY r",out/'relation_data.csv')
    export("SELECT mid AS MID,label AS Alias FROM valid_aliases WHERE contains(label,'|') ORDER BY mid,label",a.logs/'03c_alias_delimiter.csv')
    export("SELECT t.mid AS MID,i.Title AS Previous,t.title AS Title,t.method AS Method FROM titles t JOIN initial i ON t.mid=i.MID WHERE t.title<>i.Title ORDER BY t.mid",a.logs/'03c_title_changes.csv')
    export("SELECT mid AS MID,title AS Title,method AS Method,lang AS Language FROM titles ORDER BY mid",a.logs/'03c_title_provenance.csv')
    # Preserve the language tags and original property for all RDF name/alias
    # records, including labels containing the pipe delimiter.
    export("SELECT mid AS MID,property AS Property,label AS Label,lang AS Language FROM rdf_labels ORDER BY mid,property,label,lang",a.logs/'03c_rdf_labels.csv')
    export("""SELECT r.mid AS MID,r.label AS Candidate,o.title AS Selected,r.lang AS CandidateLanguage,o.lang AS SelectedLanguage
        FROM rdf_labels r JOIN official o USING(mid)
        WHERE r.property='type.object.name' AND o.candidates>1 ORDER BY r.mid,r.label,r.lang""",a.logs/'03c_multiple_official_names.csv')
    export("""SELECT title AS Title,mid AS MID FROM titles WHERE title IN
        (SELECT title FROM titles GROUP BY title HAVING count(*)>1) ORDER BY title,mid""",a.logs/'03c_title_collisions.csv')
    export("SELECT i.MID,i.Title FROM initial i LEFT JOIN nodes n ON i.MID=n.mid WHERE n.mid IS NULL ORDER BY i.MID",a.logs/'03c_initial_nodes_absent.csv')
    summary=dict(variant,title_sources=dict(db.execute('SELECT method,count(*) FROM titles GROUP BY method').fetchall()),
        official_title_languages=dict(db.execute("SELECT CASE WHEN lang='' THEN '(untagged)' ELSE lang END AS language,count(*) FROM titles WHERE lang IS NOT NULL GROUP BY 1").fetchall()),
        rdf_label_languages=dict(db.execute("SELECT CASE WHEN lang='' THEN '(untagged)' ELSE lang END AS language,count(*) FROM rdf_labels GROUP BY 1").fetchall()),
        rdf_label_records=count('rdf_labels'),
        node_data_sha256=sha(out/'node_data.csv'),relation_data_sha256=sha(out/'relation_data.csv'),
        initial_nodes_sha256=sha(a.initial_nodes))
    if count('titles')!=count('nodes'):raise ValueError('Node metadata count mismatch')
    for path in (out/'statistics.json',a.logs/'03c_summary.json'):
        path.write_text(json.dumps(summary,indent=2)+'\n')
    db.close();log.info('%s',json.dumps(summary))
if __name__=='__main__':main()

