# Source: pcyamzguy12138/weintek-hmi-mcp
"""Guarded feature revisions of a byte-rebuildable public CMTP baseline.

No editor, compiler, device or startup-trigger operation is exposed. Generated
transport sheets are separate artifacts, never evidence of vendor import.
"""
import copy
import hashlib
import importlib
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory


def module(name):
    return importlib.import_module((__package__+"." if __package__ else "")+name)


def source(path):
    p=Path(path).resolve(strict=True)
    if not p.is_file() or p.stat().st_size>128*1024**2:raise ValueError("Regular input <=128 MiB required")
    return p


def digest(path):
    return hashlib.sha256(source(path).read_bytes()).hexdigest()


def managed(args):
    p=source(args["project"]);idx=source(args.get("index",p.with_name("layout-index.json")))
    proofs={str(p):digest(p),str(idx):digest(idx)}
    view=module("source_view").inspect(p,idx)
    return p,idx,view,proofs


def stable(proofs):
    if any(digest(p)!=h for p,h in proofs.items()):raise ValueError("An input changed during revision")


def write_json(path,obj):
    with Path(path).open("x",encoding="utf-8") as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)


def exact(obj,required,optional=()):
    if not isinstance(obj,dict) or not set(required)<=obj.keys()<=set(required)|set(optional):
        raise ValueError("Invalid change fields; required "+str(list(required)))


def page(q,name):
    found=[p for p in q["页面"] if p["窗口"]==name]
    if len(found)!=1:raise ValueError("Page not uniquely declared: "+str(name))
    return found[0]


def rows_before_display(p,rows):
    at=next((i for i,r in enumerate(p["行"]) if "事件列表" in r or "趋势图" in r),len(p["行"]))
    p["行"][at:at]=rows


def recipe_controls(p,spec):
    mappings=spec.get("应用映射")
    if not isinstance(mappings,list) or not mappings:raise ValueError("Recipe application requires a nonempty mapping array")
    for m in mappings:exact(m,("字段","目标点"))
    name=spec["表名"]
    rows=[{"配方选择":name},*[{"配方预览":name,"字段":m["字段"],"标签":m["字段"]} for m in spec["应用映射"]],{"配方应用":name}]
    if "PLC回执" in spec:rows.append({"配方回执":name})
    rows_before_display(p,rows)


def change(q,c):
    op=c.get("op") if isinstance(c,dict) else None
    if op=="add-alarm":
        exact(c,("op","alarm","page"))
        a=copy.deepcopy(c["alarm"])
        if not isinstance(a,dict):raise ValueError("alarm must be a public alarm definition")
        p=page(q,c["page"]);q["报警"].append(a)
        rows_before_display(p,[{"报警状态":a["名称"]}])
        return dict(op=op,name=a["名称"],page=c["page"],binding="LB-12400 + native category")
    if op=="add-macro":
        exact(c,("op","macro","page","button"),("trigger",))
        if c.get("trigger","manual")!="manual":
            raise ValueError("Startup/periodic trigger format is not qualified; only manual buttons are enabled")
        m=copy.deepcopy(c["macro"])
        if not isinstance(m,dict):raise ValueError("macro must be a public action-macro definition")
        p=page(q,c["page"])
        buttons=p["按钮"] if "按钮" in p else p.setdefault("按钮",engine.default_buttons(q,p["窗口"]))
        buttons.append({"名称":c["button"],"执行宏":m["名称"],"标识":m["名称"]})
        q["宏"].append(m)
        return dict(op=op,name=m["名称"],page=c["page"],trigger="manual")
    if op=="add-recipe":
        exact(c,("op","recipe","page"))
        spec=copy.deepcopy(c["recipe"])
        if not isinstance(spec,dict) or "应用映射" not in spec:raise ValueError("New recipe requires application mappings")
        p=page(q,c["page"]);q["配方"].append(spec);recipe_controls(p,spec)
        return dict(op=op,table=spec["表名"],page=c["page"])
    if op=="enable-recipe":
        exact(c,("op","table","mapping","page"))
        matches=[r for r in q["配方"] if r["表名"]==c["table"]]
        if len(matches)!=1:raise ValueError("Recipe table not uniquely declared")
        spec=matches[0]
        if "应用映射" in spec:raise ValueError("Recipe already has application mappings; not overwritten")
        p=page(q,c["page"]);spec["应用映射"]=copy.deepcopy(c["mapping"]);recipe_controls(p,spec)
        return dict(op=op,table=c["table"],page=c["page"])
    if op=="sampling-period":
        exact(c,("op","name","before_seconds","seconds"))
        if any(type(c[k]) not in (int,float) for k in ("before_seconds","seconds")):
            raise ValueError("Sampling seconds require finite JSON numbers")
        matches=[r for r in q.get("趋势",[]) if r["名称"]==c["name"]]
        if len(matches)!=1:raise ValueError("Sampling group not uniquely declared")
        row=matches[0];period=module("trends")._period
        old,new,guard=(period(x) for x in (row["周期秒"],c["seconds"],c["before_seconds"]))
        if old!=guard:raise ValueError("Sampling period old-value guard failed")
        if old==new:raise ValueError("Sampling period must actually change")
        row["周期秒"]=new/1000 if new%1000 else new//1000
        return dict(op=op,name=c["name"],beforeMs=old,afterMs=new)
    raise ValueError("Unsupported change; startup, raw macro source and arbitrary source patching are not enabled")


