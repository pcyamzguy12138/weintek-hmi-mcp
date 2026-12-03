# Source: pcyamzguy12138/weintek-hmi-mcp
"""Engineering queries, comparisons and layout checks on actual generated project copies."""
from pathlib import Path
import json
import re

if __package__:from . import engine,source_view
else:import engine,source_view


def canon(v):
    return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)


def read(project,index=None):
    return source_view.inspect(project,index)


def flat(view):
    return [dict(window=p["id"],page=p["title"],**o) for p in view["pages"] for o in p["objects"]]


def page_rows(rows,args):
    q=args.get("query","");start=args.get("offset",0);limit=args.get("limit",100)
    if type(q)!=str or type(start)!=int or start<0 or type(limit)!=int or not 1<=limit<=1000:raise ValueError("分页或查询词无效")
    rows=[r for r in rows if not q or q.casefold() in canon(r).casefold()]
    return dict(total=len(rows),items=rows[start:start+limit],nextOffset=start+limit if start+limit<len(rows) else None)

def page_by_name(view,window):
    pages=[p for p in view["pages"] if window==p["title"] or str(window)==str(p["id"])]
    if len(pages)!=1:raise ValueError("需指定唯一窗口名或编号："+str(window))
    return pages[0]


def group_parts(key):
    match=re.fullmatch(r"组\.(.+)\.([1-9][0-9]*)\.([^.]+)",key)
    return (match[1],int(match[2]),match[3]) if match else None


def select_control(page,spec):
    if "control" in spec:
        engine.keys(spec,("control",));key=spec["control"]
        return [o for o in page["objects"] if o["key"]==key]
    engine.keys(spec,("group","row","role"))
    if not isinstance(spec["group"],str) or type(spec["row"])!=int or spec["row"]<1 or not isinstance(spec["role"],str):
        raise ValueError("组定位需要组名、从 1 开始的行号和角色")
    role={"feedback":("实际","反馈"),"setpoint":("设定",)}.get(spec["role"],(spec["role"],))
    return [o for o in page["objects"] if (g:=group_parts(o["key"])) and
            g[:2]==(spec["group"],spec["row"]) and g[2] in role]


def focused(v,args):
    engine.keys(args,("project","window","intent"),("index","selector"))
    p=page_by_name(v,args["window"]);intent=args["intent"]
    result=dict(sourceSha256=v["sourceSha256"],page=p["title"],window=p["id"],intent=intent,deviceActions=False)
    if intent=="layout":
        if "selector" in args:raise ValueError("layout 返回整页结构，不接受 selector")
        groups={}
        for o in p["objects"]:
            if not (g:=group_parts(o["key"])):continue
            name,row,role=g
            bucket=groups.setdefault(name,dict(rows=set(),roles=set(),rect=o["rect"][:]))
            bucket["rows"].add(row);bucket["roles"].add(role);a=bucket["rect"];b=o["rect"]
            bucket["rect"]=[min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])]
        return dict(**result,canvas=v["canvas"],controlCount=len(p["objects"]),groups=[
            dict(group=name,rowCount=len(g["rows"]),roles=sorted(g["roles"]),contentRect=g["rect"]) for name,g in groups.items()])
    if intent not in ("binding","detail") or not isinstance(args.get("selector"),dict):
        raise ValueError("binding/detail 需要 selector，layout 不需要")
    matches=select_control(p,args["selector"])
    if len(matches)!=1:
        return dict(**result,status="ambiguous" if matches else "not-found",matches=[o["key"] for o in matches])
    o=matches[0]
    if intent=="detail":return dict(**result,status="ok",control=o)
    if "address" not in o:return dict(**result,status="not-bound",control=o["key"])
    return dict(**result,status="ok",control=o["key"],binding={k:o[k] for k in
                ("device","area","address","dataType","writable","decimals","limits","engineering","condition") if k in o})


def inspect(args):
    engine.keys(args,("project",),("index","section","window","query","offset","limit","intent","selector"))
    v=read(args["project"],args.get("index"));key=args.get("section","summary")
    if "intent" in args:return focused(v,args)
    if "selector" in args:raise ValueError("selector 需要与 intent 一起使用")
    objects=flat(v);groups={k:v[k] for k in ("devices","recipes","macros","alarms","sampling")}
    groups.update(pages=[{"window":p["id"],"title":p["title"],"count":len(p["objects"])} for p in v["pages"]],
                  controls=objects,bindings=[x for x in objects if "address" in x],
                  navigation=[x for x in objects if "target" in x],texts=[x for x in objects if x.get("text")])
    proof=dict(sourceSha256=v["sourceSha256"],template=v["template"],evidence=v["evidence"],deviceActions=False)
    if key=="summary":
        if "query" in args or "window" in args:raise ValueError("筛选请指定 controls、navigation 或其他清单")
        return dict(**proof,canvas=v["canvas"],counts={k:len(items) for k,items in groups.items()})
    if key not in groups:raise ValueError("可查："+", ".join(groups))
    items=groups[key]
    if "window" in args:
        if key not in ("pages","controls","bindings","navigation","texts"):raise ValueError("该清单没有窗口维度")
        items=[r for r in items if args["window"] in (str(r.get("window")),r.get("page"),r.get("title"))]
    return dict(**proof,section=key,**page_rows(items,args))


