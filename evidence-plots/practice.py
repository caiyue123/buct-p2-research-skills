"""An optional simulated example. Local files only. Usage: python -B practice.py NEW_DIRECTORY."""
from pathlib import Path
import sys,os,csv,sqlite3,json,statistics,math
sys.dont_write_bytecode=True
os.environ.update(OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
from records import read,write,need,digest
from make import run
from proof import verify

def create(inp,variant):
    inp.mkdir()
    records=[]
    for b,lot in enumerate(["North","South","West"]):
        for j in range([96,84,72][b]):
            key=f"{lot[0]}-{j+1:03}"
            position=1+(j%6)**2
            load=6+(j%6)*2+((j//6)%4)*.5+2*b
            if j in (10,11):load=12.
            if variant:load=26-load+b*.5
            if j%41==0:load=None
            if variant and j%11==0:continue
            records.append((key,lot,position,load))
    with sqlite3.connect(inp/'test.db') as db:
        db.execute('CREATE TABLE samples(sample TEXT PRIMARY KEY, lot TEXT, distance REAL, load REAL)')
        db.executemany("INSERT INTO samples VALUES(?,?,?,?)",records)
    with (inp/'copy.tsv').open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f,delimiter='\t')
        w.writerow(['sample','lot','distance','load'])
        w.writerows(reversed(records))
    case=dict(case_id='simulated-B' if variant else 'simulated-A',source="Simulated load test "+("B" if variant else "A"),
              input="test.db",table="samples",units={"distance":"mm","load":"N"},
              output_contract=dict(case_id="string",status="string",figures="object",highest_rates="array",most_events="array",
                                   code="file",limitations="array",sources="array",report="file",reconciliation="file"))
    write(inp/"case.json",case)

def example():
    return dict(defaults=dict(input="test.db",table="samples",key="sample",y="load",ylabel="Load",unit="N",
            design="One simulated test per sample.",limit="These values illustrate the workflow only.",case_note="source",width_mm=183),
        mirrors=[dict(first=dict(input="test.db",table="samples"),second=dict(input="copy.tsv"),key="sample",
                      fields={"lot":"text","distance":"number","load":"number"},blank_as_null=True)],
        figures=dict(spread=dict(kind="dist",group="lot",group_label="Lot",box=True),
                     levels=dict(kind="relation",x="distance",xlabel="Distance",x_unit="mm",density=True),
                     rate=dict(kind="rate",group="lot",group_label="Lot",cutoff=dict(op=">=",value=9),raw=True,compare_counts=True)),
        result=dict(figures="@_.figures",highest_rates="@rate.leaders.pct",most_events="@rate.leaders.hits",sources="@_.sources",
                    limitations="@_.limitations",code="@_.code",report="@_.report",reconciliation="@_.reconciliation",
                    correlation="@levels.rows.0.r",estimates="@spread.rows",status_table="@rate.rows"))

def audit(inp,out):
    case=read(inp/'case.json')
    with sqlite3.connect((inp/'test.db').resolve().as_uri()+'?mode=ro',uri=True) as db:
        bylot=db.execute('SELECT lot,COUNT(load),SUM(load>=9) FROM samples GROUP BY lot ORDER BY lot').fetchall()
        pairs=db.execute('SELECT distance,load FROM samples WHERE load IS NOT NULL').fetchall()
        samples=list(db.execute('SELECT sample,distance,load FROM samples WHERE load IS NOT NULL'))
        quartiles={}
        for lot,n,hits in bylot:
            values=[r[0] for r in db.execute('SELECT load FROM samples WHERE lot=? AND load IS NOT NULL',(lot,))]
            quartiles[lot]=statistics.quantiles(values,n=4,method='inclusive')
        positions=db.execute("SELECT COUNT(*) FROM (SELECT DISTINCT distance,load FROM samples WHERE load IS NOT NULL)").fetchone()[0]
    obj=read(out/'result.json')
    checked=verify(out,inp)
    need(obj["case_id"]==case["case_id"] and obj["status"]=="complete" and checked["result_check"]["bound"],"Invalid status, reference or identity")
    need(read(out/"reconciliation.json")[0]["matches_on_compared_columns"],"Repeated export differs")
    for z in obj["estimates"]:
        need([z[k]for k in ("q1","median","q3")]==quartiles[z["group"]],"Quartile mismatch")
    need(bylot==[(r['group'],r['n'],r['hits']) for r in obj["status_table"]],"SQL count mismatch")
    for field,f in [('most_events',lambda n,h:h),('highest_rates',lambda n,h:h/n)]:
        best=max(f(n,h)for g,n,h in bylot)
        need(obj[field]==[g for g,n,h in bylot if f(n,h)==best],"Wrong maximum or dropped tie")
    expected=statistics.correlation(*zip(*pairs))
    need(math.isclose(obj['correlation'],expected,abs_tol=1e-10),"Correlation does not match the valid pairs")
    with (out/'levels/occupancy.csv').open(encoding='utf8',newline='') as fp:
        counts=list(csv.DictReader(fp))
    need(sum(int(z['n']) for z in counts)==len(pairs),"Count grid has a different population")
    grid=read(out/'levels/check.json')['layout']['occupancy']
    need(grid['positions']==positions,"Wrong coordinate count")
    # Match source IDs from the two exports without relying on their row order.
    with (out/'levels/records.csv').open(encoding='utf8',newline='') as fp:
        keys={int(z['row']):json.loads(z['key'])[0] for z in csv.DictReader(fp)}
    ledger={}
    for z in counts:
        need(z['x_rule']=='exact' and z['y_rule'] in ('[)','[]'),"Unexpected grid in this exercise")
        x,lo,hi=(float(z[k]) for k in ['x_low','y_low','y_high'])
        cohort=[(a,b) for a,c,b in samples if c==x]
        chosen={a for a,b in cohort if b>=lo and (b<hi or b==hi and z['y_rule']=='[]')}
        ids=[keys[i] for i in json.loads(z['source_rows'])]
        need(len(ids)==len(chosen)==int(z['n']) and chosen==set(ids),"Different records in count cell")
        ledger[int(z['column']),int(z['band'])]=len(chosen),len(cohort)
    maximum=max(n for n,total in ledger.values())
    winners={key:v for key,v in ledger.items() if v[0]==maximum}
    observed={(z['column'],z['band']):(z['n'],z['column_n']) for z in grid['peak_cells']}
    need(winners==observed and len(winners)==len(grid['peak_cells']),"Maximum cell, ties or denominator changed")
    need(all(case['source'] in (out/name/'caption.md').read_text(encoding='utf8') for name in obj['figures']),"Stale source")
    return dict(case=case["case_id"],valid=len(pairs),distinct_positions=positions,correlation=expected,
                counts=bylot,highest_rates=obj["highest_rates"],most_events=obj["most_events"],
                checked_cells=len(ledger),largest_cells=grid['peak_cells'],review=checked["review"])

def main(dst):
    need(not dst.exists(),"Choose a new example folder")
    dst.mkdir(parents=True)
    write(dst/'job.json',example())
    a,b=dst/'first',dst/'second'
    for i,p in enumerate((a,b)):
        p.mkdir()
        create(p/'input',i)
    first=a/'output'
    need(run(dst/'job.json',a/'input',first)==0,"Examine initial errors")
    import subprocess
    subprocess.run([sys.executable,"-B",str(first/'rerun.py'),str(b/'input'),str(b/'output')],cwd=b,check=True)
    tests=[audit(p/'input',p/'output') for p in (a,b)]
    need(tests[0]["valid"]!=tests[1]["valid"] and tests[0]['correlation']*tests[1]['correlation']<0,"No change after replacement")
    need(tests[0]['highest_rates']!=tests[0]['most_events'] and tests[1]['highest_rates']==tests[1]['most_events'],
         "Check ranking by count vs. ranking by proportion")
    write(dst/'checks.json',dict(data="Simulated example. No empirical inference.",runs=tests))
    print(dst/'checks.json')
if __name__=="__main__":
    if len(sys.argv)!=2:raise SystemExit("python -B practice.py NEW_DIRECTORY")
    main(Path(sys.argv[1]).resolve())

