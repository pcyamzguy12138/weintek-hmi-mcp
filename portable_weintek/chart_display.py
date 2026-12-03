# Source: pcyamzguy12138/weintek-hmi-mcp
"""Native single-channel rolling trend; standalone factory-authored chart with one CTrendLimit."""
import math
import struct

if __package__:from . import native,local_controls
else:import native,local_controls

PIN="e4aefcff0df060d4e769f18698c35cbbf56741f7c6954c4d42597513ab0a977e"


def plan(row,configs,y):
    if set(row)-{"趋势图","纵轴"}:raise ValueError("趋势图支持采样组名和可选的纵轴上下限")
    cfg=next((x for x in configs if x["name"]==row["趋势图"]),None)
    if not cfg:raise ValueError("趋势图未找到采样组："+str(row["趋势图"]))
    scale=row.get("纵轴",[0,250])
    if (not isinstance(scale,list) or len(scale)!=2 or any(type(n) not in (float,int) or not 0<=n<=65535 for n in scale)
            or not scale[0]<scale[1]):raise ValueError("纵轴须在 UINT16 范围内且递增")
    return dict(kind="趋势图",trendName=cfg["name"],sampleIndex=cfg["index"]-1,scale=scale,text="",rect=[90,y,1810,y+355])


def control(spec,ident):
    buf=local_controls.read("trend")
    if (native.digest(buf)!=PIN or buf.count(b"CTrendLimit")!=1 or
            struct.unpack_from("<4i",buf,2622)!=(435,330,734,529)):raise ValueError("趋势控件原型不同")
    left,top,right,bottom=spec["rect"]
    e=[(2542,2543,bytes([spec["sampleIndex"]])),(321,337,struct.pack("<2d",*spec["scale"])),
       (2592,2596,native.P(ident)),(2622,2638,native.P(*spec["rect"])),(3,17,native.string(spec["trendName"]))]
    fs=native.fields(buf)
    for a,z,s in fs:
        if 2685<=a<4570 and s=="仿宋":
            x,y=struct.unpack_from("<2i",buf,z+1)
            e.append((z+1,z+9,native.P(left+round((x-435)*(right-left)/299),top+round((y-330)*(bottom-top)/199))))
    return native.splice(buf,e)


def verify(record,spec):
    name=native.fields(record)[0];delta=name[1]-17
    if (record[:3]!=bytes.fromhex("018029") or name[2]!=spec["trendName"] or
            record[2542+delta]!=spec["sampleIndex"] or list(struct.unpack_from("<4i",record,2622+delta))!=spec["rect"] or
            list(struct.unpack_from("<2d",record,321+delta))!=spec["scale"] or record.count(b"CTrendLimit")!=1):
        raise ValueError("原生趋势的采样组、绘图区或量程不同")
