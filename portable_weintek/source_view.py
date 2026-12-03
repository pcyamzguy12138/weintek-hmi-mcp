# Source: pcyamzguy12138/weintek-hmi-mcp
"""Decode the managed windows and tables of a public factory-built source project."""
from ipaddress import IPv4Address
from pathlib import Path
import struct

if __package__:
    from . import native,engine,layout,typed_controls as typed,macro_native,alarm_native,modbus,trends
else:
    import native,engine,layout,typed_controls as typed,macro_native,alarm_native,modbus,trends


def unpack(b,p,f):
    return struct.unpack_from("<"+f,b,p)


def bounded(n,lo,hi,label):
    if not lo<=n<=hi:raise ValueError("超出已支持的范围："+label)
    return n


def devices(b):
    marker=native.string("Local HMI")+struct.pack("<H",255)
    p=modbus.unique(b,marker);count=bounded(unpack(b,p-2,"H")[0],1,9,"devices")
    p+=len(marker)-2+192
    rows=[]
    for i in range(1,count):
        name,p=alarm_native._string(b,p);r=b[p:p+186];p+=186
        driver=unpack(r,0,"H")[0]
        if driver!=58:raise ValueError("未登记的外部驱动")
        rows.append(dict(slot=i,name=name,driver=driver,station=unpack(r,4,"I")[0],port=unpack(r,29,"H")[0],
                         ip=str(IPv4Address(bytes(r[k] for k in modbus.IP_BYTES)))))
    if not b.startswith(b"\0"+native.string("(UTC+08:00)"),p):raise ValueError("设备表边界不符")
    return rows


def recipes(b):
    tag=b"\xff\xff\x01\x00\x13\x00CEBRecipeContainerS";p=modbus.unique(b,tag)+len(tag)
    version,n=unpack(b,p,"HI");p+=6
    if version!=1:raise ValueError("未知配方容器")
    def ascii_str():
        nonlocal p
        length=unpack(b,p,"H")[0];p+=2
        v=b[p:p+length].decode("ascii");p+=length
        return v
    rows=[]
    for ti in range(bounded(n,0,8,"recipe tables")):
        a,c,slots,idx=unpack(b,p,"4H");p+=8
        if (a,c,idx)!=(0,1,ti+1):raise ValueError("配方表标记不符")
        bounded(slots,1,100,"recipe slots")
        name=ascii_str();cols=unpack(b,p,"I")[0];p+=4;defs=[];values=[{} for _ in range(slots)]
        for ci in range(bounded(cols,5,36,"recipe columns")):
            a,c,fid,code,size=unpack(b,p,"HHHBH");p+=9
            if (a,c,code,size)!=(0,1,6,2):raise ValueError("未知配方字段")
            field=ascii_str();p+=3;count=unpack(b,p,"I")[0];p+=4
            if count!=slots:raise ValueError("配方记录数不符")
            if ci<4 and field!=("Selection","Count","Command","Result")[ci]:raise ValueError("系统配方字段不符")
            if ci>=4:defs.append(field)
            for row in values:
                val=int(ascii_str())
                if ci>=4:row[field]=bounded(val,0,65535,"recipe value")
        rows.append(dict(name=name,fields=defs,records=values))
    return rows


def macros(b,*,spans=None):
    tag=macro_native.MACRO_TAG
    if tag not in b:return []
    p=modbus.unique(b,tag);n=bounded(unpack(b,p-2,"H")[0],1,512,"macros");out=[]
    for i in range(n):
        p+=len(tag) if not i else 2
        if unpack(b,p,"IHI")!=(0,i,1):raise ValueError("未知宏表结构")
        name,p=alarm_native._string(b,p+10);start=p;body,p=alarm_native._string(b,p)
        if spans is not None:spans[name]=(start,p)
        out.append(dict(id=i,name=name,body=body))
    return out


