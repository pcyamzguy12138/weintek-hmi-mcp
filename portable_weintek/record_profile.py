# Source: pcyamzguy12138/weintek-hmi-mcp
"""Inspect supported source signatures; apply only guarded, size-preserving profile changes."""
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
if __package__:from . import engine,file_audit_core as files,native,native_candidates as records,source_view
else:import engine,file_audit_core as files,native,native_candidates as records,source_view

def locate(b,kind,term):
    if kind=="text":return records._text_layout_candidates(b,term)[1]
    if kind=="palette":return records._dynamic_image_palette_candidates(b,term)
    if kind=="navigation":return records._navigation_target_candidates(b)
    raise ValueError("kind: text/palette/navigation")

def run(a):
    mode=a["mode"]
    engine.keys(a,("mode","project"),("kind","term","limit","offset","dest","expected_sha256","guard","value","index"))
    p=Path(a["project"]).resolve(strict=True);raw=files.read_bytes(p);head,body=native.decode(raw);pin=native.digest(raw)
    if native.encode(head,body)!=raw:raise ValueError("不能逐字节重建该普通工程")
    if a.get("expected_sha256",pin)!=pin:raise ValueError("源工程指纹不符")
    start=a.get("offset",0);lim=a.get("limit",100)
    if type(start)!=int or start<0 or type(lim)!=int or not 1<=lim<=1000:raise ValueError("分页无效")
    if mode=="assets":
        assets,counts=records._extract_assets(body,start+lim+1)
        items=[{k:x for k,x in v.items() if k!="data"} for v in assets[start:start+lim]]
        if "dest" in a:
            d=Path(a["dest"]).resolve()
            if d.exists():raise ValueError("需要新导出目录")
            d.parent.mkdir(parents=True,exist_ok=True)
            with TemporaryDirectory(dir=d.parent) as td:
                out=Path(td)/"assets";out.mkdir()
                for asset,i in zip(assets[start:start+lim],items):
                    name=f"{asset['offset']:08x}.{asset['type']}";(out/name).write_bytes(asset["data"]);i["file"]=name
                (out/"assets.json").write_text(json.dumps(items,indent=2),encoding="utf8");out.rename(d)
        return dict(sourceSha256=pin,items=items,scan=counts,nextOffset=start+lim if len(assets)>start+lim else None)
    kind=a["kind"];term=a.get("term")
    if kind=="text" and (not isinstance(term,str) or not term):raise ValueError("需给定精确文字")
    hits=locate(body,kind,term)
    def token(i,h):return dict(count=len(hits),index=i,recordSha256=native.digest(json.dumps(h,sort_keys=True,separators=(",",":")).encode()))
    if mode=="inspect":
        return dict(sourceSha256=pin,total=len(hits),items=[dict(record=h,guard=token(i,h)) for i,h in enumerate(hits[start:start+lim],start)],nextOffset=start+lim if start+lim<len(hits) else None)
    if mode!="patch" or not {"expected_sha256","guard","dest","value"}<=set(a):raise ValueError("patch 需要精确源指纹、inspect 返回的 guard、value 和新目录")
    g=a["guard"];i=g["index"]
    if type(i)!=int or not 0<=i<len(hits) or token(i,hits[i])!=g:raise ValueError("候选数量、序号或属性指纹不同")
    h=hits[i];v=a["value"];b=bytearray(body)
    if kind=="palette":
        if not h["recognized"] or type(v)!=int or not 0<=v<12:raise ValueError("不支持的调色板记录或颜色")
        b[h["palette_column_offset"]]=v%6;b[h["palette_row_offset"]]=v//6
    elif kind=="text":
        if not h["recognized"]:raise ValueError("拒绝修改未识别文字记录")
        engine.keys(v,(),("rect","alignment","fontSize"))
        if not v:raise ValueError("缺少要调整的参数")
        off=h["field_offsets"]
        if "rect" in v:
            r=v["rect"]
            if not isinstance(r,list) or len(r)!=4 or any(type(n)!=int for n in r) or not (0<=r[0]<r[2]<=32768 and 0<=r[1]<r[3]<=32768):raise ValueError("无效矩形")
            struct.pack_into("<4i",b,off["rectangle"],*r);struct.pack_into("<2i",b,off["duplicate_left"],*r[:2])
        if "alignment" in v:b[off["alignment"]]={"left":0,"center":1,"right":2}[v["alignment"]]
        if "fontSize" in v:
            if type(v["fontSize"])!=int or not 1<=v["fontSize"]<=255:raise ValueError("字号无效")
            b[off["font_size"]]=v["fontSize"]
    else:
        if not h["recognized"] or type(v)!=int or not 1<=v<=1999:raise ValueError("未识别的跳页记录或无效目标窗口")
        struct.pack_into("<H",b,h["target_field_offset"],v)
    if b==body:raise ValueError("没有实际变更")
    new=locate(b,kind,term)
    if len(new)!=len(hits):raise ValueError("变更后结构不匹配")
    actual=new[i]
    if kind=="palette" and (not actual["recognized"] or actual["palette_index"]!=v):raise ValueError("颜色回读失败")
    if kind=="navigation" and (not actual["recognized"] or actual["target_window_id"]!=v):raise ValueError("目标页回读失败")
    if kind=="text" and (not actual["recognized"] or any((expected!=obtained) for expected,obtained in (
            (v.get("alignment",actual["alignment_name"]),actual["alignment_name"]),(v.get("fontSize",actual["font_size"]),actual["font_size"]),
            (v.get("rect",[actual[k] for k in ("left","top","right","bottom")]),[actual[k] for k in ("left","top","right","bottom")])))):raise ValueError("文字属性回读失败")
    dest=Path(a["dest"]).resolve()
    if dest.exists():raise ValueError("输出须是新目录")
    dest.parent.mkdir(parents=True,exist_ok=True);updated=native.encode(head,bytes(b))
    idx=Path(a.get("index") or p.with_name("layout-index.json"));manifest=None
    if "index" in a or idx.exists():
        view,spans,_,manifest=source_view.records(p,idx)
        if kind=="navigation" and v not in {pg["id"] for pg in view["pages"]}:raise ValueError("目标不是本工程受管窗口")
        for (win,key),(at,n) in spans.items():
            orig=body[at:at+n];rec=bytes(b[at:at+n])
            if orig==rec:continue
            ent=manifest["pages"][win][key];box=source_view.control(rec)["rect"];marker=native.P(*box)
            ent.update(sha=native.digest(rec),rect=box,start=rec[:8].hex(),rectOffset=rec.find(marker) if rec.count(marker)==1 else -1)
        manifest["sourceSha256"]=native.digest(updated)
    with TemporaryDirectory(dir=dest.parent) as td:
        out=Path(td)/"result";out.mkdir();(out/"Demo.cmtp").write_bytes(updated)
        if manifest:
            (out/"layout-index.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf8");source_view.inspect(out/"Demo.cmtp")
        result=dict(sourceSha256=pin,resultSha256=native.digest(updated),before=h,after=actual,compiled=False)
        (out/"change.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8");out.rename(dest)
    return dict(result,project=str(dest/"Demo.cmtp"))
