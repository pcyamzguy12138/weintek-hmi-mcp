# Source: pcyamzguy12138/weintek-hmi-mcp
"""Data-driven public parameter pages. No project donors or device actions."""
import copy
import hashlib
import json

if __package__:
    from . import engine, layout, modbus, typed_controls as typed, source_view
else:
    import engine, layout, modbus, typed_controls as typed, source_view


SPEC = "weintek-parameter-groups/1"
MAP = "weintek-parameter-groups-map/1"
ROLES = {"setpoint","command","enable","feedback","status","readout"}
WRITES = {"setpoint","command","enable"}
FEEDBACK = {"feedback","status"}


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def identifier(value):
    engine.text(value,24)
    if any(c in value for c in "/~."):raise ValueError("group/row/column IDs cannot contain /, ~ or .")
    return value


def profile(q):
    p=engine.profiles().get(q.get("母版"))
    if not p:raise ValueError("unknown public template")
    return p


def binding_slots(b):
    return {(b["device"],b["area"],i) for i in range(b["address"],b["address"]+b["span"])}


def points(q):
    net=modbus.devices(q["通讯"]);result={};issues=[];taken={}
    for i,row in enumerate(q["点位"]):
        try:
            name=engine.text(row["名称"],32);b=typed.point(row,net)
            if name in result:raise ValueError("duplicate point name")
            for slot in binding_slots(b):
                if slot in taken:raise ValueError("point span overlaps "+taken[slot])
            for slot in binding_slots(b):taken[slot]=name
            result[name]=b
        except (ValueError,KeyError,TypeError) as exc:issues.append(dict(code="point",path="/点位/"+str(i),message=str(exc)))
    return result,issues


def kind(role,b,explicit=None):
    if role not in ROLES:raise ValueError("unsupported semantic role")
    bit=b["dataType"]=="BOOL"
    default=("切换" if bit else "数值输入") if role in WRITES else ("指示灯" if bit else "数显")
    value=explicit or default;typed.validate_kind(b,value)
    if role in WRITES and value not in {"数值输入",*typed.BIT_ACTIONS}:raise ValueError("write role requires an input/action control")
    if role not in WRITES and value not in ("指示灯","数显"):raise ValueError("feedback/readout role must never write")
    if role=="setpoint" and bit or role in ("enable","status") and not bit:raise ValueError("role and BOOL/numeric point type disagree")
    return value