def sampling(b):
    if trends.DATA not in b:return []
    p=modbus.unique(b,trends.DATA);n=bounded(unpack(b,p-2,"H")[0],1,8,"sampling");rows=[];pts={}
    for i in range(n):
        fields=[]
        for _ in range(14):
            at=b.find(native.MARK,p,p+512)
            if at<0:raise ValueError("采样字段边界不符")
            v,p=alarm_native._string(b,at);fields.append((v,p))
        name,device,address,area,channel=[fields[j][0] for j in (0,1,4,9,13)]
        period=unpack(b,fields[7][1]+16,"I")[0];p+=3
        pts[channel]=dict(device=device,area=area,address=int(address),dataType="UINT16")
        rows.append({"名称":name,"点位":channel,"周期秒":period/1000,"保存天数":0})
    return trends.verify(b,trends.plan(rows,pts))


def control(r):
    if r[:2]==b"\x11\x80":
        if __package__:from . import drawing
        else:import drawing
        return drawing.read(r)
    f=native.fields(r);typ=r[2]
    if typ in (31,32):
        if __package__:from . import text_native
        else:import text_native
        return text_native.read(r)
    if typ==24:
        if __package__:from . import word_lamp_native
        else:import word_lamp_native
        return word_lamp_native.read(r)
    if typ==41:
        delta=f[0][1]-17
        return dict(kind="趋势图",rect=list(unpack(r,2622+delta,"4i")),sampleIndex=r[2542+delta],
                    trendName=f[0][2],scale=list(unpack(r,321+delta,"2d")))
    if typ==50:return dict(kind="事件列表",rect=list(unpack(r,740,"4i")),device=f[2][2],acknowledgeAddress=f[4][2])
    kind={21:"文本",23:"指示灯",25:"位按钮",27:"位按钮",29:"数值输入",30:"数显",33:"功能键"}.get(typ)
    if not kind:raise ValueError("不支持该原生对象")
    caption=13 if typ==23 else 23 if typ in (29,30) else 12
    off=f[caption][0];v=dict(kind=kind,rect=list(unpack(r,off-63,"4i")),text=f[caption][2],fonts=[])
    for i in layout.font_indices(typ):
        z=f[i][1];v["fonts"].append(dict(family=f[i][2],size=r[z],position=list(unpack(r,z+1,"2i")),color="#"+r[z+9:z+12].hex()))
    if typ==33:
        a=f[11][1]
        if r[a]==7:v.update(kind="执行宏",macroId=macro_native.read_button(r))
        elif r[a]==0:v.update(kind="换页",target=unpack(r,a+2,"H")[0])
        else:raise ValueError("未知功能键动作")
    elif typ!=21:
        device=f[2][2];areas=({0:"LB",8:"LW"} if device=="Local HMI" else {v:k for k,v in modbus.AREAS.items()})
        v.update(device=device,area=areas[r[f[4][0]-3]],address=int(f[4][2]),writable=typ in (25,27,29))
        if typ in (25,27):
            action=unpack(r,f[6][1]+14,"H")[0];v.update(kind={n:k for k,n in typed.BIT_ACTIONS.items()}[action],dataType="BOOL")
            if device=="Local HMI" and v["kind"]=="切换":
                if __package__:from . import bit_conditions
                else:import bit_conditions
                gate=bit_conditions.read(r)
                if gate:v["condition"]=gate
            if f[1][2]!=device or f[5][2]!=f[4][2] or r[f[4][0]-3]!=r[f[4][0]-2]:raise ValueError("位键读写绑定不一致")
            if typ==27 and (v["area"]!=("LB" if device=="Local HMI" else "0x") or len(f)!=16 or
                    r[f[12][0]-94]!=27 or r[f[11][1]:f[11][1]+6]!=bytes.fromhex("02 00 00 00 00 00")):
                raise ValueError("未登记的状态反馈切换原型")
        elif typ==23:v["dataType"]="BOOL"
        else:
            a=f[11][1];code,digits,dp=unpack(r,a,"HBB")
            v.update(dataType={vals[0]:k for k,vals in typed.TYPES.items()}[code&255],digits=digits,decimals=dp)
            if typ==30:v["numericFormatMode"]=r[f[24][1]+13]
            if typ==29:v["limits"]=list(unpack(r,a+4,"2d"))
            if code&256:v["engineering"]=list(unpack(r,a+20,"2d"))
    return v


