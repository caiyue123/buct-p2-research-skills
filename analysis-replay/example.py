"""Three synthetic exercises. Create a new sandbox, audit a disagreement and replay the correction."""
from pathlib import Path
import json,sys,subprocess,math
import run
from starter import overview
from sources import need,read,save
from contract import inspect

def demo(base):
    base=Path(base).resolve()
    base.mkdir(parents=True,exist_ok=False)
    src=base/"input";src.mkdir()
    work=base/"work";out=base/"output"
    (src/"measure.csv").write_text("id,arm,load\n01,A,8\n02,A,10\n03,A,12\n04,B,6\n05,B,7\n06,B,8\n07,A,-99\n",encoding="utf8")
    (src/"task.md").write_text("独立试样，估计平均载荷差，比较方向为 A 减 B。用双侧 Welch t 检验。",encoding="utf8")
    (src/"dictionary.md").write_text("主键为 id。分组列为 arm。主测量列为 load。load 的单位为 N。load 中 -99 表示缺测。",encoding="utf8")
    case=dict(case_id="example-force",output_contract={"result.json":{"case_id":"string","status":"string","n":"integer","difference":"number","p":"number"},
                "rows.csv":["id","group","y"],"figure.png":"原始读数与差值区间","report.md":"中文报告","solve.py":"换表重算"})
    save(src/"case.json",case)
    intro=overview(src,work)
    save(base/"overview.json",intro)
    plan=read(work/intro["draft"])
    need(plan==dict(input="measure.csv",key="id",group="arm",order=["A","B"],y="load",unit="N",method="welch",
                   missing={"load":["-99"]}),"check the tutorial instructions before proceeding")
    plan.update(source="字典中 load 是有效载荷",design="每个编号一件独立试样",limitations="结论只适用于本批")
    save(base/"plan.json",plan)
    save(base/"draft.json",dict(plan,order=["B","A"]))
    first=run.run(read(base/"draft.json"),src,out,work)
    need(first["status"]=="partial" and any("order" in x for x in first["issues"]),"missed a direction error")
    answer=run.revise(plan,src,out,work)
    need(answer["published"] and not inspect(case,out)["issues"],"revision did not meet the contract")
    main=read(out/"result.json")
    need(main["n"]==6 and main["difference"]==3,"unexpected result in tutorial")
    record=run.trace(out,"07")[0]["row"]
    need("missing" in record["reason"],"missing value was not logged")
    # Operate on a second, fictitious series. The original input stays untouched.
    import shutil
    other=base/"second";shutil.copytree(src,other)
    table=other/"measure.csv"
    table.write_text(table.read_text("utf8").replace("01,A,8","01,A,11"),encoding="utf8")
    updated=base/"second-output"
    subprocess.run([sys.executable,"-B",str(out/"solve.py"),str(other),str(updated),str(base/"second-work")],check=True,stdout=subprocess.PIPE)
    need(run.check(updated,other)["status"]=="complete","replay failed")
    diff=read(updated/"result.json")["difference"]
    need(diff==4,"replay did not respond to corrected reading")
    print(json.dumps(dict(example=True,draft=first["status"],reason=first["issues"][0],approved=answer["status"],
                          n=main["n"],difference_N=main["difference"],excluded=record["reason"],new_difference_N=diff),ensure_ascii=False,indent=2))

def method_demo(base):
    base=Path(base).resolve()
    base.mkdir(parents=True,exist_ok=False)
    src=base/"input";src.mkdir()
    work=base/"work";out=base/"output"
    (src/"film.csv").write_text("id,time,depth\n01,1,8\n02,2,11\n03,3,10\n04,4,19\n05,5,17\n06,6,20\n07,7,23\n08,8,22\n",encoding="utf8")
    (src/"task.md").write_text("用含截距的一元线性回归。报告涂层厚度随时间变化的斜率及双侧 p。",encoding="utf8")
    (src/"dictionary.md").write_text("主键为 id。横轴为 time。time 的单位是 min。纵轴为 depth。depth 的单位为 µm。每件独立。",encoding="utf8")
    save(src/"case.json",dict(case_id="film-demo",output_contract={"required_fields":["case_id","n","p"]}))
    intro=overview(src,work)
    save(base/"overview.json",intro)
    plan=read(work/intro["draft"])
    need(plan==dict(input="film.csv",key="id",x="time",xunit="min",y="depth",unit="µm",method="linear"),"check the methods and units")
    plan.update(source="涂层字典与本轮委托",design="每行一件独立试片，按线性均值和等方差假设拟合",
                limitations="虚构材料。时间范围外不作预测。")
    save(base/"plan.json",plan)
    save(base/"draft.json",dict(plan,method="pearson"))
    trial=run.run(read(base/"draft.json"),src,out,work)
    need(trial["status"]=="partial" and any("method" in x for x in trial["issues"]),"wrong target was accepted")
    rejected=read(out/"statistics.json")["test"]
    answer=run.revise(plan,src,out,work)
    final=read(out/"result.json")
    need(answer["published"] and final["status"]=="complete" and final["n"]==8,"revision unavailable")
    need(math.isclose(final["p"],rejected["p"],rel_tol=1e-8) and not math.isclose(final["slope"],rejected["r"]),"compare tests")
    proof=dict(example=True,first_status=trial["status"],alternative_r=rejected["r"],alternative_p=rejected["p"],
               requested_slope=final["slope"],slope_unit="µm/min",slope_p=final["p"],status=final["status"])
    save(base/"comparison.json",proof)
    print(json.dumps(proof,ensure_ascii=False,indent=2))

