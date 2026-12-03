# Source: pcyamzguy12138/weintek-hmi-mcp
"""Shared pixel geometry and semantic object identities for public templates."""
import re
import struct
import unicodedata

MODES=("列表","双列","手动操作","分区温控","参数分组","配方操作","报警总览","趋势监控")


def style(value):
    if not isinstance(value,dict) or set(value)-{"字号","文字色","字体","文字对齐","按钮底图"}:
        raise ValueError("样式支持：字号、文字色、字体、文字对齐、按钮底图")
    if "文字对齐" in value and value["文字对齐"] not in ("居中","右对齐"):raise ValueError("显式文字对齐支持居中或右对齐")
    if "按钮底图" in value and value["按钮底图"]!="无":raise ValueError("按钮底图须为无，省略时保留母版底图")
    if "字号" in value and (type(value["字号"])!=int or not 8<=value["字号"]<=48):
        raise ValueError("字号范围 8~48")
    if "文字色" in value and not re.fullmatch(r"#[0-9a-fA-F]{6}",str(value["文字色"])):
        raise ValueError("文字色须为 #RRGGBB")
    if "字体" in value and (not isinstance(value["字体"],str) or not value["字体"].isprintable() or not 1<=len(value["字体"])<=32):
        raise ValueError("无效字体")
    return value


def row_name(row):
    if "标识" in row:return row["标识"]
    if "点位" in row:return str(row["点位"])+"."+str(row.get("控件",""))
    for k in ("配方选择","配方预览","配方应用","配方回执","报警状态","趋势图","采样读数","报警确认","事件列表"):
        if k in row:return k+"."+str(row[k])+("."+str(row["字段"]) if "字段" in row else "")
    return str(row.get("文本","文字"))


def decorate(group,base):
    if not isinstance(base,str) or not base.strip() or not base.isprintable() or len(base)>90:
        raise ValueError("控件标识必须为可读文字")
    for i,obj in enumerate(group):
        if len(group)==1:key=base
        elif len(group)==2:key=base+(".标签" if i==0 else "")
        else:key=base+"."+str(obj.get("point") or obj["text"] or obj["kind"])
        obj["key"]=key