def period_offsets(body,groups):
    if not groups:return {}
    trends,native=module("trends"),module("native")
    if body.count(trends.DATA)!=1:raise ValueError("Sampling table not unique")
    pos=body.index(trends.DATA);out={}
    for g in groups:
        fields=[]
        for _ in range(14):
            at=body.find(native.MARK,pos,pos+512)
            if at<0:raise ValueError("Sampling field boundary changed")
            text,pos=module("alarm_native")._string(body,at);fields.append((text,pos))
        if fields[0][0]!=g["name"]:raise ValueError("Sampling order mismatch")
        off=fields[7][1]+16
        if struct.unpack_from("<I",body,off)[0]!=g["periodMs"]:raise ValueError("Sampling period offset mismatch")
        out[g["name"]]=off;pos+=3
    return out


def verify_bindings(view,model,ops,body):
    macros={m["id"]:m for m in view["macros"]}
    if view["macros"]!=ops.macros:raise ValueError("Native macro names/IDs/bodies differ from plan")
    pages={p["title"]:{o["key"]:o for o in p["objects"]} for p in view["pages"]}
    buttons=[]
    for p in model:
        for o in p["objects"]:
            if o["kind"]!="执行宏":continue
            actual=pages[p["title"]][o["key"]]
            if actual.get("macroId")!=o["macro"] or o["macro"] not in macros:raise ValueError("Native manual button binding differs")
            buttons.append(dict(page=p["title"],control=o["key"],macro=macros[o["macro"]]["name"],
                                id=o["macro"],recordSha256=actual["recordSha256"]))
    native_macro=module("macro_native")
    block=native_macro.SLOT_RECORD*native_macro.SLOT_COUNT
    if body.count(block)!=1:raise ValueError("Qualified manual trigger slot block was not preserved")
    return dict(manualButtons=buttons,macroBodiesVerified=True,manualTriggerSlotsVerified=True,
                startupEnabled=False,buttonExecutionVerified=False)


def revise(args):
    engine,native=module("engine"),module("native")
    src,idx,before,proofs=managed(args)
    req=source(args["request_path"]);proofs[str(req)]=digest(req)
    q=engine.load(req);p=engine.profiles().get(q.get("母版"))
    if not p:raise ValueError("Unknown public template")
    model,net,tables,ops=engine.plan(q,p,origins=True)
    base=engine.find_factory(p,args.get("template_path"));proofs[str(base)]=digest(base)
    if engine.rebuild_digest(q,p,model,tables,net,ops,base)!=proofs[str(src)]:
        raise ValueError("Requirement cannot byte-rebuild this CMTP; no revision was written")
    changes=args["changes"]
    if not isinstance(changes,list) or not 1<=len(changes)<=32:raise ValueError("Use 1..32 explicit feature changes")
    out=Path(args["dest"]).resolve()
    if out.exists() or out.is_relative_to(src.parent) or out.is_relative_to(base.parent):
        raise ValueError("Select a new output directory outside source and factory directories")
    revised=copy.deepcopy(q);log=[];targets=set()
    for c in changes:
        entry=change(revised,c)
        target=(entry["op"],entry.get("name",entry.get("table")))
        if target in targets:raise ValueError("Conflicting duplicate feature change")
        targets.add(target);log.append(entry)
    new_model,new_net,new_tables,new_ops=engine.plan(revised,p,origins=True)
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temp:
        folder=Path(temp)/"result";folder.mkdir()
        built=engine.build(dict(request=revised,dest=folder/"project",template_path=str(base)))
        project=Path(built["project"])
        actual=module("source_view").inspect(project)
        old_body=native.decode(src.read_bytes())[1];new_body=native.decode(project.read_bytes())[1]
        binding=verify_bindings(actual,new_model,new_ops,new_body)
        expected_recipes=[dict(name=name,fields=fields,records=rows) for name,fields,rows in new_tables]
        if actual["recipes"]!=expected_recipes:raise ValueError("Native recipe fields/initial values differ from reviewed requirement")
        if actual["sampling"]!=module("trends").verify(new_body,new_ops.sampling):raise ValueError("Sampling reread failed")
        if module("alarm_native").verify(new_body,list(new_ops.alarms.values()))!=list(new_ops.alarms.values()):
            raise ValueError("Alarm reread failed")
        period_only=all(c["op"]=="sampling-period" for c in changes)
        offsets=[]
        if period_only:
            locations=period_offsets(old_body,before["sampling"]);expected=bytearray(old_body)
            for c in log:
                off=locations[c["name"]];struct.pack_into("<I",expected,off,c["afterMs"])
                offsets.append(dict(name=c["name"],offset=off,beforeMs=c["beforeMs"],afterMs=c["afterMs"]))
            if bytes(expected)!=new_body:raise ValueError("Period-only revision changed bytes outside the requested UINT32 fields")
        review=module("review").export(dict(request=revised,dest=folder/"review"))
        write_json(folder/"request.json",revised)
        report=dict(schema="weintek-feature-revision/1",ok=True,changes=log,inputs=proofs,
                    resultSha256=digest(project),requestSha256=digest(folder/"request.json"),
                    reviewSha256=review["reviewSha256"],sameSourceRebuildVerified=True,
                    nativeConfigVerified=True,recipeInitialValuesVerified=True,
                    onlySamplingPeriodBytesChanged=period_only,periodOffsets=offsets,
                    bindings=binding,alarms=actual["alarms"],sampling=actual["sampling"],
                    sourceUnchanged=True,officialCompileVerified=False,vendorExecutionVerified=False)
        write_json(folder/"revision.json",report)
        stable(proofs)
        folder.rename(out)
    return dict(report,directory=str(out),project=str(out/"project/Demo.cmtp"),index=str(out/"project/layout-index.json"),
                request=str(out/"request.json"),reviewDir=str(out/"review"),writtenToCMTP=True)


