# Source: pcyamzguy12138/weintek-hmi-mcp
"""Make an exact-source compound edit to managed records and named macro CStrings."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
if __package__:from . import edits,engine,native,project_ops,source_view
else:import edits,engine,native,project_ops,source_view

def run(a):
    engine.keys(a,("project","expected_sha256","operations"),("index","dest"))
    src=Path(a["project"]).resolve(strict=True);idx=Path(a.get("index") or src.with_name("layout-index.json"))
    v=source_view.inspect(src,idx);pin=v["sourceSha256"]
    if pin!=a["expected_sha256"]:raise ValueError("原工程已变化")
    ops=a["operations"]
    if not isinstance(ops,list) or not 1<=len(ops)<=128:raise ValueError("需 1~128 项事务")
    controls=[];macros={};catalog={m["name"]:m for m in v["macros"]}
    for op in ops:
        typ=op.get("op")
        if typ=="control":
            engine.keys(op,("op","change"),("record_sha256",))
            c=op["change"];obj=next((o for p in v["pages"] if p["title"]==c["window"] for o in p["objects"] if o["key"]==c["control"]),None)
            if not obj or op.get("record_sha256",obj["recordSha256"])!=obj["recordSha256"]:raise ValueError("源对象不匹配")
            controls.append(c)
        elif typ=="texts":
            engine.keys(op,("op","before","after","count"),("window",))
            hit=[(p,o) for p in v["pages"] if p["title"]==op.get("window",p["title"]) for o in p["objects"] if o.get("text")==op["before"] and o["kind"]=="文本"]
            if type(op["count"])!=int or not hit or len(hit)!=op["count"]:raise ValueError("实际静态文字命中数与变更单不符")
            controls.extend(dict(window=p["title"],control=o["key"],text=op["after"]) for p,o in hit)
        elif typ=="macro":
            engine.keys(op,("op","name","before","after","count","body_sha256"))
            m=catalog.get(op["name"])
            if not m or m["name"] in macros or native.digest(m["body"].encode())!=op["body_sha256"]:raise ValueError("宏不存在、重复提交或正文指纹不同")
            old=op["before"];new=op["after"];n=op["count"]
            if not isinstance(old,str) or not old or not isinstance(new,str) or old==new or type(n)!=int or n<1 or m["body"].count(old)!=n:raise ValueError("宏子串的旧值或命中数不符")
            body=m["body"].replace(old,new)
            lines=body.strip().splitlines()
            if not 2<=len(lines)<=2000 or lines[0].strip()!="macro_command main()" or lines[-1].strip()!="end macro_command" or "\0" in body or len(body.encode("utf-16le"))>120000:raise ValueError("不接受损坏入口或过长的宏正文")
            macros[m["name"]]=body
        else:raise ValueError("op: control/texts/macro")
    out=Path(a["dest"]).resolve() if "dest" in a else None
    if out:
        if out.exists():raise ValueError("事务必须发布到新副本")
        out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent if out else None) as tmp:
        d=Path(tmp)/"final";d.mkdir();work=src;ix=idx
        if controls:
            working=Path(tmp)/"controls";edits.modify(dict(project=src,index=idx,expected_sha256=pin,changes=controls,dest=working))
            work=working/"Demo.cmtp";ix=working/"layout-index.json"
        raw=work.read_bytes();header,payload=native.decode(raw);spans={};source_view.macros(payload,spans=spans)
        raw=native.encode(header,native.splice(payload,[(*spans[name],native.string(body)) for name,body in macros.items()]))
        index=engine.load(ix);index["sourceSha256"]=native.digest(raw)
        (d/"Demo.cmtp").write_bytes(raw);(d/"layout-index.json").write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding="utf8")
        end=source_view.inspect(d/"Demo.cmtp");delta=project_ops.compare(dict(before=src,before_index=idx,after=d/"Demo.cmtp",limit=1000))
        expected={("宏",k) for k in macros}|{("控件",c["window"],c["control"]) for c in controls}
        if {tuple(r["identity"]) for r in delta["items"]}!=expected or any(m["body"]!=macros.get(m["name"],catalog[m["name"]]["body"]) for m in end["macros"]):raise ValueError("事务回读发现超出范围的改动")
        receipt=dict(sourceSha256=pin,resultSha256=index["sourceSha256"],delta=delta,compiled=False,deviceActions=False,plannedOnly=out is None)
        if out:
            (d/"transaction.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8");d.rename(out)
            receipt["project"]=str(out/"Demo.cmtp")
    return receipt