def generate(spec):
    digest(spec)
    engine.keys(spec,("schema","project","template","points","groups","pages"),("communications","styles","min_touch"))
    if spec["schema"]!=SPEC:raise ValueError("unsupported parameter-group specification")
    q={"schema":"weintek-project-assembly/1","母版":spec["template"],"项目名":spec["project"],
       "点位":copy.deepcopy(spec["points"]),"通讯":copy.deepcopy(spec.get("communications",[])),"页面":[],"配方":[],"宏":[],"报警":[]}
    p=profile(q);pts,issues=points(q)
    if issues:raise ValueError("invalid points: "+json.dumps(issues,ensure_ascii=False))
    if not isinstance(spec["groups"],list) or not 1<=len(spec["groups"])<=100:raise ValueError("groups requires 1..100 definitions")
    groups={};cells_total=0
    for gi,g in enumerate(spec["groups"]):
        engine.keys(g,("id","title","rows"));gid=identifier(g["id"])
        if gid in groups:raise ValueError("duplicate group id")
        engine.text(g["title"],28)
        if not isinstance(g["rows"],list) or not g["rows"]:raise ValueError("group rows cannot be empty")
        rows=[];seen=set()
        for ri,r in enumerate(g["rows"]):
            engine.keys(r,("id","columns"),("label","origin"));rid=identifier(r["id"])
            if rid in seen:raise ValueError("duplicate row id")
            seen.add(rid)
            if not isinstance(r["columns"],list) or not 1<=len(r["columns"])<=4:raise ValueError("row supports 1..4 columns")
            cols=[];column_ids=set()
            for ci,c in enumerate(r["columns"]):
                engine.keys(c,("id","point","role"),("label","kind","unit","range","type","span","style","rect","label_rect","origin"))
                cid=identifier(c["id"])
                if cid in column_ids:raise ValueError("duplicate column id")
                column_ids.add(cid)
                if c["point"] not in pts:raise ValueError("undeclared point: "+str(c["point"]))
                b=pts[c["point"]];widget=kind(c["role"],b,c.get("kind"))
                for field,actual in (("range",b.get("limits")),("type",b["dataType"]),("span",b["span"])):
                    if field in c and c[field]!=actual:raise ValueError("same-point "+field+" assertion conflicts with canonical point: "+c["point"])
                key="pg."+gid+"."+rid+"."+cid
                engine.text(key,90)
                cols.append(dict(column=c,key=key,kind=widget,pointer=f"/groups/{gi}/rows/{ri}/columns/{ci}"))
                cells_total+=1
                if cells_total>100:raise ValueError("at most 100 classified cells per specification")
            commands=set().union(*(binding_slots(pts[c["column"]["point"]]) for c in cols if c["column"]["role"] in WRITES))
            feedback=set().union(*(binding_slots(pts[c["column"]["point"]]) for c in cols if c["column"]["role"] in FEEDBACK))
            if commands&feedback:raise ValueError("feedback/status must be physically separate from command; use role=readout for an echo")
            rows.append((r,cols))
        groups[gid]=(g,rows)
    all_columns=[c["column"] for _,rows in groups.values() for _,cols in rows for c in cols]
    command_slots=set().union(*(binding_slots(pts[c["point"]]) for c in all_columns if c["role"] in WRITES))
    feedback_slots=set().union(*(binding_slots(pts[c["point"]]) for c in all_columns if c["role"] in FEEDBACK))
    if command_slots&feedback_slots:raise ValueError("feedback/status must be physically separate across all groups/rows; use readout for an echo")
    if not isinstance(spec["pages"],list) or not 1<=len(spec["pages"])<=p["maxPages"]:raise ValueError("page count exceeds public template capacity")
    page_ids=[]
    for pg in spec["pages"]:
        engine.keys(pg,("id","groups"),("title","navigation","nav_label"))
        pid=engine.text(pg["id"],18)
        if pid in page_ids:raise ValueError("duplicate page id")
        page_ids.append(pid)
    mapping=[];used_groups=set()
    width,height=p["canvas"]
    if width<height:raise ValueError("parameter-group grid is qualified only for landscape profiles")
    sx,sy=width/1920,height/1080
    def box(values):return [round(v*(sx if i%2==0 else sy)) for i,v in enumerate(values)]
    for pg in spec["pages"]:
        if not isinstance(pg["groups"],list) or not pg["groups"] or len(set(pg["groups"]))!=len(pg["groups"]):raise ValueError("page group references must be nonempty and unique")
        page={"窗口":pg["id"],"标题":pg.get("title",pg["id"]),"行":[],"排版":"列表","控件调整":{},"按钮":[]}
        if type(pg.get("navigation",True)) is not bool:raise ValueError("navigation must be boolean")
        if pg.get("navigation",True):
            for other in spec["pages"]:
                if other["id"]!=pg["id"]:
                    label=engine.text(other.get("nav_label",other["id"]),9)
                    page["按钮"].append({"名称":label,"目标窗口":other["id"],"标识":"nav."+other["id"]})
        logical_row=0
        for gid in pg["groups"]:
            if gid not in groups:raise ValueError("page references unknown group")
            used_groups.add(gid);g,rows=groups[gid]
            for r,cols in rows:
                for col_index,meta in enumerate(cols):
                    c=meta["column"];key=meta["key"];cellw=(1740-24*(len(cols)-1))/len(cols);x=90+col_index*(cellw+24);y=171+logical_row*94
                    label=box([x,y,x+cellw*.43-12,y+58]);rect=box([x+cellw*.43,y,x+cellw,y+58])
                    caption=c.get("label","/".join((g["title"],r.get("label",r["id"]),c["id"])))
                    row={"点位":c["point"],"控件":meta["kind"],"标识":key,"标签":caption}
                    if "unit" in c:row["单位"]=c["unit"]
                    line=len(page["行"]);page["行"].append(row)
                    page["控件调整"][key]={"矩形":copy.deepcopy(c.get("rect",rect))}
                    page["控件调整"][key+".标签"]={"矩形":copy.deepcopy(c.get("label_rect",label))}
                    if "style" in c:page["控件调整"][key]["样式"]=copy.deepcopy(layout.style(c["style"]))
                    mapping.append(dict(window=pg["id"],control=key,point=c["point"],group=gid,row=r["id"],column=c["id"],role=c["role"],
                        specPointer=meta["pointer"],requestPointer=f"/页面/{len(q['页面'])}/行/{line}",
                        originId=gid+"/"+r["id"]+"/"+c["id"],declaredOrigin=copy.deepcopy(c.get("origin",r.get("origin"))),
                        declaredOriginVerified=False))
                logical_row+=1
        if len(page["行"])>p["maxRows"]:raise ValueError("native cell rows exceed per-page capacity; split explicit pages (not merely visual rows)")
        q["页面"].append(page)
    if used_groups!=set(groups):raise ValueError("unused group definitions: "+", ".join(sorted(set(groups)-used_groups)))
    manifest=dict(schema=MAP,requestSha256=digest(q),cells=mapping,minTouch=copy.deepcopy(spec.get("min_touch",[64,40])))
    if spec.get("styles"):q,manifest,_=update(q,manifest,[],spec["styles"])
    report=audit(q,manifest,spec.get("min_touch",[64,40]))
    if not report["canBuild"]:raise ValueError("generated requirement failed audit: "+json.dumps(report["issues"],ensure_ascii=False))
    return q,manifest,report