_TEXT={"type":"string","minLength":1}
_CHANGE=[]
for _op,_required,_optional in (
    ("add-alarm",("alarm","page"),()),("add-macro",("macro","page","button"),("trigger",)),
    ("add-recipe",("recipe","page"),()),("enable-recipe",("table","mapping","page"),()),
    ("sampling-period",("name","before_seconds","seconds"),())):
    props={k:({"type":"object"} if k in ("alarm","macro","recipe") else {"type":"array","minItems":1,"items":{"type":"object"}} if k=="mapping" else {"type":"number","minimum":0.1,"maximum":9} if k in ("before_seconds","seconds") else {"const":"manual"} if k=="trigger" else _TEXT) for k in (*_required,*_optional)}
    _CHANGE.append({"type":"object","required":["op",*_required],"additionalProperties":False,"properties":{"op":{"const":_op},**props}})
_FIELDS={k:_TEXT for k in ("project","index","request_path","dest","template_path","export_path","group","vendor_template")}
_FIELDS.update(changes={"type":"array","minItems":1,"maxItems":32,"items":{"oneOf":_CHANGE}},
               format={"enum":["review-tsv","vendor-v4-xlsx","vendor-xls"]})
MODES={"revise":(("project","request_path","dest","changes"),("index","template_path")),
       "sampling-export":(("project","dest","format"),("index","group")),
       "sampling-check":(("project","export_path"),("index","group")),
       "alarm-table":(("project","dest","format"),("index","vendor_template")),
       "capabilities":((),())}
SCHEMA={"$schema":"https://json-schema.org/draft/2020-12/schema","title":"weintek-feature-revisions/1","oneOf":[
    {"type":"object","required":["mode",*required],"additionalProperties":False,
     "properties":{"mode":{"const":mode},**{k:_FIELDS[k] for k in (*required,*optional)}}}
    for mode,(required,optional) in MODES.items()]}
for _variant in SCHEMA["oneOf"]:
    _mode=_variant["properties"]["mode"]["const"]
    if _mode in ("sampling-export","alarm-table"):
        _variant["properties"]["format"]={"enum":["review-tsv","vendor-v4-xlsx" if _mode=="sampling-export" else "vendor-xls"]}


def run(args):
    if not isinstance(args,dict) or args.get("mode") not in MODES:raise ValueError("Unknown mode; see SCHEMA")
    mode=args["mode"];required,optional=MODES[mode];exact(args,("mode",*required),optional)
    for k in set(args)&_FIELDS.keys()-{"changes"}:
        if not isinstance(args[k],str) or not args[k]:raise ValueError("Nonempty text required: "+k)
    if mode=="capabilities":
        return dict(manualMacro=True,recipeApplication=True,nativeAlarm=True,periodOnlyPatchProof=True,
                    startup=False,startupReason="No qualified target-version public trigger record; old-version demo is insufficient",
                    guiUsed=False,deviceActions=False)
    if mode=="revise":result=revise(args)
    else:result=module("feature_revisions_tables").run(args)
    return dict(result,guiUsed=False,deviceActions=False)
