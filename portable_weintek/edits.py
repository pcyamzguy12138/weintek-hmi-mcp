# Source: pcyamzguy12138/weintek-hmi-mcp
"""Transactional edits to selected objects in an indexed source, never to the runtime."""
import json
from html import escape
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

if __package__:from . import engine,native,layout,source_view,typed_controls as typed,chart_display,project_ops
else:import engine,native,layout,source_view,typed_controls as typed,chart_display,project_ops


def expand_group(view,spec):
    engine.keys(spec,("window","group","role","rows","style"))
    rows=spec["rows"]
    if not isinstance(rows,list) or not 1<=len(rows)<=128 or any(type(n)!=int or n<1 for n in rows) or len(set(rows))!=len(rows):
        raise ValueError("rows 须列出 1~128 个不同的正整数行号")
    p=project_ops.page_by_name(view,spec["window"]);changes=[]
    for row in rows:
        matches=project_ops.select_control(p,dict(group=spec["group"],role=spec["role"],row=row))
        if len(matches)!=1:raise ValueError(f"第 {row} 行的目标不是唯一控件，未写入")
        changes.append(dict(window=p["title"],control=matches[0]["key"],style=spec["style"]))
    return changes


def audit(before,after,targets):
    old={(p["title"],o["key"]):o for p in before["pages"] for o in p["objects"]}
    new={(p["title"],o["key"]):o for p in after["pages"] for o in p["objects"]}
    if old.keys()!=new.keys():raise ValueError("局改增删了对象")
    fields=("device","area","address","writable","dataType","decimals","limits","engineering","condition","acknowledgeAddress")
    binds=lambda o:{k:o[k] for k in fields if k in o}
    drift=[k for k in old if k not in targets and old[k]["recordSha256"]!=new[k]["recordSha256"]]
    tables=[k for k in ("devices","recipes","macros","alarms","sampling") if before[k]!=after[k]]
    if drift or tables:raise ValueError(f"局改影响其他记录：{drift} {tables}")
    return dict(checkedControls=len(old),unchangedNonTargets=len(old)-len(targets),nonTargetRecordChanges=drift,
                checkedBoundControls=sum(bool(binds(o)) for o in old.values()),bindingChanges=[
                dict(window=k[0],control=k[1],before=binds(old[k]),after=binds(new[k])) for k in old if binds(old[k])!=binds(new[k])],
                nativeTableChanges=tables)


def review_html(receipt):
    def cell(o,viewport):
        l,t,r,b=o["rect"];x0,y0,x1,y1=viewport
        drawing=o.get("drawing",{});fill=escape(str(drawing.get("fill") or "#f1f5f5"),quote=True)
        scene=f'<rect x="{l}" y="{t}" width="{r-l}" height="{b-t}" fill="{fill}" stroke="#a0b1af"/>'
        if fonts:=o.get("fonts"):
            font=fonts[0];x,y=font["position"];pt=font["size"];content=o.get("text","")
            if o.get("kind")=="数显" and o.get("text")=="#####" and font["family"]=="Arial" and pt==18:
                mode=o.get("numericFormatMode")
                if mode in (0,1,2):
                    content="00123" if mode==1 else "123"
                    if mode==2:x+=(5-len(content))*13
            scene+=f'<text x="{x}" y="{y+round(pt*4/3*.82)}" font-size="{pt*4/3}" font-family="{escape(font["family"],quote=True)}" fill="{escape(font["color"],quote=True)}">{escape(content)}</text>'
        return f'<svg role="img" aria-label="控件位置示意" viewBox="{x0-2} {y0-2} {x1-x0+4} {y1-y0+4}">{scene}</svg>'
    rows=[]
    for item in receipt["objects"]:
        left,right=item["before"],item["after"];a,b=left["rect"],right["rect"]
        vp=[min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])]
        fields=", ".join(sorted(k for k in left.keys()|right.keys() if left.get(k)!=right.get(k)))
        addr=" · ".join(str(left[k]) for k in ("device","area","address") if k in left)
        rows.append("<tr><th>"+escape(item["window"]+" / "+item["control"])+"<small>"+escape(addr)+
                    "</small></th><td>"+cell(left,vp)+"</td><td>"+cell(right,vp)+"</td><td>"+escape(fields)+"</td></tr>")
    counts=receipt["audit"]
    return ('''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>工程局改对照</title>
<style>*{box-sizing:border-box}body{font:15px system-ui,sans-serif;color:#22312f;margin:32px auto;padding:0 20px;max-width:1250px}h1{font-size:26px}p,small{color:#52635e}small{display:block}section{overflow:auto}table{border-collapse:collapse;width:100%;text-align:left}td,th{border-bottom:1px solid #ccd7d3;padding:10px}th{font-weight:600}svg{display:block;width:220px;max-height:110px}code{overflow-wrap:anywhere}</style>
<h1>工程局改对照</h1><p>由改前和改后的 CMTP 回读生成。框内按同一坐标比例绘制；数显采用示意值 123，不是现场数据或官方仿真截图。未绘制原生皮肤。</p>'''
            +f'<p>修改 {len(rows)} 个控件，其他 {counts["unchangedNonTargets"]} 个记录逐字节相同；绑定差异 {len(counts["bindingChanges"])} 处。</p>'
            +'<section><table><thead><tr><th>窗口 / 控件</th><th>改前</th><th>改后</th><th>变化字段</th></tr></thead><tbody>'
            +''.join(rows)+'</tbody></table></section><p>原工程：<code>'+receipt["sourceSha256"]+'</code><br>新工程：<code>'+receipt["resultSha256"]+'</code></p></html>')