def copies_demo(base):
    """One deliberately mistranscribed register, without a common record identifier."""
    import csv,sqlite3,statistics
    from contextlib import closing
    base=Path(base).resolve()
    base.mkdir(parents=True,exist_ok=False)
    src=base/"input";src.mkdir()
    work=base/"work";out=base/"output"
    x=[1,2,3,4,5,6,6,7,8,9,10,11]
    y=[18,22,19,24,20,20,20,19,21,20,18,25]
    with (src/"signed.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.writer(f);w.writerow(["minute","depth"]);w.writerows(zip(x,y))
    transcribed=[y[-1],*y[1:-1],y[0]]
    with closing(sqlite3.connect(src/"archive.db")) as db:
        db.execute("CREATE TABLE readings (um REAL, duration INTEGER)")
        db.executemany("INSERT INTO readings VALUES (?,?)",list(zip(transcribed,x))[::-1])
        db.commit()
        pairs=list(db.execute("SELECT duration,um FROM readings"))
    (src/"task.md").write_text("按字典对账。用 Pearson 相关。报告签字原件的时间和厚度关联。",encoding="utf8")
    (src/"dictionary.md").write_text("以签字表 signed.csv 为准。每行是一件试片，读数相同仍保留。minute 与 duration 同为分钟，depth 与 um 同为微米。转录库行序有变，不具备试片编号。",encoding="utf8")
    save(src/"case.json",dict(case_id="transfer-demo",output_contract={"required_fields":["case_id","n","r","p"]}))
    intro=overview(src,work)
    save(base/"overview.json",intro)
    pair=intro["overlap"]["pairs"][0]
    need(pair["same_margins"] and pair["match"]==len(x)-2,"check transcript")
    # Set authority and fields from the explicit dictionary, never from the preview.
    plan=dict(input="signed.csv",row_id=True,method="pearson",x="minute",xunit="min",y="depth",unit="µm",
              source="字典指定的签字原件",design="每行一件独立试片",limitations="虚构练习。转录库只作核对，不可与签字表合并。",
              inventory=dict(input="archive.db",table="readings",authority="primary",basis="按字典对账，两列单位各自相同。",
                             fields=dict(minute=dict(column="duration"),depth=dict(column="um"))),
              fields=dict(copies={k:"$inventory."+k for k in ("matched","missing","extra")}))
    save(base/"plan.json",plan)
    run.run(plan,src,out,work)
    result=read(out/"result.json")
    count=result["copies"]
    need(run.check(out,src)["status"]=="complete" and count==dict(matched=len(x)-2,missing=2,extra=2),"recheck declared rules")
    need(result["n"]==len(x) and math.isclose(result["r"],statistics.correlation(x,y)),"check signed register")
    other=statistics.correlation(*zip(*pairs))
    proof=dict(example=True,n=result["n"],same_column_counts=pair["same_margins"],copies=count,primary_r=result["r"],
               transcript_r_for_comparison=other,record_links_known=False)
    save(base/"comparison.json",proof)
    print(json.dumps(proof,ensure_ascii=False,indent=2))

if __name__=="__main__":
    if len(sys.argv)==2:demo(sys.argv[1])
    elif len(sys.argv)==3 and sys.argv[2]=="--method":method_demo(sys.argv[1])
    elif len(sys.argv)==3 and sys.argv[2]=="--copies":copies_demo(sys.argv[1])
    else:raise SystemExit("python -B example.py NEW_DIRECTORY [--method | --copies]")
