# Source: pcyamzguy12138/weintek-hmi-mcp
"""Describe legal control choices and merge previously reviewed public modules by business identity."""
import copy
import json
from pathlib import Path
if __package__:from . import engine,layout,review,typed_controls as typed
else:import engine,layout,review,typed_controls as typed

NAMES={"页面":"窗口","点位":"名称","通讯":"设备名","配方":"表名","宏":"名称","报警":"名称","趋势":"名称","原生图库":"名称","地址标签":"名称","功能需求":"名称"}

def catalog():
    if __package__:from . import function_groups as fg
    else:import function_groups as fg
    return dict(schema="weintek-engineer-profile/1.5",templates=engine.catalog(),layout=list(layout.MODES),
        categories=NAMES,pointTypes={k:dict(words=v[1],integerDigits=v[2],range=[v[3],v[4]]) for k,v in typed.TYPES.items()},
        bitControls=list(typed.BIT_ACTIONS)+["指示灯"],pointAccess=["读写","只读"],
        repeatedGroups=dict(recipes={k:[v[0] for v in roles] for k,roles in fg.ROLES.items()},names=fg.NAMES,canvas=[1920,1080],input="功能需求",example="function_groups_example.py"),
        nativeStrings=dict(controls=["字符显示","字符输入"],template="clean-lab",device="Local HMI",area="LW",
                           dataType="STRING",wordRange=[1,32],wordField="占用字数",encoding="UTF-8",termination="first-nul"),
        reviewOnlyWordStates=dict(controls=["多态开关","字状态指示灯"],pointType="UINT16",example="word-states-example.json",nativeCreation=False),
        nativeWordLamp=dict(control="字状态指示灯",template="clean-lab",device="Local HMI",area="LW",dataType="UINT16",
                            values=[0,1,2],writable=False,perStatePictures=False,example="word-lamp-example.json",acceptanceJob="word-lamp"),
        references={"数值输入":"可写数值点位及上下限","指示灯":"布尔点位","换页":"声明窗口","执行宏":"具名宏","趋势图":"单通道采样组",
                    "配方应用":"配方表及目标写点，PLC 序号回执可选","原生图库":"已支持母版、已声明位控件和带指纹的两个图态"},
        verification=["需求语义与像素核对","CMTP 记录读回","同源 CXOB 核对","官方 -fs 离线行为","真实设备另行验收"])

def plan(a,*,coverage=False):
    engine.keys(a,(),("request","request_path","point"))
    if "request" not in a and "request_path" not in a:
        if "point" in a:raise ValueError("点位选型需要提供需求")
        return catalog()
    if ("request" in a)==("request_path" in a):raise ValueError("二选一：request/request_path")
    q=a["request"] if "request" in a else engine.load(a["request_path"]);p=engine.profiles().get(q.get("母版"))
    if not p:return dict(ready=False,blockers=["未登记母版"],built=False)
    problems=[];rows=[]
    try:net=engine.modbus.devices(q["通讯"])
    except (ValueError,TypeError,KeyError) as exc:return dict(ready=False,blockers=["通讯："+str(exc)],built=False)
    for i,pt in enumerate(q["点位"]):
        rec=dict(path=f"/点位/{i}",name=pt.get("名称"),eligibleControls=[])
        try:
            b=typed.point(pt,net)
            for k in ["数显","数值输入","字符显示","字符输入","指示灯",*typed.BIT_ACTIONS]:
                try:typed.validate_kind(b,k)
                except ValueError:continue
                rec["eligibleControls"].append(k)
            rec.update(binding=b)
        except (ValueError,TypeError,KeyError) as exc:problems.append(f"/点位/{i}: {exc}")
        rows.append(rec)
    try:model,net,tables,ops=engine.plan(q,p,origins=True,review_only=True)
    except (ValueError,TypeError,KeyError) as exc:
        return dict(ready=False,points=rows,blockers=list(dict.fromkeys([*problems,str(exc)])),built=False)
    pages=[];references={};draft=[]
    for pg in model:
        controls=[]
        for o in pg["objects"]:
            r=dict(key=o["key"],kind=o["kind"],rect=o["rect"],source=o["origin"])
            for k in ("point","target","macro","trendName"):
                if k in o:r[k]=o[k]
            if "point" in o:references.setdefault(o["point"],[]).append(dict(window=pg["title"],control=o["key"]))
            if o.get("reviewOnly"):
                r.update(reviewOnly=True,stateCount=len(o["states"]))
                if "writePoint" in o:
                    r["writePoint"]=o["writePoint"]
                    references.setdefault(o["writePoint"],[]).append(dict(window=pg["title"],control=o["key"],role="write"))
                draft.append(pg["title"]+"/"+o["key"])
            controls.append(r)
        pages.append(dict(id=pg["id"],page=pg["title"],controls=controls))
    for r in rows:r["controls"]=references.get(r["name"],[])
    if "point" in a:
        hit=[r for r in rows if r["name"]==a["point"]]
        if len(hit)!=1:raise ValueError("点位不存在")
        return hit[0]
    if draft:
        problems.append("尚不能生成原生 CMTP 的多态控件："+"、".join(draft))
    more={};uncovered=[]
    if coverage or "功能需求" in q:
        if __package__:from . import order_coverage as oc
        else:import order_coverage as oc
        info=oc.describe(q,model,ops,issues=problems)
        uncovered=[f'{i["name"]}：{i["reason"]}' for i in info["items"] if i["path"].startswith("/功能需求/") and i["classification"]==oc.NO]
        problems.extend(uncovered)
        if coverage:
            info["blockers"]=list(problems);more["coverage"]=info
    return dict(ready=not problems,**({"reviewReady":True,"reviewOnlyControls":draft} if draft and not uncovered else {}),blockers=problems,points=rows,pages=pages,**more,
                addressTags=[dict(name=r["name"],device=r["device"],area=r["area"],address=r["address"],sourcePoint=source.get("点位"))
                             for r,source in zip(ops.tags,q.get("地址标签",[]),strict=True)],
                recipes=[dict(table=t,fields=f,records=len(values)) for t,f,values in tables],macros=[m["name"] for m in ops.macros],
                dependencies=[dict(category=k,count=len(q.get(k,[])),identity=v) for k,v in NAMES.items()],
                nextChecks=dict(native="hmi_build_reviewed",compiled="hmi_compile_project",runtime="hmi_inspect_runtime",
                                interactive="hmi_offline_simulation",field="not performed"),built=False,fieldAccepted=False)

