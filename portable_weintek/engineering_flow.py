# Source: pcyamzguy12138/weintek-hmi-mcp
"""Two engineering decisions: prepare a review, then deliver that exact revision."""
import json
from pathlib import Path
from shutil import copyfile
if __package__:from . import engine,review,handoff,machine_checks,vendor,requirement_plan,order_coverage,group_navigation,model_advice
else:import engine,review,handoff,machine_checks,vendor,requirement_plan,order_coverage,group_navigation,model_advice

STR={"type":"string","minLength":1}
FIELDS=dict(mode={"enum":["capabilities","coverage","prepare","deliver","read-state-table","read-word-settings","resolve-state-table","resolve-state-tables"]},features={"type":"array","items":STR},dest=STR,request={"type":"object"},request_path=STR,
    project=STR,expected_source_sha256=STR,targets={"type":"array","minItems":1,"maxItems":32,"items":{"type":"object","required":["window_id","object_id"],"additionalProperties":False,"properties":{"window_id":{"type":"integer"},"object_id":STR}}},
    expected_runtime_sha256=STR,settings_receipt=STR,expected_settings_sha256=STR,window_id={"type":"integer"},rect={"type":"array","minItems":4,"maxItems":4,"items":{"type":"integer"}},
    language_slot={"type":"integer","minimum":1,"maximum":24},
    expected_states={"type":"array","minItems":1,"maxItems":256,"items":{"type":"object","required":["值","文案"],"additionalProperties":False,
                     "properties":{"值":{"type":"integer","minimum":0,"maximum":65535},"文案":{"type":"string"}}}},
    workbook=STR,review_dir=STR,confirmed_sha256=STR,template_path=STR,art_root=STR,target={"enum":["source","reuse","compile"]},
    runtime=STR,compile_receipt=STR,jobs={"type":"array","items":{"type":"object"},"minItems":1},
    execute_cases={"type":"boolean"},excel={"type":"boolean"},editor=STR,viewer=STR)
FIELDS["controls"]={"type":"array","minItems":1,"maxItems":32,"items":{"type":"object","required":["window_id","rect"],
                    "properties":{k:FIELDS[k] for k in ("window_id","rect","language_slot","expected_states")},"additionalProperties":False}}
FIELDS["mode"]["enum"]+=["guide","inspect-pack","assess","merge-changes"]
FIELDS.update(pack_path=STR,route={"enum":["new","change","check"]},change_set=STR,
              select=dict(type="array",minItems=1,items=dict(type="object",properties=dict(window=STR,control=STR),
                          required=["window","control"],additionalProperties=False)))
SCHEMA=dict(type="object",required=["mode"],properties=FIELDS,additionalProperties=False)