def layout_check(args):
    engine.keys(args,("project",),("index","layout"))
    v=read(args["project"],args.get("index"));w,h=v["canvas"];issues=[];windows={p["id"] for p in v["pages"]}
    edges=[];checked=0;reachable={v["pages"][0]["id"]}
    for p in v["pages"]:
        items=p["objects"];foreground_seen=False
        for i,o in enumerate(items):
            checked+=1;l,t,r,b=o["rect"]
            def issue(code,**kw):issues.append(dict(code=code,window=p["id"],control=o["key"],**kw))
            if "drawing" in o and foreground_seen:issue("background-above-control")
            if "drawing" not in o:foreground_seen=True
            if not 0<=l<r<=w or not 0<=t<b<=h:issue("out-of-bounds",rect=o["rect"])
            for other in items[:i]:
                if "drawing" in o or "drawing" in other:continue
                x,y,z,s=other["rect"]
                if max(l,x)<min(r,z) and max(t,y)<min(b,s):issue("overlap",other=other["key"])
            if o["kind"]=="换页":
                edges.append(dict(window=p["id"],control=o["key"],target=o["target"]))
                if o["target"] not in windows:issue("missing-target",target=o["target"])
    while True:
        nxt=reachable|{e["target"] for e in edges if e["window"] in reachable and e["target"] in windows}
        if nxt==reachable:break
        reachable=nxt
    drift=[]
    if "layout" in args:
        doc=engine.load(args["layout"])
        if doc.get("canvas")!=v["canvas"]:drift.append(dict(field="canvas",expected=doc.get("canvas"),actual=v["canvas"]))
        def mapped(pages):return {(p["id"],o["key"]):o for p in pages for o in p["objects"]}
        a=mapped(doc["pages"]);b=mapped(v["pages"])
        for wid,key in sorted(a.keys()|b.keys()):
            old=a.get((wid,key));new=b.get((wid,key))
            if old is None or new is None:drift.append(dict(window=wid,control=key,field="presence"));continue
            for field in ("kind","rect","target","drawing","layer"):
                if old.get(field)!=new.get(field):drift.append(dict(window=wid,control=key,field=field,expected=old.get(field),actual=new.get(field)))
    return dict(ok=not issues and not drift,sourceSha256=v["sourceSha256"],checkedControls=checked,edges=edges,
                issues=issues,layoutDifferences=drift,unreachableFromFirstByNavButtons=sorted(windows-reachable),
                scope="Managed windows, native rectangles and navigation keys; no OCR, clicks or runtime assertions.")


def entity_map(v):
    out={("项目","模板"):v["template"],("项目","画布"):v["canvas"]}
    for p in v["pages"]:
        out["窗口",p["title"]]=dict(id=p["id"])
        for o in p["objects"]:
            out["控件",p["title"],o["key"]]={k:v for k,v in o.items() if k not in ("key","origin","recordSha256")}
    for kind,items,field in (("通讯","devices","name"),("配方","recipes","name"),("宏","macros","name"),
                              ("报警","alarms","number"),("采样","sampling","name")):
        for r in v[items]:out[kind,str(r[field])]=r
    return out


def compare(args):
    engine.keys(args,("before","after"),("before_index","after_index","limit","offset","query"))
    l=read(args["before"],args.get("before_index"));r=read(args["after"],args.get("after_index"))
    a=entity_map(l);b=entity_map(r);changes=[]
    for k in sorted(a.keys()|b.keys()):
        if a.get(k)==b.get(k):continue
        old=a.get(k);new=b.get(k)
        fields=sorted(x for x in old.keys()|new.keys() if old.get(x)!=new.get(x)) if isinstance(old,dict) and isinstance(new,dict) else []
        changes.append(dict(identity=list(k),change="added" if k not in a else "removed" if k not in b else "modified",
                            fields=fields,before={x:old.get(x) for x in fields} if fields else old,
                            after={x:new.get(x) for x in fields} if fields else new))
    return dict(beforeSha256=l["sourceSha256"],afterSha256=r["sourceSha256"],sameBytes=l["sourceSha256"]==r["sourceSha256"],
                semanticChangeCount=len(changes),scope="Managed objects and supported native tables only.",**page_rows(changes,args))
