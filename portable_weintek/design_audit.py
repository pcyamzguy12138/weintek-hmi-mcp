# Source: pcyamzguy12138/weintek-hmi-mcp
"""Inspect layout evidence, offer bounded rectangle fixes, or lint embedded macros."""
import csv
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
if __package__:from . import engine,macro_lab,native,project_ops,source_view
else:import engine,macro_lab,native,project_ops,source_view


def overlap(a,b):
    return max(a[0],b[0])<min(a[2],b[2]) and max(a[1],b[1])<min(a[3],b[3])


def fix(box,obstacles,w,h):
    l,t,r,b=box;sw=r-l;sh=b-t
    if not 0<sw<=w or not 0<sh<=h:return None
    lx=min(max(0,l),w-sw);ty=min(max(0,t),h-sh)
    xs={0,w-sw,lx};ys={0,h-sh,ty}
    for a in obstacles:
        xs.update((a[0]-sw,a[2]));ys.update((a[1]-sh,a[3]))
    ordered=sorted(((x,y) for x in xs if 0<=x<=w-sw for y in ys if 0<=y<=h-sh),
                   key=lambda v:((v[0]-l)**2+(v[1]-t)**2,abs(v[0]-l),v[1],v[0]))
    for x,y in ordered:
        proposal=[x,y,x+sw,y+sh]
        if not any(overlap(proposal,o) for o in obstacles):return proposal
    return None


def layout_report(a):
    view,spans,raw,idx=source_view.records(a["project"],a.get("index"));w,h=view["canvas"]
    checked=project_ops.layout_check({k:a[k] for k in ("project","layout","index") if k in a})
    reasons=[];suggest=[];inventory=[]
    for p in view["pages"]:
        boxes=[o["rect"] for o in p["objects"]];locked=[];move=[]
        for i,o in enumerate(p["objects"]):
            rect=boxes[i];l,t,r,b=rect
            at,n=spans[p["title"],o["key"]];item=dict(window=p["title"],control=o["key"],kind=o["kind"],rect=rect,recordOffset=at,recordBytes=n,recordSha256=o["recordSha256"],text=o.get("text",""),fonts=o.get("fonts",[]))
            inventory.append(item)
            if "drawing" in o:continue
            if not (0<=l<r<=w and 0<=t<b<=h) or any(overlap(rect,other) for other in locked):move.append(o)
            else:locked.append(rect)
            for f in item["fonts"]:
                x,y=f["position"]
                if not (l<=x<r and t<=y<b):reasons.append(dict(window=p["title"],control=o["key"],code="font-anchor-outside",position=[x,y]))
                if b-t<f["size"]:reasons.append(dict(window=p["title"],control=o["key"],code="box-shorter-than-font-size",fontSize=f["size"]))
        for o in move:
            proposed=fix(o["rect"],locked,w,h)
            if proposed is None:reasons.append(dict(window=p["title"],control=o["key"],code="no-fit-without-resizing"));continue
            suggest.append(dict(window=p["title"],control=o["key"],oldRect=o["rect"],recordSha256=o["recordSha256"],rect=proposed));locked.append(proposed)
    return dict(sourceSha256=view["sourceSha256"],audit=checked,fontAndPlacementFindings=reasons,objects=inventory,proposed=suggest,
                applyArguments=dict(project=str(a["project"]),expected_sha256=view["sourceSha256"],changes=[{k:r[k] for k in ("window","control","rect")} for r in suggest],**({"index":str(a["index"])} if "index" in a else {})) if suggest else None,
                clicked=False,ocrUsed=False,scope="managed native objects; font anchors are not text glyph extents")


def lint(a):
    v=source_view.inspect(a["project"],a.get("index"));ids={m["id"]:m["name"] for m in v["macros"]};rows=[]
    for m in v["macros"]:
        body=m["body"];issues=[];uses=[];unknown=[]
        try:macro_lab.parse(body);supported=True
        except (ValueError,SyntaxError) as exc:issues.append(dict(code="outside-scalar-model",message=str(exc)));supported=False
        for i,line in enumerate(body.splitlines(),1):
            if not re.search(r"\b(?:SetData|GetData)\s*\(",line):continue
            match=re.fullmatch(r'\s*(SetData|GetData)\(\s*(\w+)\s*,\s*"([^"]+)"\s*,\s*(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)\s*',line)
            if not match:unknown.append(dict(line=i,source=line));continue
            action,var,device,area,address,count=match.groups();uses.append(dict(line=i,action=action,device=device,area=area,address=int(address),count=int(count),variable=var))
        keys=[dict(window=p["title"],key=o["key"]) for p in v["pages"] for o in p["objects"] if o.get("macroId")==m["id"]]
        rows.append(dict(name=m["name"],id=m["id"],bodySha256=native.digest(body.encode()),supportedByMemoryModel=supported,issues=issues,directIO=uses,unresolvedIO=unknown,buttons=keys))
    return dict(sourceSha256=v["sourceSha256"],macros=rows,allWithinScalarModel=all(r["supportedByMemoryModel"] for r in rows),vendorCompiled=False)


def run(a):
    mode=a.get("mode")
    if mode not in ("layout","lint"):raise ValueError("mode: layout/lint")
    engine.keys(a,("mode","project"),("index","dest","layout") if mode=="layout" else ("index","dest"))
    result=layout_report(a) if mode=="layout" else lint(a)
    if "dest" not in a:return result
    out=Path(a["dest"]).resolve()
    if out.exists():raise ValueError("审查导出须为新目录")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        d=Path(tmp)/"report";d.mkdir()
        (d/"report.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        rows=result["objects" if mode=="layout" else "macros"]
        cols=(["window","control","kind","rect","text","recordOffset","recordSha256"] if mode=="layout" else ["name","id","bodySha256","issues","directIO","unresolvedIO","buttons"])
        with (d/"records.csv").open("x",encoding="utf-8-sig",newline="") as f:
            writer=csv.writer(f);writer.writerow(cols)
            for row in rows:
                cells=[v if isinstance(v,str) else json.dumps(v,ensure_ascii=False) for v in (row[c] for c in cols)]
                writer.writerow(["'"+v if v.startswith(("=","+","-","@","\t","\r")) else v for v in cells])
        (d/"summary.md").write_text(f"# {mode}\n\nSource SHA-256: {result['sourceSha256']}\n\nRecords: {len(rows)}\n\nSee records.csv and report.json for observations; no device action.\n",encoding="utf8")
        d.rename(out)
    return dict(report=str(out/"report.json"),csv=str(out/"records.csv"),records=len(rows),sourceSha256=result["sourceSha256"])