def merge(a):
    engine.keys(a,("modules","project_name","dest"),("links",))
    modules=a["modules"]
    if not isinstance(modules,list) or not 2<=len(modules)<=16:raise ValueError("需要 2~16 个已核对模块")
    merged=None;seen={k:{} for k in NAMES};origins=[]
    for mod in modules:
        engine.keys(mod,("review_dir","confirmed_sha256"));d=Path(mod["review_dir"])
        q=engine.load(d/"需求.json");design,pin=review.prepare(q)
        if (pin!=mod["confirmed_sha256"] or engine.load(d/"核对版本.json")!={"sha256":pin} or engine.load(d/"布局.json")!=design or (d/"预览.html").read_text("utf8")!=review.html(design)):raise ValueError("模块核对版本不匹配")
        if merged is None:
            merged={k:copy.deepcopy(v) for k,v in q.items() if k not in NAMES}
            merged["项目名"]=a["project_name"]
            merged.update({k:[] for k in engine.SECTIONS})
        if q["母版"]!=merged["母版"] or q.get("样式",{})!=merged.get("样式",{}) or q.get("机型")!=merged.get("机型") or q.get("共用配置")!=merged.get("共用配置"):raise ValueError("母版、机型、共用配置或整机样式不同，不能隐式合并")
        for section,key in NAMES.items():
            for i,raw in enumerate(q.get(section,[])):
                row=copy.deepcopy(raw);name=row[key]
                if section=="页面" and "按钮" not in row:
                    row["按钮"]=engine.default_buttons(q,name)
                if name not in seen[section]:
                    merged.setdefault(section,[]).append(row);seen[section][name]=row
                elif seen[section][name]!=row:raise ValueError("同名定义冲突："+section+"/"+name)
                origins.append(dict(moduleSha256=pin,section=section,name=name,row=i+1))
    for link in a.get("links",[]):
        engine.keys(link,("window","name","target"),("id",))
        page=seen["页面"][link["window"]]
        page["按钮"].append({"名称":link["name"],"目标窗口":link["target"],**({"标识":link["id"]} if "id" in link else {})})
    # The ordinary planner enforces page capacity, overlapping addresses, references and pixel layout.
    out=review.export(dict(request=merged,dest=a["dest"]))
    (Path(out["reviewDir"])/"模块来源.json").write_text(json.dumps(origins,ensure_ascii=False,indent=2),encoding="utf8")
    return dict(out,modules=len(modules),sourceRows=len(origins),compiled=False)
