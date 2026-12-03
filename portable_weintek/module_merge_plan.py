# Source: pcyamzguy12138/weintek-hmi-mcp
"""Semantic redirect/conflict planning for authenticated public page modules.

Only direct point/text rows, named public action macros, communications, tags,
frozen artwork and qualified shared configuration are merged. Recipe/alarm/
sampling operations are blocked explicitly rather than dropped or guessed.
"""
import copy
import re

if __package__:
    from . import engine,layout,modbus,typed_controls
    from . import module_merge_auth as auth
else:
    import engine,layout,modbus,typed_controls
    import module_merge_auth as auth


SECTIONS={"pages":("页面","窗口",18),"points":("点位","名称",32),"macros":("宏","名称",32),
          "devices":("通讯","设备名",32),"tags":("地址标签","名称",40),"artwork":("原生图库","名称",48)}


def name(mid,old,limit):
    value=mid+"__"+old
    if len(value)>limit:value=value[:limit-7]+"_"+auth.digest([mid,old])[:6]
    return value


def endpoint(binding,net):
    if binding["device"]=="Local HMI":return ("Local HMI",)
    d=net[binding["device"]];return (d["driver"],d["ip"],d["port"],d["station"])


def normalized(row,net):
    b=typed_controls.point(row,net);out={k:v for k,v in b.items() if k!="device"};out["endpoint"]=endpoint(b,net)
    return out