def mapped_cells(q,manifest=None):
    if manifest is not None:
        engine.keys(manifest,("schema","requestSha256","cells"),("minTouch",))
        if manifest["schema"]!=MAP or manifest["requestSha256"]!=digest(q):raise ValueError("mapping is not pinned to this request")
        cells=copy.deepcopy(manifest["cells"])
    else:
        cells=[dict(window=p["窗口"],control=layout.row_name(r),point=r["点位"],role="unclassified")
               for p in q["页面"] for r in p["行"] if "点位" in r]
    actual={(p["窗口"],layout.row_name(r)):r for p in q["页面"] for r in p["行"] if "点位" in r}
    seen=set()
    for c in cells:
        c["declaredOriginVerified"]=False
        key=(c["window"],c["control"])
        if key in seen or key not in actual or actual[key]["点位"]!=c["point"]:raise ValueError("mapping control/point identity is stale or duplicate")
        seen.add(key)
    if seen!=set(actual):raise ValueError("mapping must cover every point control")
    return cells


def audit(q,manifest=None,min_touch=None,project=None,index=None):
    minimum=min_touch if min_touch is not None else manifest.get("minTouch",[64,40]) if manifest else [64,40]
    if not isinstance(minimum,list) or len(minimum)!=2 or any(type(v) is not int or v<1 for v in minimum):raise ValueError("min_touch must be two positive integer pixels")
    pts,issues=points(q);model=[];cells=mapped_cells(q,manifest);by_key={(c["window"],c["control"]):c for c in cells}
    try:model=engine.plan(q,profile(q),origins=True)[0]
    except (ValueError,KeyError,TypeError) as exc:issues.append(dict(code="engine-plan",message=str(exc)))
    rows=[];command_slots=set();feedback_slots=set();origin_bindings={}
    for c in cells:
        b=pts.get(c["point"]);rec=dict(c,status="invalid" if b is None else "matched")
        if b:
            rec.update(binding=copy.deepcopy(b),rawPoint=copy.deepcopy(next(r for r in q["点位"] if r["名称"]==c["point"])))
            if c.get("originId"):
                old=origin_bindings.setdefault(c["originId"],c["point"])
                if old!=c["point"]:issues.append(dict(code="origin-conflict",control=c["control"],message="same origin ID refers to different canonical points"))
            role=c.get("role")
            if role in WRITES:command_slots|=binding_slots(b)
            if role in FEEDBACK:feedback_slots|=binding_slots(b)
        rows.append(rec)
    shared=command_slots&feedback_slots
    if shared:
        for c in cells:
            if c["point"] in pts and c.get("role") in WRITES|FEEDBACK and binding_slots(pts[c["point"]])&shared:
                issues.append(dict(code="feedback-alias",window=c["window"],control=c["control"],message="command and claimed feedback overlap across the machine"))
    source=None;spans={}
    if project is not None:
        loaded=source_view.records(project,index);source,spans=loaded[0],loaded[1]
    actual={(p["title"],o["key"]):o for p in source["pages"] for o in p["objects"]} if source else {}
    expected_keys={(p["title"],o["key"]) for p in model for o in p["objects"]}
    if source is not None and expected_keys!=set(actual):issues.append(dict(code="source-control-set",message="actual managed object set differs from requirement"))
    unscoped=[]
    for pg in model:
        for o in pg["objects"]:
            if source is not None:
                a=actual.get((pg["title"],o["key"]))
                expected=dict(kind=o["kind"],rect=o["rect"])
                if o["kind"]=="文本":expected["text"]=o["text"]
                if o["kind"]=="换页":expected["target"]=o["target"]
                if not a or any(a.get(k)!=v for k,v in expected.items()):
                    issues.append(dict(code="source-object",window=pg["title"],control=o["key"],message="managed source kind/frame/text/navigation differs"))
            if source is not None and o.get("style"):
                a=actual.get((pg["title"],o["key"]));style=o["style"]
                for prop,field in (("字体","family"),("字号","size"),("文字色","color")):
                    if prop not in style:continue
                    value=style[prop].lower() if prop=="文字色" else style[prop]
                    if not a or not a.get("fonts") or any(f.get(field)!=value for f in a["fonts"]):
                        issues.append(dict(code="source-style",window=pg["title"],control=o["key"],message="actual font does not match semantic style"))
            if "point" not in o:continue
            cell=by_key.get((pg["title"],o["key"]));b=pts.get(o["point"])
            if cell is None or b is None:
                unscoped.append(dict(window=pg["title"],control=o["key"],point=o["point"],reason="engine-generated operation, not an explicit parameter cell"))
                continue
            if cell.get("role") in ROLES:
                try:kind(cell["role"],b,o["kind"])
                except ValueError as exc:issues.append(dict(code="role",control=o["key"],message=str(exc)))
            l,t,r,bottom=o["rect"]
            if o["kind"] in {"数值输入",*typed.BIT_ACTIONS} and (r-l<minimum[0] or bottom-t<minimum[1]):
                issues.append(dict(code="touch-policy",window=pg["title"],control=o["key"],message="source frame is smaller than configured touch policy"))
            if source is not None:
                a=actual.get((pg["title"],o["key"]));checks={k:o[k] for k in ("kind","rect","device","area","address","dataType")}
                if o["kind"] in ("数值输入","数显"):checks["decimals"]=o["decimals"]
                if o["kind"]=="数值输入":
                    checks["limits"]=o["limits"]
                    if "engineering" in o:checks["engineering"]=o["engineering"]
                if not a or any(a.get(k)!=v for k,v in checks.items()):issues.append(dict(code="source-readback",window=pg["title"],control=o["key"],message="actual managed CMTP differs from requirement"))
    for row in rows:
        if row["status"]=="invalid":continue
        row["status"]="matched" if model else "not-validated"
        if any((i.get("control") in (row["control"],row["control"]+".标签") and i.get("window",row["window"])==row["window"]
                or i.get("group")==row.get("group") and i.get("row")==row.get("row") and "group" in i) for i in issues):row["status"]="invalid"
        key=(row["window"],row["control"])
        if source and key in actual:
            obj=actual[key];at,size=spans[key]
            row["nativeIdentity"]=dict(sourceSha256=source["sourceSha256"],recordSha256=obj["recordSha256"],
                recordOffset=at,recordBytes=size,window=next(p["id"] for p in source["pages"] if p["title"]==row["window"]),
                control=row["control"],matched=row["status"]=="matched")
    uses={n:[dict(window=c["window"],control=c["control"],role=c.get("role")) for c in cells if c["point"]==n] for n in pts}
    return dict(canBuild=not issues,requestSha256=digest(q),issues=issues,rows=rows,uses=uses,
                points=len(pts),pages=len(q["页面"]),controls=len(cells),originIdentity="declared semantic identity + pinned request, not private donor qualification",
                feedbackSeparationChecked=bool(cells) and not unscoped and all(c.get("role") in ROLES for c in cells),sourceReadbackChecked=source is not None,
                sourceSha256=source.get("sourceSha256") if source else None,minTouch=minimum,
                sourceScope="public managed windows/objects in the matching index, not unmanaged project objects",
                parameterUseScope="explicit 页面/行/点位 references; macro/recipe/sampling internals remain engine-owned",unscopedPointObjects=unscoped,
                touchEvidence="source object frame policy; no independently calibrated GUI hotzone",compileVerified=False,guiVerified=False,fieldVerified=False)


