# Source: pcyamzguy12138/weintek-hmi-mcp
"""Append native aliases for Local HMI and declared standard Modbus TCP devices."""
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

if __package__:
    from . import data_ops, native
else:
    import data_ops, native


def plan(rows,net=None,points=None):
    if not isinstance(rows,list) or len(rows)>256:
        raise ValueError("地址标签须为至多 256 条的数组")
    names=set();out=[]
    for r in rows:
        if not isinstance(r,dict):raise ValueError("地址标签需要对象")
        if "点位" in r:
            if not {"名称","点位"}<=set(r)<={"名称","点位","说明"} or not isinstance(r["点位"],str) or r["点位"] not in (points or {}):
                raise ValueError("标签须引用本需求中已声明的点位，不可混填地址")
            b=points[r["点位"]];device,area,address=b["device"],b["area"],b["address"]
            if b.get("dataType")=="STRING":raise ValueError("字符块标签尚未适配；字符控件直接引用 STRING 点位")
        else:
            if not {"名称","区域","地址"}<=set(r)<={"名称","设备","区域","地址","说明"}:
                raise ValueError("地址标签须填写名称及点位，或名称、区域、地址；设备和说明可选")
            device,area,address=r.get("设备","Local HMI"),r["区域"],r["地址"]
        name,desc=r["名称"],r.get("说明","")
        if (not isinstance(name,str) or not name or not name.isprintable() or name!=name.strip() or
            len(name.encode("utf-16-le"))>80 or name.casefold() in names or not isinstance(desc,str) or
            (desc and not desc.isprintable()) or len(desc.encode("utf-16-le"))>200):
            raise ValueError("标签名称重复、含控制字符或长度超限")
        if device=="Local HMI":
            if area not in ("LB","LW") or type(address) is not int or not 0<=address<=7999:
                raise ValueError("本机标签只支持 LB/LW 0..7999")
            code={"LB":"0000","LW":"0108"}[area];mode=1
        else:
            if not isinstance(device,str) or (net or {}).get(device,{}).get("driver")!=58:
                raise ValueError("外部标签须引用本工程已声明的标准 MODBUS TCP/IP 设备")
            if not isinstance(area,str) or area not in data_ops.MODBUS_TAG_TYPES or type(address) is not int or not 1<=address<=65535:
                raise ValueError("外部标签须为 0x/1x/3x/4x 一基地址 1..65535")
            code=data_ops.MODBUS_TAG_TYPES[area];mode=0
        out.append(dict(name=name,device=device,area=area,address=str(address),description=desc,rawType=code,rawMode=mode))
        names.add(name.casefold())
    return out


def semantic(rows):
    return [{k:v for k,v in r.items() if k!="offset"} for r in rows]


def edits(data,rows,preceding):
    table=data_ops.tag_table(data);old=table["rows"];start,end=table["tableOffset"],table["tableEnd"]
    if (len(old)!=28 or (start,end)!=(4117531,4120839) or data[end:end+6]!=bytes(6)
            or data[old[-1]["offset"]-4:old[-1]["offset"]]!=bytes.fromhex("a5840000")):
        raise ValueError("Unsupported factory tag table boundary/class reference")
    if {r["name"].casefold() for r in old}&{r["name"].casefold() for r in rows}:
        raise ValueError("标签名称与底板已有名称重复")
    ref=0x84a5+preceding
    if not 0x8000<=ref<0xfffe:raise ValueError("Tag class index exceeds short reference range")
    records=b"".join(struct.pack("<HH",ref,0)+native.string(r["name"])+native.string(r["device"])+
        bytes.fromhex(r["rawType"])+native.string(r["address"])+native.string(r["description"])+
        bytes([r["rawMode"]])+bytes(4) for r in rows)
    return [(start,start+2,struct.pack("<H",len(old)+len(rows))),(end,end,records)]


def append(args):
    if __package__:from . import engine
    else:import engine
    engine.keys(args,("project","request_path","expected_sha256","tags","dest"),("template_path",))
    incoming=args["tags"]
    if not isinstance(incoming,list) or not incoming:raise ValueError("请指定至少一个新标签")
    project=Path(args["project"]).resolve(strict=True);original=project.read_bytes()
    if native.digest(original)!=args["expected_sha256"]:raise ValueError("源 CMTP 指纹不同")
    q=engine.load(args["request_path"]);p=engine.profiles()[q["母版"]]
    model,net,tables,ops=engine.plan(q,p,origins=True);base=engine.find_factory(p,args.get("template_path"))
    if engine.rebuild_digest(q,p,model,tables,net,ops,base)!=native.digest(original):
        raise ValueError("需求无法逐字节重建该工程；拒绝丢失工程中的其他编辑")
    dest=Path(args["dest"]).resolve()
    if dest.exists() or dest.is_relative_to(base.parent):raise ValueError("需要底板目录以外的新输出目录")
    q["地址标签"]=[*q.get("地址标签",[]),*incoming]
    wanted=engine.plan(q,p)[3].tags[-len(incoming):]
    before=semantic(data_ops.tags(project)["rows"]);dest.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        candidate=Path(tmp)/"project"
        engine.build(dict(request=q,dest=candidate,template_path=base))
        actual=data_ops.tags(candidate/"Demo.cmtp")
        if semantic(actual["rows"])!=before+wanted or project.read_bytes()!=original:
            raise ValueError("新增后的原生标签与预期不符或源工程已变化")
        (candidate/"需求.json").write_text(json.dumps(q,ensure_ascii=False,indent=2),"utf8")
        candidate.rename(dest)
    return dict(project=str(dest/"Demo.cmtp"),requestPath=str(dest/"需求.json"),sourceSha256=actual["sourceSha256"],
                beforeCount=len(before),afterCount=len(actual["rows"]),appended=wanted,writtenToCMTP=True,
                originalUnchanged=True,deviceActions=False)