def plan(modules,args):
    conflicts=[]
    for m in modules:
        if not m["report"]["authenticated"]:conflicts.append(dict(code="authentication",module=m["id"],message=m["report"]["reason"]))
        q=m["q"]
        for section in ("配方","报警","趋势"):
            if q.get(section):conflicts.append(dict(code="unsupported-dependency",module=m["id"],section=section,message="not merged by this direct-page adapter; no data is discarded"))
        for p in q["页面"]:
            if any("点位" not in r and "文本" not in r for r in p["行"]):conflicts.append(dict(code="unsupported-row",module=m["id"],window=p["窗口"]))
    if len({m["q"]["母版"] for m in modules})!=1:conflicts.append(dict(code="template",message="modules must use the same exact public mother-template identity"))
    if conflicts:return dict(canBuild=False,conflicts=conflicts,request=None,redirects={},rowMap=[],macroMap=[])
    profile=engine.profiles()[modules[0]["q"]["母版"]]
    q={"schema":"weintek-project-assembly/1","母版":profile["id"],"项目名":args["project_name"],
       "页面":[],"点位":[],"通讯":[],"宏":[],"配方":[],"报警":[]}
    machine=[m["q"].get("机型") for m in modules]
    if any(v!=machine[0] for v in machine):conflicts.append(dict(code="machine",message="machine declarations differ"))
    if machine[0]:q["机型"]=copy.deepcopy(machine[0])
    overrides=args.get("redirects",{})
    if not isinstance(overrides,dict) or set(overrides)-{m["id"] for m in modules}:raise ValueError("redirects has unknown module ID")
    maps={};seen={k:set() for k in SECTIONS}
    for m in modules:
        mid=m["id"];maps[mid]={};custom=overrides.get(mid,{})
        if not isinstance(custom,dict) or set(custom)-set(SECTIONS):raise ValueError("unsupported redirect category")
        for category,(section,key,limit) in SECTIONS.items():
            rows=m["q"].get(section,[]);names={r[key] for r in rows};supplied=custom.get(category,{})
            if not isinstance(supplied,dict) or set(supplied)-names:raise ValueError("redirect references an unknown definition")
            maps[mid][category]={}
            for row in rows:
                old=row[key];new=supplied.get(old,name(mid,old,limit));engine.text(new,limit)
                # Physical point sharing and endpoint unification are resolved later.
                if category not in ("points","devices") and new.casefold() in seen[category]:conflicts.append(dict(code="name",category=category,name=new,module=mid))
                seen[category].add(new.casefold());maps[mid][category][old]=new
    edits={};module_by_id={m["id"]:m for m in modules}
    for change in args.get("point_changes",[]):
        engine.keys(change,("module","point","before","after"));mid=change["module"];pn=change["point"];key=(mid,pn)
        if mid not in module_by_id or key in edits:raise ValueError("unknown/duplicate point change")
        old=next((p for p in module_by_id[mid]["q"]["点位"] if p["名称"]==pn),None)
        if old is None or old!=change["before"]:raise ValueError("point change before guard mismatch")
        new=change["after"]
        if not isinstance(new,dict) or (set(new)^set(old))-{"地址","下限","上限"}:raise ValueError("point relocation/limits may not change unrelated fields")
        if any(old.get(k)!=new.get(k) for k in (set(old)|set(new))-{ "地址","下限","上限" }):raise ValueError("point change is limited to address/lower/upper bounds")
        typed_controls.point(new,modbus.devices(module_by_id[mid]["q"]["通讯"]))
        edits[key]=copy.deepcopy(new)
    endpoints={};device_names={}
    for m in modules:
        mid=m["id"];net=modbus.devices(m["q"]["通讯"])
        for old,d in net.items():
            ep=(d["driver"],d["ip"],d["port"],d["station"]);mapped=maps[mid]["devices"][old]
            if ep in endpoints:maps[mid]["devices"][old]=endpoints[ep];continue
            if mapped.casefold() in device_names:conflicts.append(dict(code="device-name",name=mapped));continue
            endpoints[ep]=mapped;device_names[mapped.casefold()]=ep
            raw=copy.deepcopy(next(r for r in m["q"]["通讯"] if r["设备名"]==old));raw["设备名"]=mapped;q["通讯"].append(raw)
    records={};parents={}
    for m in modules:
        net=modbus.devices(m["q"]["通讯"])
        for raw in m["q"]["点位"]:
            key=(m["id"],raw["名称"]);chosen=edits.get(key,raw)
            records[key]=dict(raw=copy.deepcopy(chosen),normalized=normalized(chosen,net));parents[key]=key
    def root(k):
        if k not in parents:raise ValueError("share references unknown module/point")
        while parents[k]!=k:k=parents[k]
        return k
    for share in args.get("shares",[]):
        engine.keys(share,("left","right"))
        for side in ("left","right"):engine.keys(share[side],("module","point"))
        a=tuple(share["left"][k] for k in ("module","point"));b=tuple(share["right"][k] for k in ("module","point"))
        ra,rb=root(a),root(b)
        if ra==rb:raise ValueError("duplicate/redundant explicit point sharing")
        if records[a]["normalized"]!=records[b]["normalized"]:
            conflicts.append(dict(code="invalid-share",left=list(a),right=list(b),message="physical address/type/span/access/precision/ranges must agree"));continue
        parents[rb]=ra
    keys=list(records)
    for i,a in enumerate(keys):
        av=records[a]["normalized"]
        for b in keys[i+1:]:
            bv=records[b]["normalized"]
            if root(a)==root(b):continue
            if av["endpoint"]!=bv["endpoint"] or av["area"]!=bv["area"]:continue
            if max(av["address"],bv["address"])>=min(av["address"]+av["span"],bv["address"]+bv["span"]):continue
            diff={k:dict(left=av.get(k),right=bv.get(k)) for k in set(av)|set(bv) if av.get(k)!=bv.get(k)}
            conflicts.append(dict(code="point-overlap",left=list(a),right=list(b),shareCandidate=not diff,differences=diff,
                message="explicitly share equal bindings, or supply a guarded point change; no automatic range intersection"))
    emitted=set();point_names={}
    for key in keys:
        representative=root(key);mid,pn=key;outname=maps[representative[0]]["points"][representative[1]];maps[mid]["points"][pn]=outname
        if representative in emitted:continue
        emitted.add(representative)
        if outname.casefold() in point_names:conflicts.append(dict(code="point-name",name=outname));continue
        point_names[outname.casefold()]=representative
        raw=copy.deepcopy(records[representative]["raw"]);raw["名称"]=outname
        if raw["设备"]!="Local HMI":raw["设备"]=maps[representative[0]]["devices"][raw["设备"]]
        q["点位"].append(raw)
    rowmap=[]
    for m in modules:
        mid=m["id"];mmap=maps[mid];old=m["q"];start=len(q["页面"])
        for pi,page in enumerate(old["页面"]):
            new=copy.deepcopy(page);new["窗口"]=mmap["pages"][page["窗口"]]
            new["样式"]={**old.get("样式",{}),**page.get("样式",{})}
            # Freeze implicit keys, labels and navigation before renaming symbols.
            for ri,row in enumerate(new["行"]):
                row["标识"]=layout.row_name(page["行"][ri])
                if "点位" in row:
                    row.setdefault("标签",row["点位"]);row["点位"]=mmap["points"][row["点位"]]
                rowmap.append(dict(module=mid,sourcePath=f"/页面/{pi}/行/{ri}",destinationPath=f"/页面/{start+pi}/行/{ri}"))
            buttons=copy.deepcopy(page["按钮"]) if "按钮" in page else engine.default_buttons(old,page["窗口"])
            for bi,b in enumerate(buttons):
                b.setdefault("标识",b["名称"])
                if "目标窗口" in b:b["目标窗口"]=mmap["pages"][b["目标窗口"]]
                if "执行宏" in b:b["执行宏"]=mmap["macros"][b["执行宏"]]
                rowmap.append(dict(module=mid,sourcePath=f"/页面/{pi}/按钮/{bi}" if "按钮" in page else f"/页面/{pi}/窗口",
                    sourceDerived="按钮" not in page,derivedOrdinal=bi if "按钮" not in page else None,
                    destinationPath=f"/页面/{start+pi}/按钮/{bi}"))
            new["按钮"]=buttons;q["页面"].append(new)
            rowmap.append(dict(module=mid,sourcePath=f"/页面/{pi}/标题",destinationPath=f"/页面/{start+pi}/标题"))
        for macro in old["宏"]:
            new=copy.deepcopy(macro);new["名称"]=mmap["macros"][macro["名称"]]
            for action in new["动作"]:
                for k in ("目标点","来源点"):
                    if k in action:action[k]=mmap["points"][action[k]]
            if "条件" in new:new["条件"]["点位"]=mmap["points"][new["条件"]["点位"]]
            q["宏"].append(new)
        for tag in old.get("地址标签",[]):
            new=copy.deepcopy(tag);new["名称"]=mmap["tags"][tag["名称"]];q.setdefault("地址标签",[]).append(new)
        for art in old.get("原生图库",[]):
            new=copy.deepcopy(art);new["名称"]=mmap["artwork"][art["名称"]]
            for target in new["目标"]:target["窗口"]=mmap["pages"][target["窗口"]]
            q.setdefault("原生图库",[]).append(new)
        if old.get("共用配置"):
            shared=q.setdefault("共用配置",{})
            for edge in old["共用配置"].get("底层引用",[]):shared.setdefault("底层引用",[]).append({"页面":mmap["pages"][edge["页面"]],"底层":mmap["pages"][edge["底层"]]})
            shared.setdefault("开机宏",[]).extend(mmap["macros"][n] for n in old["共用配置"].get("开机宏",[]))
    added_links=[]
    for li,link in enumerate(args.get("links",[])):
        engine.keys(link,("from","to","name"),("id",))
        for side in ("from","to"):engine.keys(link[side],("module","window"))
        try:
            f=maps[link["from"]["module"]]["pages"][link["from"]["window"]];t=maps[link["to"]["module"]]["pages"][link["to"]["window"]]
        except KeyError as exc:raise ValueError("cross-module navigation references unknown module/page") from exc
        page=next(p for p in q["页面"] if p["窗口"]==f)
        ident=link.get("id","merge_link_"+str(len(page["按钮"])))
        page["按钮"].append({"名称":link["name"],"目标窗口":t,"标识":ident})
        added_links.append(dict(inputPath=f"/links/{li}",window=f,control="按钮."+ident,target=t))
    merged_model=[];macro_map=[];controls=[]
    if not conflicts:
        try:
            merged_model,_,_,merged_ops=engine.plan(q,profile,origins=True)
            expected={(p["title"],o["key"]):o for p in merged_model for o in p["objects"]}
            for m in modules:
                mid=m["id"];oldmodel,_,_,oldops=auth.model(m["q"])
                old_objects={(p["title"],o["key"]):o for p in oldmodel for o in p["objects"]}
                for macro in oldops.macros:
                    newname=maps[mid]["macros"][macro["name"]];target=next(v for v in merged_ops.macros if v["name"]==newname)
                    macro_map.append(dict(module=mid,sourceName=macro["name"],sourceId=macro["id"],sourceBodySha256=auth.native.digest(macro["body"].encode()),
                        destinationName=newname,destinationId=target["id"],destinationBodySha256=auth.native.digest(target["body"].encode())))
                for p in m["view"]["pages"]:
                    for o in p["objects"]:
                        dest=(maps[mid]["pages"][p["title"]],o["key"]);e=expected[dest]
                        readback={k:e[k] for k in ("kind","rect","device","area","address","dataType","decimals","limits","engineering","target","macro") if k in e}
                        if e["kind"] not in ("数值输入","数显"):readback.pop("decimals",None)
                        if e["kind"]!="数值输入":readback.pop("limits",None)
                        controls.append(dict(module=mid,sourceWindow=p["title"],sourceWindowId=p["id"],sourceControl=o["key"],sourceRecordSha256=o["recordSha256"],
                            destinationWindow=dest[0],destinationWindowId=next(pg["id"] for pg in merged_model if pg["title"]==dest[0]),destinationControl=dest[1],
                            sourcePath=old_objects[(p["title"],o["key"])]["origin"],sourcePoint=old_objects[(p["title"],o["key"])].get("point"),
                            expected=readback,
                            before={k:o[k] for k in ("kind","rect","device","area","address","dataType","decimals","limits","engineering","target","macroId") if k in o}))
        except (ValueError,KeyError,TypeError) as exc:conflicts.append(dict(code="merged-plan",message=str(exc)))
    return dict(canBuild=not conflicts,conflicts=conflicts,request=q,redirects=maps,rowMap=rowmap,macroMap=macro_map,controlMap=controls,addedLinks=added_links,
                pointChanges=[dict(module=k[0],point=k[1],after=v) for k,v in edits.items()],
                limitation="supported direct-page public models rebuilt, never arbitrary private records; Local HMI assumes one combined target; endpoint equality is configuration identity, not PLC hardware proof; old compile/GUI acceptance is not inherited")