def records(project,index=None):
    path=Path(project).resolve(strict=True)
    idx=engine.load(index or path.with_name("layout-index.json"))
    raw=path.read_bytes();head,b=native.decode(raw)
    if idx.get("schema")!="weintek-generated-layout/1" or idx.get("sourceSha256")!=native.digest(raw) or idx["header"]!=head.hex():
        raise ValueError("需要与本 CMTP 对应的公开构建索引；不将旧索引套到另存工程")
    canvas=idx["canvas"];prof=next((p for p in engine.profiles().values() if p["canvas"]==canvas),None)
    if not prof:raise ValueError("未登记的底板分辨率")
    fmt=prof["native"];pages=[];spans={}
    if not 1<=len(idx["pages"])<=prof["maxPages"]:raise ValueError("窗口数不符")
    prev=None;art_groups=None
    for no,(title,items) in zip(native.window_ids(prof,len(idx["pages"])),idx["pages"].items(),strict=True):
        mark=native.string(idx.get("nativeTitles",{}).get(title,title));pos=modbus.unique(b,mark+native.P(*canvas))
        ext=fmt.get("extension")
        if ext and no==ext["firstId"]:prev=native.extension_flag(b,ext)
        if prev is not None and (pos!=prev+4 or b[prev:pos]!=native.P(1)):raise ValueError("窗口槽不在母版登记的位置")
        pos+=len(mark)+fmt["headBytes"]
        if unpack(b,pos,"I")[0]!=1+len(items) or not b.startswith(b"\x01\x80\x2d",pos+4):raise ValueError("窗口控件计数或描述符不符")
        pos+=4+fmt["descriptorBytes"];objs=[]
        for key,ent in items.items():
            size=bounded(ent["length"],3,20000,"object size");rec=b[pos:pos+size]
            if native.digest(rec)!=ent["sha"] or rec[2]!=ent["type"]:raise ValueError("索引与实际对象不符："+key)
            obj=control(rec)
            if obj["kind"]!=ent["kind"]:raise ValueError("对象类别与索引不符："+key)
            if rec[2] in (23,25,27) and prof["id"]=="clean-lab":
                if __package__:from . import native_art_core as art
                else:import native_art_core as art
                drawing=art.drawing(rec)
                if drawing["selector"]==0:
                    if art_groups is None:art_groups={g["guid"]:g for g in art.banks(b)["groups"]}
                    group=art_groups[drawing["group"]]
                    obj["nativeArt"]=dict(group=group["guid"],name=group["name"],stateSha256=[s["sha256"] for s in group["states"]])
            obj.update(key=key,recordSha256=ent["sha"])
            if ent.get("origin"):obj["origin"]=ent["origin"]
            spans[(title,key)]=(pos,size)
            objs.append(obj);pos+=size
        pages.append(dict(id=no,title=title,objects=objs));prev=pos
    view=dict(sourceSha256=native.digest(raw),template=prof["id"],canvas=canvas,pages=pages,devices=devices(b),
              recipes=recipes(b),macros=macros(b),alarms=alarm_native.verify(b),sampling=sampling(b),
              evidence="CMTP bytes; semantic keys and origin pointers from the matching build index",deviceActions=False)
    return view,spans,raw,idx


def inspect(project,index=None):
    try:return records(project,index)[0]
    except (IndexError,struct.error,UnicodeError,KeyError) as exc:raise ValueError("不支持或不完整的公开工程记录："+str(exc)) from exc