def arrange(page,objects,groups,canvas,common):
    mode=page.get("排版","列表")
    if mode not in MODES:raise ValueError("未知排版用途："+str(mode))
    # The default landscape list stays byte-compatible with existing projects.
    columns=2 if mode in ("双列","分区温控","手动操作","参数分组") and canvas[0]>=canvas[1] else 1
    for i,g in enumerate(groups):
        for obj in g:
            l,t,r,b=obj["rect"]
            if columns==2:
                dx=(i%2)*925
                shift=(i-i//2)*94
                obj["rect"]=[int(48+l*.47)+dx,t-shift,int(48+r*.47)+dx,b-shift]
    # A compact portrait canvas uses two navigation rows with full-height keys.
    for i,obj in enumerate(objects):
        if canvas!=[1920,1080]:
            w,h=canvas;l,t,r,b=obj["rect"]
            if t==947:
                col=(l-72)//296
                obj["rect"]=[34+(col%3)*343,h-250+(col//3)*101,346+(col%3)*343,h-171+(col//3)*101]
            else:obj["rect"]=[round(l*w/1920),round(t*h/1080),round(r*w/1920),round(b*h/1080)]
    overrides=page.get("控件调整",{})
    if not isinstance(overrides,dict):raise ValueError("控件调整须按控件标识填写")
    keys=set()
    for obj in objects:
        k=obj["key"]
        if k in keys:raise ValueError("页内控件标识重复，请给重复行填写不同的 标识："+k)
        keys.add(k);v=overrides.get(k,{})
        if not isinstance(v,dict) or set(v)-{"矩形","样式"}:raise ValueError("控件调整支持矩形和样式："+k)
        if "矩形" in v:obj["rect"]=v["矩形"]
        box=obj["rect"]
        if not isinstance(box,list) or len(box)!=4 or not all(type(x)==int for x in box) or not (0<=box[0]<box[2]<=canvas[0] and 0<=box[1]<box[3]<=canvas[1]):
            raise ValueError("控件矩形无效或越界："+k)
        merged={**style(common),**style(page.get("样式",{})),**style(v.get("样式",{}))}
        check_object_style(obj,merged)
        if obj["kind"] in ("事件列表","趋势图"):
            if v.get("样式"):raise ValueError("复合控件沿用厂家样式，不支持单项字体覆盖")
        elif merged:obj["style"]=merged
    if set(overrides)-keys:raise ValueError("调整引用了不存在的控件："+str(sorted(set(overrides)-keys)))
    for i,x in enumerate(objects):
        a,b,c,d=x["rect"]
        for y in objects[:i]:
            e,f,g,h=y["rect"]
            if max(a,e)<min(c,g) and max(b,f)<min(d,h):
                raise ValueError("控件重叠："+x["key"]+" / "+y["key"])


def font_indices(typ):
    return {21:(13,),33:(13,15),23:(14,16),25:(13,15),27:(13,15),29:(24,),30:(24,),31:(16,),32:(16,)}.get(typ,())


def check_object_style(obj,value):
    if value.get("文字对齐")=="右对齐" and obj["kind"]!="数显":
        raise ValueError("右对齐当前限于已标定的只读数显："+obj["key"])
    if value.get("文字对齐")=="居中" and obj["kind"] not in ("文本","执行宏","换页"):
        raise ValueError("居中锚点当前限于静态文字及功能键："+obj["key"])
    if "按钮底图" in value and obj["kind"] not in ("执行宏","换页"):
        raise ValueError("原生去底图当前限于换页键和宏功能键："+obj["key"])


def restyle(native,record,spec):
    value=spec.get("style",{})
    if not value:return record
    indices=(14,16,18) if record[2]==24 and spec.get("nativeWordLamp") else font_indices(record[2])
    if not indices:raise ValueError("该原生控件暂不支持字体覆盖："+spec["key"])
    fs=native.fields(record);edits=[]
    check_object_style(spec,value)
    if "按钮底图" in value:
        at=fs[15][1]+16
        if record[2]!=33 or record[at:at+16]!=bytes.fromhex("172705a56bfc57c6a4decff8521d0aa4"):
            raise ValueError("不是已知的原生功能键底图："+spec["key"])
        edits.append((at,at+16,bytes(16)))
    for i in indices:
        a,z,_=fs[i]
        if "字体" in value:edits.append((a,z,native.string(value["字体"])))
        if "字号" in value:edits.append((z,z+1,bytes([value["字号"]])))
        if value.get("文字对齐")=="右对齐":
            # EBPro uses a five-glyph field; its alignment byte does not move that field.
            a=fs[11][1];l,t,r,b=spec["rect"]
            if (record[2]!=30 or struct.unpack_from("<HBB",record,a)!=(6,5,0) or fs[i-1][2]!="#####" or
                    value.get("字体",fs[i][2])!="Arial" or value.get("字号",record[z])!=18):
                raise ValueError("未标定的数显格式；右对齐当前支持 Arial 18、UINT16、5 位整数的只读数显")
            x=r-10-5*13
            if x<l or b-t<24:raise ValueError("数显矩形不能容纳五位数字及右边距")
            mode=record[z+13]
            if mode not in (0,1,2):raise ValueError("未标定的原生数字格式")
            # Mode 1 pads to five digits; preserving it keeps all existing leading zeros.
            edits.append((z+1,z+5,native.P(x)))
            if mode!=1:edits.append((z+13,z+14,b"\x02"))
        elif "文字对齐" in value:
            l,t,r,b=spec["rect"];caption=fs[i-1][2]
            em=value.get("字号",record[z])*4/3
            width=em*sum(1 if unicodedata.east_asian_width(c) in ("W","F") else .5 for c in caption)
            if width>r-l or em>b-t:raise ValueError("居中文字放不进控件："+spec["key"])
            edits.append((z+1,z+9,struct.pack("<2i",l+round((r-l-width)/2),t+round((b-t-em)/2))))
        if "文字色" in value:edits.append((z+9,z+13,bytes.fromhex(value["文字色"][1:])+b"\0"))
    return native.splice(record,edits)
