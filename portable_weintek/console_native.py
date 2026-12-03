# Source: pcyamzguy12138/weintek-hmi-mcp
"""Native objects and text anchors for the 1920 x 1080 operator console."""
from pathlib import Path
import os
from functools import lru_cache
from PIL import ImageFont
if __package__:from . import drawing,layout,native as n
else:import drawing,layout,native as n

THEME={
    "device":(19,"#F1F7F6"),"sub":(12,"#B7CCCE"),"meta":(13,"#B7CCCE"),"metaValue":(18,"#EDF7F4"),
    "breadcrumb":(17,"#213A3E"),"section":(23,"#213A3E"),"row":(20,"#213A3E"),"head":(17,"#4C6466"),
    "detail":(18,"#516C6D"),"monitorLabel":(17,"#506765"),"ioGroup":(19,"#20473F"),
    "ioCol":(15,"#526A65"),"ioNote":(15,"#526A65"),"ioAddress":(17,"#375954"),"ioName":(18,"#213A3E")}

def convert(page,profile):
    backs=[];front=[]
    def shape(key,b,fill,stroke=None,w=0):
        x,y,r,z=b
        row=dict(名称=key,类型="矩形",位置=[x,y],尺寸=[r-x,z-y],线宽=w,填充=fill)
        if stroke:row["线色"]=stroke
        backs.append(row)
    def add(key,b,kind,text,size,color,alignment="left",font=None,**kw):
        family=font or ("Arial" if text.isascii() else "黑体")
        obj=dict(key=key,rect=list(b),kind=kind,text=text,style=dict(字号=size,文字色=color,字体=family),alignment=alignment,**kw)
        front.append(obj);return obj
    def text(key,b,s,pt=17,color="#213A3E",align="left"):
        return add(key,b,"文本",s,pt,color,align)
    for o in page["objects"]:
        k=o["key"];role=o["role"];b=o["rect"];x,y,r,z=b;caption=o["text"]
        if role=="shape":shape(k,b,o["fill"]);continue
        if role=="line":
            backs.append(dict(名称=k,类型="直线",起点=[x,y],终点=[r,z],线宽=o["width"],线色=o["stroke"]));continue
        if role in THEME:
            pt,c=THEME[role];text(k,b,caption,pt,c,"right" if role=="ioNote" else "left");continue
        if role=="nav":
            if o["active"]:text(k,b,caption,19,"#FFFFFF","center")
            else:
                button=add(k,b,"换页",caption,19,"#D3E5E2","center",target=o["target"])
                button["style"]["按钮底图"]="无"
            continue
        if role=="clock":
            for j,(name,addr) in enumerate(zip("时分秒",(9019,9018,9017))):
                left=x+j*52
                add(k+name,[left,y,left+38,z],"数显","",17,"#EDF7F4",point="本机时间."+name,device="Local HMI",
                    area="LW",address=addr,dataType="UINT16",span=1,displayDigits=2,clock=True)
                if j<2:text(k+"冒号"+name,[left+38,y,left+50,z],":",17,"#EDF7F4","center")
            continue
        args={key:o[key] for key in ("point","device","area","address","dataType","span","decimals","limits") if key in o}
        if role in ("read","ioValue","input"):
            size=20;align="left";unit=o.get("unit","");num=list(b)
            if role=="input":
                shape(k+".框",b,"#F7FAF9","#90AFAA",2);align="center"
            if o.get("variant")=="actual":
                size=46
                # Keep enough room for all five UINT16 digits and an independent unit.
                num[2]=x+206
                if unit:text(k+".单位",[num[2]+8,y+17,r,z+7],unit,17,"#506765")
            elif role=="ioValue" or o.get("variant")=="target":
                size=19 if role=="ioValue" else 20;align="right";num[2]=r-34 if unit else r
                if unit:text(k+".单位",[r-30,y,r,z],unit,14,"#526A65","right")
            add(k,num,o["kind"],"",size,"#184C46" if role=="input" else "#213A3E",align,**args)
            continue
        if role in ("ioBit","lamp","toggle"):
            if role=="toggle":shape(k+".框",b,"#E5F0EB","#90AFAA",2)
            states={"ioBit":("○ OFF","● ON"),"lamp":("○ 停止","● 运行"),"toggle":("命令 OFF","命令 ON")}[role]
            add(k,b,o["kind"],states[0],19,"#526765",{"ioBit":"right","lamp":"left","toggle":"center"}[role],
                font="黑体" if role!="ioBit" else "Arial",states=list(states),**args)
            continue
        raise ValueError(role)
    keys=[o["key"] for o in front];assert len(set(keys))==len(keys)
    return dict(title=page["title"],id=page["id"],objects=drawing.plan({"图元":backs},profile,keys)+front)

@lru_cache()
def typeface(family,pixels):
    if not os.environ.get("WINDIR"):raise ValueError("操作台原生文字定位需要 Windows 字体；HTML 预览不需要")
    name="simhei.ttf" if family=="黑体" else "arial.ttf"
    try:return ImageFont.truetype(str(Path(os.environ["WINDIR"])/"Fonts"/name),pixels)
    except OSError as e:raise ValueError(f"生成原生操作台需要 Windows 字体 {name}") from e

def align_record(rec,obj):
    if "drawing" in obj:return rec
    typ=rec[2];fs=n.fields(rec)
    if "states" in obj:
        rec=n.splice(rec,[(*fs[idx-1][:2],n.string(label)) for idx,label in zip(layout.font_indices(typ),obj["states"],strict=True)])
        fs=n.fields(rec)
    l,t,r,b=obj["rect"];edits=[]
    for state,idx in enumerate(layout.font_indices(typ)):
        at=fs[idx][1];pt=rec[at];px=round(pt*4/3);font=typeface(fs[idx][2],px)
        numeric=typ in (29,30);caption=fs[idx-1][2]
        width=round(font.getlength("0"*len(caption) if numeric else caption));align=obj["alignment"]
        x=l if align=="left" else r-width if align=="right" else (l+r-width)//2
        y=(t+b-px)//2
        if x<l-1 or y<t-1:raise ValueError(f"{obj['key']}：文字「{caption}」超出控件，请缩短文案或单位")
        edits.append((at+1,at+9,n.P(max(l,x),max(t,y))))
        if numeric and not obj.get("clock"):
            assert rec[at+13] in (0,1,2)
            edits.append((at+13,at+14,bytes([2 if align=="right" else 0])))
        if "states" in obj and state:
            edits.append((at+9,at+13,bytes.fromhex("14705d00")))
    return n.splice(rec,edits)
