# Source: pcyamzguy12138/weintek-hmi-mcp
"""Static native drawings on the fingerprinted 1920x1080 clean-lab template."""
import re
import struct
if __package__:from . import native as n
else:import native as n

KINDS=("直线","矩形")
DONORS={"直线":(3320410,"08cb193f55484008f78ba76dde7ff78e3de368a30e19ea63e3d9614763137b74"),
        "矩形":(3321259,"189fc110ece63ade2e3c0da08f053683645f5fed4aa305a39df55feae48fadf1")}


def color(s):
    if not isinstance(s,str) or not re.fullmatch(r"#[a-fA-F0-9]{6}",s):raise ValueError("图元颜色须为 #RRGGBB")
    return s.lower()


def pair(row,key):
    v=row.get(key)
    if not isinstance(v,list) or len(v)!=2 or not all(type(i)==int for i in v):raise ValueError("图元需要一对整数："+key)
    return v


def plan(page,profile,keys):
    rows=page.get("图元",[])
    if not isinstance(rows,list) or len(rows)>64 or rows and profile["id"]!="clean-lab":
        raise ValueError("每页最多 64 个静态图元，当前需要 clean-lab")
    out=[];occupied=set(keys)
    for row in rows:
        if not isinstance(row,dict):raise ValueError("图元必须为对象")
        kind=row.get("类型");name=row.get("名称");width=row.get("线宽",1)
        if (kind not in KINDS or not isinstance(name,str) or not name.strip() or not name.isprintable() or len(name)>64
            or name in occupied or type(width)!=int or not 0<=width<=8):
            raise ValueError("图元类型、名称、线宽无效，或与页内对象重名")
        occupied.add(name);base={"类型","名称","线宽","线色"}
        if kind=="直线":
            if row.keys()-base-{"起点","终点"} or not width:raise ValueError("直线需要实际线宽，不支持填充")
            (x,y),(u,v)=pair(row,"起点"),pair(row,"终点")
            if (x,y)==(u,v):raise ValueError("线段两端不能相同")
            rect=[min(x,u),min(y,v),max(x,u)+1,max(y,v)+1];up=(x-u)*(y-v)<0;fill=None
        else:
            if row.keys()-base-{"位置","尺寸","填充"}:raise ValueError("矩形字段无效")
            x,y=pair(row,"位置");w,h=pair(row,"尺寸");rect=[x,y,x+w,y+h];up=False
            fill=color(row["填充"]) if row.get("填充") is not None else None
            if (not fill and not width) or (not width and "线色" in row):raise ValueError("无边框矩形需要填充，不指定线色")
        l,t,r,b=rect;w,h=profile["canvas"]
        if not (0<=l<r<=w and 0<=t<b<=h):raise ValueError("图元越过画布："+name)
        out.append(dict(key=name,kind=kind,rect=rect,text="",layer="background",
                        drawing=dict(stroke=color(row.get("线色","#000000")) if width else None,width=width,fill=fill,up=up)))
    return out


def render(body,spec,ident):
    at,pin=DONORS[spec["kind"]];r=bytearray(body[at:at+192])
    if n.digest(r)!=pin:raise ValueError("原厂图元指纹不同")
    return write(r,spec,ident)


def write(r,spec,ident):
    r=bytearray(r)
    l,t,x,y=spec["rect"];d=spec["drawing"]
    r[3:7]=n.P(ident);r[33:49]=n.P(l,t,x-1,y-1);r[49]=int(d["fill"] is not None)
    for k,c in ((50,d["fill"]),(54,d["stroke"])):
        r[k:k+4]=bytes.fromhex((c or "#000000")[1:])+b"\0"
    r[93:96]=bytes([d["width"],0,3 if d["up"] else 0]);r[115:123]=n.P(l,t)
    return bytes(r)


def edited_spec(before,new,style,canvas):
    if not isinstance(style,dict) or style.keys()-{"线宽","线色","填充"}:raise ValueError("图元样式仅支持线宽、线色、填充")
    l,t,r,b=new;d=before["drawing"];row=dict(类型=before["kind"],名称="shape",线宽=d["width"])
    if d["stroke"]:row["线色"]=d["stroke"]
    if before["kind"]=="矩形":
        row.update(位置=[l,t],尺寸=[r-l,b-t])
        if d["fill"]:row["填充"]=d["fill"]
    else:row.update(起点=[l,b-1 if d["up"] else t],终点=[r-1,t if d["up"] else b-1])
    row.update(style)
    if row["线宽"]==0 and "线色" not in style:row.pop("线色",None)
    obj,=plan({"图元":[row]},{"id":"clean-lab","canvas":canvas},[])
    return obj


def edit(record,before,new,style,canvas):
    obj=edited_spec(before,new,style,canvas)
    result=write(record,obj,struct.unpack_from("<I",record,3)[0])
    if any(read(result)[k]!=obj[k] for k in ("kind","rect","drawing")):raise ValueError("图元局改读回不符")
    return result


def read(r):
    if len(r)!=192 or r[:2]!=b"\x11\x80" or r[2] not in (2,4) or r[49] not in (0,1) or r[95] not in (0,3):
        raise ValueError("不是已登记的静态图元")
    l,t,x,y=struct.unpack_from("<4i",r,33);width=r[93]
    return dict(kind="直线" if r[2]==2 else "矩形",rect=[l,t,x+1,y+1],layer="background",
                drawing=dict(stroke="#"+r[54:57].hex() if width else None,width=width,fill="#"+r[50:53].hex() if r[49] else None,up=bool(r[95])))
