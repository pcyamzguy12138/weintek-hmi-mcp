# Source: pcyamzguy12138/weintek-hmi-mcp
"""Move an identified generated record without reserializing neighbouring objects."""
import hashlib
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

if __package__:
    from . import native,layout,provenance
else:
    import native,layout,provenance


def digest(b):return hashlib.sha256(b).hexdigest()


def index(blob,proof,canvas):
    header,_=native.decode(blob)
    pages={}
    for page,records,_ in proof:
        entries={}
        for obj,rec in zip(page["objects"],records,strict=True):
            rect=obj["rect"];marker=native.P(*rect)
            # Store offsets only for a rect that appears exactly once in this native record.
            at=rec.find(marker) if rec.count(marker)==1 else -1
            entries[obj["key"]]=dict(rect=rect,kind=obj["kind"],type=rec[2],length=len(rec),
                start=rec[:8].hex(),sha=digest(rec),rectOffset=at)
            if "origin" in obj:entries[obj["key"]]["origin"]=obj["origin"]
        pages[page["title"]]=entries
    names={p["title"]:p["nativeTitle"] for p,_,_ in proof if "nativeTitle" in p}
    return provenance.marked(dict(schema="weintek-generated-layout/1",sourceSha256=digest(blob),header=header.hex(),canvas=canvas,pages=pages,**({'nativeTitles':names} if names else {})))


def move(args):
    if set(args)!={"project","index","window","control","rect","dest"}:raise ValueError("需提供工程、布局索引、窗口、控件名、矩形与新目录")
    src=Path(args["project"]).resolve(strict=True);idx=json.loads(Path(args["index"]).read_text("utf-8-sig"))
    old=src.read_bytes();header,data=native.decode(old);win=args["window"];name=args["control"];rect=args["rect"]
    if idx.get("schema")!="weintek-generated-layout/1" or idx["header"]!=header.hex():
        raise ValueError("版本或布局索引不匹配")
    if win not in idx["pages"] or name not in idx["pages"][win]:raise ValueError("未知窗口或语义控件")
    ent=idx["pages"][win][name];before=ent["rect"];w,h=idx["canvas"]
    if (not isinstance(rect,list) or len(rect)!=4 or any(type(v)!=int for v in rect)
            or not (0<=rect[0]<rect[2]<=w and 0<=rect[1]<rect[3]<=h)):
        raise ValueError("目标矩形超出画布")
    for k,o in idx["pages"][win].items():
        if ent["kind"] in ("直线","矩形") or o["kind"] in ("直线","矩形"):continue
        a,b,c,d=o["rect"]
        if k!=name and max(a,rect[0])<min(c,rect[2]) and max(b,rect[1])<min(d,rect[3]):
            raise ValueError("目标矩形与登记控件重叠："+k)
    def pagepos(title):
        sig=native.string(idx.get("nativeTitles",{}).get(title,title))+native.P(w,h)
        if data.count(sig)!=1:raise ValueError("窗口名称或尺寸已变化，请重新生成索引："+title)
        return data.index(sig)
    start=pagepos(win)
    ends=[pagepos(k) for k in idx["pages"] if k!=win]
    end=min((v for v in ends if v>start),default=len(data))
    prefix=bytes.fromhex(ent["start"]);pos=start;matches=[]
    while (pos:=data.find(prefix,pos,end))>=0:
        if digest(data[pos:pos+ent["length"]])==ent["sha"]:matches.append(pos)
        pos+=len(prefix)
    if len(matches)!=1:raise ValueError("该控件已被外部修改或无法唯一识别，未写入工程")
    pos=matches[0];n=ent["length"];part=data[pos:pos+n];off=ent["rectOffset"];ff=layout.font_indices(part[2])
    if off<0 or part[off:off+16]!=native.P(*before) or not ff:raise ValueError("该控件没有受支持的局部移动格式")
    edits=[(off,off+16,native.P(*rect))]
    fields=native.fields(part)
    for i in ff:
        at=fields[i][1]+1;x,y=struct.unpack_from("<2i",part,at)
        edits.append((at,at+8,native.P(x+rect[0]-before[0],y+rect[1]-before[1])))
    updated=native.splice(part,edits)
    body=data[:pos]+updated+data[pos+n:];blob=native.encode(header,body)
    if native.decode(blob)[1]!=body:raise ValueError("局部修改回读失败")
    dest=Path(args["dest"]).resolve()
    if dest.exists():raise ValueError("输出目录已存在")
    dest.parent.mkdir(parents=True,exist_ok=True)
    receipt=dict(project=str(dest/"Demo.cmtp"),window=win,control=name,before=before,after=rect,
        sourceSha256=digest(old),resultSha256=digest(blob),onlyTargetChanged=True,deviceActions=False)
    idx["sourceSha256"]=receipt["resultSha256"];ent.update(rect=rect,sha=digest(updated))
    with TemporaryDirectory(dir=dest.parent) as temp:
        t=Path(temp)/"out";t.mkdir();(t/"Demo.cmtp").write_bytes(blob)
        receipt["changeSet"]=str(dest/"change-set.json")
        cs=dict(schema="weintek-control-changes/1",sourceSha256=receipt["sourceSha256"],resultSha256=receipt["resultSha256"],
                items=[dict(window=win,control=name,rect=rect)])
        for k,doc in (("layout-index.json",idx),("change.json",receipt),("change-set.json",cs)):
            (t/k).write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf8")
        t.rename(dest)
    return receipt