def run(a):
    mode=a.get("mode")
    if mode=="merge-changes":
        if __package__:from . import change_merge
        else:import change_merge
        return change_merge.merge(a)
    if mode=="guide":
        engine.keys(a,("mode",),("route",))
        if __package__:from . import engineering_routes
        else:import engineering_routes
        return engineering_routes.guide(a.get("route"))
    if mode=="inspect-pack":
        engine.keys(a,("mode","pack_path"))
        if __package__:from . import design_pack
        else:import design_pack
        return design_pack.describe(design_pack.load(a["pack_path"]))
    if mode=="resolve-state-tables":
        if __package__:from . import word_states
        else:import word_states
        return word_states.resolve_many(a)
    if mode=="resolve-state-table":
        if __package__:from . import word_states
        else:import word_states
        return word_states.resolve(a)
    if mode=="read-word-settings":
        if __package__:from . import word_state_properties
        else:import word_state_properties
        return word_state_properties.run(a)
    if mode=="read-state-table":
        if __package__:from . import word_states
        else:import word_states
        return word_states.read_table(a)
    if mode=="capabilities":
        engine.keys(a,("mode",),("features",))
        if __package__:from . import platform_parity
        else:import platform_parity
        return platform_parity.compare(a.get("features"))
    if mode in ("prepare","coverage","assess"):
        engine.keys(a,("mode","dest") if mode=="prepare" else ("mode",),("request","request_path","workbook","art_root","template_path","pack_path",* (("excel",) if mode=="prepare" else ("dest",))))
        if sum(k in a for k in ("request","request_path","workbook"))!=1:raise ValueError("需求对象、JSON、分类工作簿三选一")
        rows={};nav=None
        def blocked(stage,assessment,**kw):
            files={}
            if mode!="prepare" and "dest" in a:
                folder=Path(a["dest"]).resolve();folder.mkdir(parents=True,exist_ok=False)
                files=model_advice.save(assessment,folder)
            return dict(ok=False,built=False,stage=stage,modelAssessment=assessment,assessmentFiles=files,**kw)
        if "workbook" in a:
            if __package__:from . import xlsx_input
            else:import xlsx_input
            try:q,version=xlsx_input.read(a["workbook"],with_format=True,source_rows=rows)
            except ValueError as exc:return blocked("input",model_advice.invalid(str(exc)),feasibility=dict(ready=False,blockers=[str(exc)]))
            if a.get("excel") and version in (xlsx_input.nt.XLSX,xlsx_input.nt.FULL_XLSX):
                q=xlsx_input.nt.export(q,feature_tables=version==xlsx_input.nt.FULL_XLSX)
        else:q=engine.provenance.payload(a["request"]) if "request" in a else engine.load(a["request_path"])
        if not isinstance(q,dict):raise ValueError("需求必须是对象")
        submitted=q;original=q;fmt=q.get("schema")
        if __package__:from . import engineering_tables
        else:import engineering_tables
        expansion_errors={};pack_info={}
        try:
            if fmt in engineering_tables.FORMATS and "workbook" not in a:rows=model_advice.table_rows(q)
            if "图库选用" in q:
                if __package__:from . import art_order
                else:import art_order
                root=a.get("art_root",Path(a["request_path"]).resolve().parent if "request_path" in a else None)
                q=art_order.resolve_input(q,root,a.get("template_path"))
                submitted=engineering_tables.export(q,feature_tables=fmt!=engineering_tables.FORMAT,
                    word_state_tables=fmt==engineering_tables.FULL_WORD) if fmt in engineering_tables.FORMATS else q
            else:
                if "art_root" in a or "template_path" in a:raise ValueError("prepare 只在解析图库选用时接受 art_root/template_path")
                if fmt in engineering_tables.FORMATS:q=engineering_tables.load(q)
            original=q
            if "pack_path" in a:
                if __package__:from . import design_pack
                else:import design_pack
                pack=design_pack.load(a["pack_path"])
                q,missing=design_pack.expand(q,pack)
                pack_info={"designPack":{"name":pack["名称"],"version":pack["版本"]}}
                if missing:
                    blockers=[f"{m['window']} / {m['role']}：{m['point']}（{m['reason']}）" for m in missing]
                    return blocked("missing-bindings",model_advice.assess(q,original,rows,{"blockers":blockers},missing=missing),
                                   missingBindings=missing,feasibility=dict(ready=False,blockers=blockers),**pack_info)
                submitted=engineering_tables.export(q,feature_tables=True) if a.get("excel") else q
            profile=engine.profiles().get(q.get("母版"))
            if profile and any(isinstance(pg,dict) and "工段" in pg for pg in q.get("页面",[])):
                q,nav=group_navigation.expand(q,profile)
                submitted=engineering_tables.export(q,feature_tables=True) if a.get("excel") else q
            expanded,expansion_errors=order_coverage.expand(q)
            if expanded!=q:
                q=expanded
                if pack_info and a.get("excel"):submitted=engineering_tables.export(q,feature_tables=True)
                else:submitted=engineering_tables.export(q,feature_tables=fmt!=engineering_tables.FORMAT,
                    word_state_tables=fmt==engineering_tables.FULL_WORD) if fmt in engineering_tables.FORMATS else q
            feasible=requirement_plan.plan(dict(request=q),coverage=True)
        except (OSError,KeyError,ValueError,TypeError,AttributeError) as exc:
            feasible=dict(ready=False,blockers=[str(exc)],built=False)
        info=feasible.pop("coverage",None)
        if info is None:info=order_coverage.recover(q,feasible["blockers"])
        if expansion_errors:
            for item in info["items"]:
                if item["path"] in expansion_errors:
                    item.update(classification=order_coverage.NO,reason=expansion_errors[item["path"]],controls=[],points=[])
            feasible["ready"]=False;feasible.pop("reviewReady",None)
            feasible["blockers"]=list(dict.fromkeys([*feasible["blockers"],*expansion_errors.values()]))
            info=order_coverage.report(info["items"],feasible["blockers"])
        if feasible.get("ready") or feasible.get("reviewReady"):
            profile=engine.profiles()[q["母版"]]
            model=engine.plan(q,profile,review_only=True)[0]
            nav={**(nav or {}),**group_navigation.describe(q,profile,model)}
        assessment=model_advice.assess(q,original,rows,info,nav)
        def supplement(folder):
            files=model_advice.save(assessment,folder)
            if nav:
                f=Path(folder)/"页面导航.json";f.write_text(json.dumps(nav,ensure_ascii=False,indent=2),"utf8");files["navigation"]=str(f)
            return files
        if mode in ("coverage","assess"):
            paths={}
            if "dest" in a:
                dest=Path(a["dest"]).resolve();dest.mkdir(parents=True,exist_ok=False)
                paths={**order_coverage.save(info,dest),"assessment":supplement(dest)}
            return dict(ok=True,stage=mode,**({"coverage":info} if mode=="coverage" else {}),ready=feasible["ready"],
                        modelAssessment=assessment,navigation=nav,files=paths,built=False,**pack_info)
        if not feasible["ready"] and not feasible.get("reviewReady"):
            return blocked("feasibility",assessment,feasibility=feasible,coverage=info)
        r=review.export(dict(request=submitted,dest=a["dest"],excel=a.get("excel",False)))
        return dict(ok=True,stage="awaiting-review" if feasible["ready"] else "layout-review-only",**r,feasibility=feasible,
                    navigation=dict(home=nav["home"],unreachable=nav["unreachable"],windowCount=nav["windowCount"]) if nav else None,
                    assessmentFiles=supplement(r["reviewDir"]),coverage=order_coverage.save(info,r["reviewDir"]),built=False,**pack_info)
    if mode!="deliver":raise ValueError("mode: prepare/deliver")
    engine.keys(a,("mode","dest","review_dir","confirmed_sha256"),("target","template_path","runtime","compile_receipt","jobs","execute_cases","excel","editor","viewer"))
    target=a.get("target","source");execute=a.get("execute_cases",False)
    if type(execute)!=bool or type(a.get("excel",False))!=bool:raise ValueError("开关字段须为布尔值")
    if target not in ("source","reuse","compile"):raise ValueError("target: source/reuse/compile")
    if ((target=="reuse")!=("runtime" in a and "compile_receipt" in a) or
        target!="reuse" and ("runtime" in a or "compile_receipt" in a)):raise ValueError("reuse 必须同时指定运行包和配对回执")
    if target!="compile" and "editor" in a:raise ValueError("仅 compile 接受 editor")
    jobs=a.get("jobs",[])
    if not isinstance(jobs,list) or "jobs" in a and not jobs or jobs and target=="source" or execute and not jobs or "viewer" in a and not execute:
        raise ValueError("离线验收需要编译对和明确用例，执行须 execute_cases=true")
    root=Path(a["dest"]).resolve();rdir=Path(a["review_dir"]).resolve(strict=True)
    if root==rdir or root.is_relative_to(rdir):raise ValueError("请在核对目录之外选择新的交付目录")
    root.mkdir(parents=True,exist_ok=False)
    log=root/"交付结果.json";state=dict(schema="weintek-engineering-flow/1",reviewSha256=a["confirmed_sha256"],
        target=target,ok=False,steps=[],offlineStatus="not-requested",fieldVerified=False,deviceActions=False)
    def save():
        temp=log.with_suffix(".tmp");temp.write_text(json.dumps(state,ensure_ascii=False,indent=2),"utf8");temp.replace(log)
    def step(name,value):
        state["steps"].append(dict(stage=name,**value));save()
    opt={k:a[k] for k in ("template_path",) if k in a};phase="build"
    try:
        build=review.build(dict(review_dir=rdir,confirmed_sha256=a["confirmed_sha256"],dest=root/"工程",**opt))
        project=build["project"];step(phase,dict(project=project,sourceSha256=build["sourceSha256"],nativeReadback=build["nativeReadback"]))
        req=root/"需求.json";lay=root/"布局.json"
        for name,dest in (("需求.json",req),("布局.json",lay),("预览.html",root/"预览.html"),("核对版本.json",root/"核对版本.json")):
            copyfile(rdir/name,dest)
        design,review_pin=review.prepare(engine.load(req))
        if review_pin!=a["confirmed_sha256"]:raise ValueError("核对需求在交付期间变化")
        if engine.load(lay)!=design or (root/"预览.html").read_text("utf8")!=review.html(design) or engine.load(root/"核对版本.json")!={"sha256":a["confirmed_sha256"]}:raise ValueError("核对文件在交付期间变化")
        paired={};phase="compile-pair"
        if target!="source":
            if target=="compile":
                c=vendor.compile_project(dict(project=project,dest=root/"官方编译",**({"executable_path":a["editor"]} if "editor" in a else {})))
                if not c["ok"]:raise ValueError(c.get("error") or str(c.get("compileMessages")))
                rt=Path(c["runtime"]);receipt=Path(c["receipt"])
            else:
                rt=Path(a["runtime"]);receipt=Path(a["compile_receipt"])
            original=root/"原编译回执.json";copyfile(receipt,original)
            proof=handoff.compile_pair(project,rt,original)
            final=root/"Demo.cxob";copyfile(rt,final)
            if handoff.sha(final)!=proof["runtimeSha256"]:raise ValueError("复制的运行包与编译对不一致")
            pr=root/"编译配对.json";pr.write_text(json.dumps(dict(proof,originalReceiptSha256=handoff.sha(original)),indent=2),"utf8")
            paired=dict(runtime=str(final),compile_receipt=str(pr));step(phase,dict(reused=target=="reuse",**proof))
        phase="as-built"
        report=handoff.report(dict(project=project,request_path=req,layout=lay,dest=root/"竣工",excel=a.get("excel",False),**paired,**opt))
        doc=engine.load(report["report"]);rt_status=doc.get("runtime",{}).get("status","not-requested")
        step(phase,dict(**report,runtimeStatus=rt_status))
        if not report["layoutOk"] or rt_status=="mismatch":raise ValueError("成品布局或运行包与核对稿不一致")
        phase="coverage"
        planned=requirement_plan.plan(dict(request=engine.load(req)),coverage=True)["coverage"]
        state["coverage"]=order_coverage.save(order_coverage.reconcile(planned,doc),root)
        phase="offline-cases"
        if jobs:
            state["offlineStatus"]="running" if execute else "planning"
            cases=machine_checks.run(dict(mode="run" if execute else "plan",request_path=req,project=project,jobs=jobs,
                **paired,**opt,**({"dest":root/"仿真"} if execute else {}),**({"viewer":a["viewer"]} if "viewer" in a else {})))
            out=root/"用例结果.json";out.write_text(json.dumps(cases,ensure_ascii=False,indent=2),"utf8")
            state["offlineStatus"]=("passed" if cases.get("ok") else "failed") if execute else "planned-not-executed"
            step(phase,dict(result=str(out),status=state["offlineStatus"]))
            if execute and not cases["ok"]:raise ValueError("定向离线验收未通过")
        state.update(ok=True,stage="delivered",project=project,runtime=paired.get("runtime"),runtimeStatus=rt_status)
    except (OSError,ValueError,RuntimeError,KeyError) as exc:
        if phase=="offline-cases":state["offlineStatus"]="failed" if execute else "plan-failed"
        state.update(stage=phase,error=f"{type(exc).__name__}: {exc}")
    save()
    return dict(state,receipt=str(log))