def update(request,manifest,limits,styles):
    q=copy.deepcopy(request);cells=mapped_cells(q,manifest);before=digest(q);changes=[];claimed=set()
    if not isinstance(limits,list) or not isinstance(styles,list):raise ValueError("limits/styles must be arrays")
    pts={r["名称"]:r for r in q["点位"]}
    for edit in limits:
        engine.keys(edit,("point","before","after"));name=edit["point"]
        if name in claimed or name not in pts:raise ValueError("unknown or duplicate limit change")
        claimed.add(name);row=pts[name]
        current=typed.point(row,modbus.devices(q["通讯"])).get("limits")
        if current is None or current!=edit["before"]:raise ValueError("limit before guard mismatch or point has no writable numeric bounds")
        if not isinstance(edit["after"],list) or len(edit["after"])!=2:raise ValueError("after requires lower/upper bounds")
        row["下限"],row["上限"]=edit["after"]
        typed.point(row,modbus.devices(q["通讯"]))
        changes.append(dict(point=name,before=edit["before"],after=edit["after"],uses=[dict(window=c["window"],control=c["control"]) for c in cells if c["point"]==name]))
    model=engine.plan(q,profile(q))[0];objects={(p["title"],o["key"]):o for p in model for o in p["objects"]};writes={};style_log=[]
    for change in changes:
        change["uses"]=[dict(window=p["title"],control=o["key"],kind=o["kind"]) for p in model for o in p["objects"] if o.get("point")==change["point"]]
    for rule in styles:
        engine.keys(rule,("select","style"),("expected_matches",));select=rule["select"]
        engine.keys(select,(),("window","group","row","column","point","role","kind","part","all"))
        if "all" in select and select["all"] is not True:raise ValueError("all selector must be explicitly true")
        if "expected_matches" in rule and (type(rule["expected_matches"]) is not int or rule["expected_matches"]<1):raise ValueError("expected_matches must be a positive integer")
        if not select or not (set(select)-{"part","all"}) and select.get("all") is not True:raise ValueError("style requires an explicit semantic selector or all=true")
        if select.get("part","control") not in ("control","label","both"):raise ValueError("part is control/label/both")
        style=layout.style(rule["style"])
        if not style:raise ValueError("empty style change")
        selected=[]
        for c in cells:
            o=objects[(c["window"],c["control"])]
            if all((o["kind"] if k=="kind" else c.get(k))==v for k,v in select.items() if k not in ("part","all")):
                for part in (("control","label") if select.get("part")=="both" else (select.get("part","control"),)):
                    key=c["control"]+(".标签" if part=="label" else "")
                    if (c["window"],key) not in objects:raise ValueError("selected label is not a paired point label")
                    selected.append((c["window"],key))
        if not selected or "expected_matches" in rule and len(selected)!=rule["expected_matches"]:raise ValueError("semantic style selector count mismatch")
        for window,key in selected:
            page=next(p for p in q["页面"] if p["窗口"]==window)
            dst=page.setdefault("控件调整",{}).setdefault(key,{}).setdefault("样式",{})
            for prop,value in style.items():
                claim=(window,key,prop)
                if claim in writes and writes[claim]!=value:raise ValueError("conflicting style rules on same semantic object/property")
                writes[claim]=value;dst[prop]=value
        style_log.append(dict(select=copy.deepcopy(select),matches=len(selected),style=copy.deepcopy(style)))
    newmap=dict(schema=MAP,requestSha256=digest(q),cells=cells,minTouch=copy.deepcopy(manifest.get("minTouch",[64,40]) if manifest else [64,40]))
    return q,newmap,dict(beforeRequestSha256=before,requestSha256=digest(q),limits=changes,styles=style_log)