def modify(args):
    engine.keys(args,("project","expected_sha256","dest"),("index","changes","group_edit"))
    if ("changes" in args)==("group_edit" in args):raise ValueError("changes 与 group_edit 必须且只能提供一个")
    view,spans,raw,idx=source_view.records(args["project"],args.get("index"))
    if args["expected_sha256"]!=view["sourceSha256"]:raise ValueError("原工程版本已变化")
    changes=expand_group(view,args["group_edit"]) if "group_edit" in args else args["changes"]
    if not isinstance(changes,list) or not 1<=len(changes)<=128:raise ValueError("一次提交 1~128 个不同控件")
    head,body=native.decode(raw)
    windows={p["title"]:p["id"] for p in view["pages"]}
    boxes={(p["title"],o["key"]):o["rect"] for p in view["pages"] for o in p["objects"]}
    seen=set();patches=[];log=[]
    for change in changes:
        engine.keys(change,("window","control"),("rect","text","style","target","limits","align_to","drawing_style"))
        where=(change["window"],change["control"])
        if len(change)==2 or where in seen or where not in spans:raise ValueError("需提供改动，且每个控件必须存在、仅出现一次："+str(where))
        seen.add(where);at,n=spans[where];rec=body[at:at+n];before=source_view.control(rec)
        ent=idx["pages"][where[0]][where[1]];typ=rec[2];rect=before["rect"];new=change.get("rect",rect)
        if "align_to" in change:
            spec=change["align_to"];engine.keys(spec,("control","edge"))
            if "rect" in change or spec["control"]==where[1] or (where[0],spec["control"]) not in boxes:raise ValueError("参照对齐需要同页其他控件，不能同时指定矩形")
            x,y,z,b=boxes[where[0],spec["control"]];l,t,r,d=rect
            offsets={"left":(x-l,0),"right":(z-r,0),"centerX":((x+z-l-r)//2,0),"top":(0,y-t),"bottom":(0,b-d),"centerY":(0,(y+b-t-d)//2)}
            if spec["edge"] not in offsets:raise ValueError("对齐支持 left/right/centerX/top/bottom/centerY")
            dx,dy=offsets[spec["edge"]];new=[l+dx,t+dy,r+dx,d+dy]
        w,h=view["canvas"]
        if not isinstance(new,list) or len(new)!=4 or any(type(x)!=int for x in new) or not (0<=new[0]<new[2]<=w and 0<=new[1]<new[3]<=h):
            raise ValueError("无效或越界矩形")
        edits=[];f=native.fields(rec)
        if "drawing" in before:
            if set(change)-{"window","control","rect","align_to","drawing_style"}:raise ValueError("图元请用 drawing_style 修改外观")
            if __package__:from . import drawing
            else:import drawing
            rec=drawing.edit(rec,before,new,change.get("drawing_style",{}),view["canvas"])
        elif "drawing_style" in change:raise ValueError("drawing_style 只能用于绘图元件")
        elif new!=rect:
            if typ==41:
                delta=f[0][1]-17;oid=struct.unpack_from("<i",rec,2592+delta)[0]
                spec=dict(before,rect=new);rec=chart_display.control(spec,oid);f=native.fields(rec)
            else:
                roff=740 if typ==50 else f[13 if typ==23 else 23 if typ in (29,30) else 12][0]-63
                edits.append((roff,roff+16,native.P(*new)))
                for i in layout.font_indices(typ):
                    p=f[i][1]+1;x,y=struct.unpack_from("<2i",rec,p)
                    edits.append((p,p+8,native.P(x+new[0]-rect[0],y+new[1]-rect[1])))
        if "text" in change:
            if typ not in (21,25,33):raise ValueError("只有文本、位键和功能键可局改标题")
            value=engine.text(change["text"],52 if typ==21 else 18)
            edits.extend((f[i][0],f[i][1],native.string(value)) for i in ((12,) if typ==21 else (12,14)))
        if "target" in change:
            if before["kind"]!="换页" or change["target"] not in windows:raise ValueError("需要换页键及现有目标页名")
            p=f[11][1]+2;edits.append((p,p+2,struct.pack("<H",windows[change["target"]])))
        if "limits" in change:
            if typ!=29:raise ValueError("限值只能用于现有可写数值输入")
            operand=f'"{before["device"]}", {before["area"]}, {before["address"]}, 1'
            if any(operand in m["body"] for m in view["macros"]):
                raise ValueError("该点位也被宏或配方引用，请从统一需求改限值并重新生成，以同步保护条件")
            peers=[o for p in view["pages"] for o in p["objects"] if o["kind"]=="数值输入" and all(o.get(k)==before[k] for k in ("device","area","address"))]
            if len(peers)>1:raise ValueError("共用点位有多处可写入口，请通过统一需求同步调整")
            bounds=typed._limits(before["dataType"],change["limits"])
            if "engineering" in before:typed.scaling(before["dataType"],before["decimals"],bounds,before["engineering"])
            p=f[11][1]+4;edits.append((p,p+16,struct.pack("<2d",*bounds)))
        updated=native.splice(rec,edits)
        if "style" in change:
            st=layout.style(change["style"])
            updated=layout.restyle(native,updated,dict(style=st,key=where[1],kind=before["kind"],rect=new))
        after=source_view.control(updated)
        if after["rect"]!=new or ("text" in change and after["text"]!=change["text"]) or ("target" in change and after["target"]!=windows[change["target"]]) or ("limits" in change and after["limits"]!=change["limits"]):
            raise ValueError("改后对象回读不符")
        if updated==body[at:at+n]:raise ValueError("控件未发生实际变化："+where[1])
        boxes[where]=new;patches.append((at,at+n,updated))
        marker=native.P(*new);ent.update(length=len(updated),start=updated[:8].hex(),sha=native.digest(updated),
              rect=new,rectOffset=updated.find(marker) if updated.count(marker)==1 else -1)
        log.append(dict(window=where[0],control=where[1],before=before,after=after))
    for (p,k),a in boxes.items():
        if idx["pages"][p][k]["kind"] in ("直线","矩形"):continue
        for (q,j),b in boxes.items():
            if idx["pages"][q][j]["kind"] in ("直线","矩形"):continue
            if p==q and k<j and max(a[0],b[0])<min(a[2],b[2]) and max(a[1],b[1])<min(a[3],b[3]):raise ValueError(f"改后重叠：{p}/{k}、{j}")
    result=native.encode(head,native.splice(body,patches));idx["sourceSha256"]=native.digest(result)
    out=Path(args["dest"]).resolve()
    if out.exists():raise ValueError("输出目录必须是新目录")
    out.parent.mkdir(parents=True,exist_ok=True)
    receipt=dict(sourceSha256=view["sourceSha256"],resultSha256=idx["sourceSha256"],objects=log,deviceActions=False)
    with TemporaryDirectory(dir=out.parent) as temp:
        d=Path(temp)/"edit";d.mkdir();(d/"Demo.cmtp").write_bytes(result)
        (d/"layout-index.json").write_text(json.dumps(idx,ensure_ascii=False,indent=2),encoding="utf8")
        checked=source_view.inspect(d/"Demo.cmtp")
        receipt["audit"]=audit(view,checked,seen)
        if all("limits" not in ch for ch in changes) and receipt["audit"]["bindingChanges"]:raise ValueError("非限值修改影响了控件绑定")
        actual={(p["title"],o["key"]):o for p in checked["pages"] for o in p["objects"]}
        for item in log:
            o=actual[item["window"],item["control"]]
            if any(o.get(k)!=v for k,v in item["after"].items()):raise ValueError("最终工程与预期局改不符")
        (d/"change.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8")
        persistent=dict(schema="weintek-control-changes/1",sourceSha256=view["sourceSha256"],resultSha256=idx["sourceSha256"],items=changes)
        (d/"change-set.json").write_text(json.dumps(persistent,ensure_ascii=False,indent=2),encoding="utf8")
        (d/"compare.html").write_text(review_html(receipt),encoding="utf8")
        d.rename(out)
    return dict(project=str(out/"Demo.cmtp"),sourceSha256=receipt["sourceSha256"],resultSha256=idx["sourceSha256"],
                changedControls=len(log),audit=receipt["audit"],receipt=str(out/"change.json"),comparison=str(out/"compare.html"),changeSet=str(out/"change-set.json"))