def compare(left,right):
    a,ai=points(left);b,bi=points(right);matches=[];conflicts=[]
    na=modbus.devices(left["通讯"]);nb=modbus.devices(right["通讯"])
    def endpoint(binding,net):
        if binding["device"]=="Local HMI":return ("Local HMI",)
        d=net[binding["device"]];return (d["driver"],d["ip"],d["port"],d["station"])
    for an,av in a.items():
        for bn,bv in b.items():
            if endpoint(av,na)!=endpoint(bv,nb) or av["area"]!=bv["area"]:continue
            if max(av["address"],bv["address"])>=min(av["address"]+av["span"],bv["address"]+bv["span"]):continue
            fields=("address","span","dataType","access","limits","decimals","engineering")
            diff={k:dict(left=av.get(k),right=bv.get(k)) for k in fields if av.get(k)!=bv.get(k)}
            record=dict(left=an,right=bn,differences=diff,
                leftRawPoint=copy.deepcopy(next(p for p in left["点位"] if p["名称"]==an)),
                rightRawPoint=copy.deepcopy(next(p for p in right["点位"] if p["名称"]==bn)))
            (conflicts if diff else matches).append(record)
    return dict(compatible=not(ai or bi or conflicts),sharedPoints=matches,conflicts=conflicts,issues=ai+bi,
                merged=False,limitation="cross-request candidates only; Local HMI assumes a common target; no binary window merging, donor or actual PLC equivalence")
