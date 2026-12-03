# Source: pcyamzguy12138/weintek-hmi-mcp
"""Write ordinary factory-template CMTP files using a fingerprinted layout profile."""
import hashlib
import sys
import re
import struct
import uuid

from Crypto.Cipher import AES

if __package__:
    from . import modbus, typed_controls,layout as page_layout
else:
    import modbus, typed_controls,layout as page_layout

MARK = b"\xff\xfe\xff"
P = lambda *v: struct.pack("<"+"i"*len(v), *v)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def string(text):
    raw = text.encode("utf-16le")
    size = len(raw)//2
    return MARK + (bytes([size]) if size<255 else b"\xff"+struct.pack("<H",size)) + raw


def fields(record):
    pos, found = 0, []
    while (at := record.find(MARK,pos)) >= 0:
        count = record[at+3]
        start = at+4
        if count==255:
            count, = struct.unpack_from("<H",record,start)
            start += 2
        pos = start+2*count
        if pos>len(record):
            raise ValueError("原型字符串边界错误")
        found.append((at,pos,record[start:pos].decode("utf-16le")))
    return found


def splice(data, edits):
    parts, pos = [], 0
    for a,z,v in sorted(edits, key=lambda e:(e[0],e[1])):
        if not pos<=a<=z<=len(data):
            raise ValueError("布局模板包含重叠或越界的记录")
        parts.extend((data[pos:a],v))
        pos = z
    parts.append(data[pos:])
    return b"".join(parts)


def cipher():
    return AES.new(b"F9FC048E41F94047",AES.MODE_ECB)


def decode(raw):
    if raw[4:7]!=MARK:
        raise ValueError("不是模板支持的 CMTP 封装")
    at=12+2*raw[7]
    size,=struct.unpack_from("<I",raw,at)
    if len(raw)!=at+4+size or size%16:
        raise ValueError("CMTP 长度不符")
    body=cipher().decrypt(raw[at+4:])
    clean=body.rstrip(b"\0")
    if len(body)-len(clean)>15 or not clean.endswith(b"T"):
        raise ValueError("CMTP 封装校验失败")
    return raw[:at],clean[:-1]


def encode(header,body):
    plain=body+b"T"
    encrypted=cipher().encrypt(plain+bytes(-len(plain)%16))
    return header+P(len(encrypted))+encrypted


def control(source, ident, rect, text, *, address=None, target=None,device=None,area=None,limits=None,alarm=False,
            dataType="UINT16",decimals=0,kind=None,engineering=None,displayDigits=None):
    if kind in typed_controls.BIT_ACTIONS:
        source=typed_controls.bit_source(source,kind)
    typ=source[2]
    if engineering is not None and typ!=29:
        raise ValueError("工程换算当前只支持 INT16 数值输入，不支持换算数显")
    s=fields(source)
    caption=12 if typ in (21,33,25) else 13 if typ==23 else 23
    a=s[caption][0]
    changes=[(a-93,a-89,P(ident)),(a-63,a-47,P(*rect))]
    def settext(i,value):
        changes.append((*s[i][:2],string(value)))
    def font(i,pt,dx,dy):
        k=s[i][1]
        if not text.isascii():
            settext(i,"黑体")
        changes.append((k,k+13,bytes([pt])+P(rect[0]+dx,rect[1]+dy)+bytes.fromhex("17394700")))
    if typ==21:
        settext(12,text);font(13,27 if ident==0 else 20,4,3)
    elif typ==33:
        k=s[11][1]
        changes.append((k,k+4,struct.pack("<BBH",0,source[k+1],target)))
        settext(12,text);settext(14,text)
        font(13,18,10,7);font(15,18,10,7)
    elif typ in (23,25,29,30):
        if device!="Local HMI":
            settext(2,device)
            k=s[4][0]-3
            changes.append((k,k+1,bytes([modbus.AREAS[area]])))
        elif area=="LB":
            k=s[4][0]-3
            changes.append((k,k+1,b"\x00"))
        if typ==25:
            settext(1,device);settext(5,str(address))
            region=0 if device=="Local HMI" else modbus.AREAS[area]
            k=s[4][0]-3
            changes.append((k+1,k+2,bytes([region])))
        settext(4,str(address));settext(8,"");settext(9,"")
        tag=s[7][1]
        changes.append((tag,tag+1,b"\0"))
        if typ==25:
            for label,font_field in ((12,13),(14,15)):
                settext(label,text or kind);font(font_field,18,10,7)
        elif typ==23:
            settext(13,"正常" if alarm else "OFF");settext(15,"报警" if alarm else "ON")
            if alarm:text="报警"
            font(14,20,12,6);font(16,20,12,6)
        else:
            k=s[11][1]
            if engineering is not None:
                typed_controls.scaling(dataType,decimals,limits,engineering)
            fmt=typed_controls.numeric_format(dataType,decimals,engineering)
            if displayDigits is not None:
                if typ!=30 or dataType!="UINT16" or decimals or type(displayDigits)!=int or not 1<=displayDigits<=5:
                    raise ValueError("显式位数只支持无小数的 UINT16 数显")
                fmt=(fmt[0],displayDigits,0)
            changes.append((k,k+4,struct.pack("<HBB",*fmt)))
            if typ==29:
                typed_controls._limits(dataType,limits)
                changes.append((k+4,k+20,struct.pack("<2d",*limits)))
                if engineering is not None:
                    changes.append((k+20,k+36,struct.pack("<2d",*engineering)))
            settext(23,"#"*displayDigits if displayDigits is not None else typed_controls.mask(dataType,decimals,engineering));font(24,20,10,5)
    else:
        raise ValueError("未声明的控件类型")
    return splice(source,changes)


def donor(donors,kind):
    """Resolve operation aliases without duplicating factory prototype entries."""
    return donors["位按钮" if kind in typed_controls.BIT_ACTIONS else "换页" if kind=="执行宏" else kind]


def recipes(tables):
    system=["Selection","Count","Command","Result"]
    def sized(v):
        b=str(v).encode("ascii")
        return struct.pack("<H",len(b))+b
    blocks=[];fid=1
    for tid,(name,names,rows) in enumerate(tables,1):
        header=struct.pack("<HHHH",0,1,len(rows),tid)
        cols=system+names
        parts=[header,sized(name),P(len(cols))]
        for i,k in enumerate(cols):
            parts.extend([struct.pack("<HHHBH",0,1,fid,6,2),sized(k),bytes((0,5,0)),P(len(rows))])
            parts.extend(sized(0 if i<4 else row[k]) for row in rows)
            fid+=1
        blocks.append(b"".join(parts))
    return b"".join(blocks)


def operation_writers():
    if __package__:
        from . import alarm_native,macro_native
    else:
        import alarm_native,macro_native
    return alarm_native,macro_native


def window_ids(profile,count):
    start=profile["firstWindow"];ext=profile["native"].get("extension")
    if not 1<=count<=profile["maxPages"]:raise ValueError("页面数量超出模板容量")
    if not ext:return list(range(start,start+count))
    n=min(count,ext["firstCount"]);extra=count-n
    if extra>ext["capacity"]:raise ValueError("页面数量超出已验证的原生窗口槽")
    return [*range(start,start+n),*range(ext["firstId"],ext["firstId"]+extra)]


def extension_flag(data,ext):
    # The final factory keypad is fixed in the pinned profiles; preceding user
    # edits can change its absolute position, but not the size of its record.
    marker=P(1)+string(ext["anchor"])+P(*ext["anchorCanvas"])
    if data.count(marker)!=1:raise ValueError("找不到唯一的原厂键盘窗口锚点")
    end=data.index(marker)+ext["anchorRecordBytes"]
    skip=4*(ext["firstId"]-ext["anchorId"]-1)
    if data[end-8:end]!=bytes.fromhex("0100162001001720") or data[end:end+skip]!=bytes(skip):
        raise ValueError("原厂键盘尾部或保留窗口槽不符")
    return end+skip


def render(raw,profile,model,tables,net,ops=None):
    if digest(raw)!=profile["sha256"]:
        raise ValueError("官方底板指纹不同：需要模板清单列出的版本，不接受其他工程替代")
    header,data=decode(raw)
    layout=profile["native"]
    donors={k:data[a:a+length] for k,(a,length) in layout["donors"].items()}
    start=layout["windowOffset"]
    name=string(layout["startWindow"])
    head=data[start+len(name):start+len(name)+layout["headBytes"]]
    pos=start+len(name)+len(head)
    desc=data[pos+4:pos+4+layout["descriptorBytes"]]
    end=pos+4+len(desc)
    ids=window_ids(profile,len(model))
    if ids!=[pg["id"] for pg in model]:raise ValueError("需求与母版的窗口编号不符")
    ext=layout.get("extension");n=min(len(model),ext["firstCount"]) if ext else len(model)
    if (not data.startswith(name,start) or data[pos:pos+4]!=P(1) or
            not desc.startswith(b"\x01\x80\x2d") or not data.startswith(bytes(4*(n-1)),end)):
        raise ValueError("起始页或相邻空窗口不符")
    pages,expected=[],[]
    for j,page in enumerate(model):
        title=string(page.get("nativeTitle",page["title"]))
        h=bytearray(head)
        if j:
            key=layout["layerGuidOffset"]
            h[key:key+16]=uuid.uuid5(uuid.NAMESPACE_URL,f'weintek-demo/{j}/'+page["title"]).bytes
        records=[];draw_count=0
        for ordinal,obj in enumerate(page["objects"]):
            if "drawing" in obj:
                if __package__:from . import drawing
                else:import drawing
                records.append(drawing.render(data,obj,draw_count));draw_count+=1;continue
            i=ordinal-draw_count
            if obj["kind"] in ("字符显示","字符输入"):
                if __package__:from . import text_native
                else:import text_native
                records.append(text_native.render(data,obj,i));continue
            if obj.get("nativeWordLamp"):
                if __package__:from . import word_lamp_native
                else:import word_lamp_native
                records.append(word_lamp_native.render(data,obj,i));continue
            if obj["kind"]=="趋势图":
                if __package__:from . import chart_display
                else:import chart_display
                records.append(chart_display.control(obj,i))
                continue
            if obj["kind"]=="事件列表":
                if __package__:from . import event_display
                else:import event_display
                records.append(event_display.control(obj,i))
                continue
            key=obj["kind"]=="执行宏"
            rec=control(donor(donors,obj["kind"]),i,obj["rect"],obj["text"],address=obj.get("address"),
                        target=10 if key else obj.get("target"),device=obj.get("device"),area=obj.get("area"),
                        limits=obj.get("limits"),alarm=obj.get("alarm",False),
                        dataType=obj.get("dataType","UINT16"),decimals=obj.get("decimals",0),kind=obj["kind"],
                        engineering=obj.get("engineering"),displayDigits=obj.get("displayDigits"))
            records.append(operation_writers()[1].set_button(rec,obj["macro"]) if key else rec)
        records=[page_layout.restyle(sys.modules[__name__],r,spec) for r,spec in zip(records,page["objects"],strict=True)]
        if page.get("consolePreview"):
            if __package__:from .console_native import align_record
            else:from console_native import align_record
            records=[align_record(rec,obj) for rec,obj in zip(records,page["objects"],strict=True)]
        serialized=(P(1) if j else b"")+title+h+P(len(records)+1)+desc+b"".join(records)
        pages.append(serialized)
        expected.append((page,records,title+h+P(len(records)+1)+desc))
    added=sum(len(p["objects"]) for p in model)+len(model)-1
    # A chart introduces the CTrendLimit class and one nested limit instance.
    added+=2*sum(o["kind"]=="趋势图" for p in model for o in p["objects"])
    edits=[(start,end+4*(n-1),b"".join(pages[:n])),*modbus.edits(data,net,string)]
    later=0;second=None
    if n<len(model):
        second=extension_flag(data,ext);length=4*(len(model)-n)
        if data[second:second+length]!=bytes(length):raise ValueError("扩展窗口槽不是空槽")
        edits.append((second,second+length,b"".join(pages[n:])))
        later=sum(1+len(pg["objects"])+2*sum(o["kind"]=="趋势图" for o in pg["objects"]) for pg in model[n:])
    if __package__:from . import trends
    else:import trends
    sampling=getattr(ops,"sampling",[])
    tags=getattr(ops,"tags",[])
    if tags:
        if __package__:from . import tag_native
        else:import tag_native
        edits+=tag_native.edits(data,tags,added)
    edits+=trends.edits(data,sampling,added+len(tags))
    if ops and (ops.alarms or ops.macros):
        alarms=list(ops.alarms.values())
        aw,mw=operation_writers()
        preceding=added+len(tags)+trends.class_count(sampling)
        edits+=aw.edits(data,alarms,preceding)+mw.edits(data,ops.macros,preceding,aw.class_count(alarms))
    if tables:
        key=b"\xff\xff\x01\x00\x13\x00CEBRecipeContainerS"
        at=data.index(key)+len(key)+2
        if data.count(key)!=1 or data[at-2:at+4]!=b"\x01\x00"+bytes(4):
            raise ValueError("模板的本机配方容器不是空表")
        edits.append((at,at+4,P(len(tables))+recipes(tables)))
    # Later MFC classes refer to their introduction index. Sites belong to the
    # pinned factory image; never replace arbitrary byte patterns in user data.
    for ref in layout["classLinks"]:
        old=struct.pack("<H",int(ref["word"],16))
        a,z=ref["range"]
        # References move only when objects are added before their class declaration.
        shift=added-later if second is not None and a<second else added
        new=struct.pack("<H",int(ref["word"],16)+shift)
        matches=[a+m.start() for m in re.finditer(re.escape(old),data[a:z])]
        if len(matches)!=ref["count"]:
            raise ValueError("官方底板的序列化引用不符合模板")
        edits.extend((i,i+2,new) for i in matches)
    return encode(header,splice(data,edits)),expected


def verify(raw,expected,first,tables,net,ops=None,extension=None):
    _,data=decode(raw)
    devices=modbus.read_devices(data,net,string)
    bindings=[];buttons=[]
    if tables:
        expected_recipe=b"CEBRecipeContainerS\x01\x00"+P(len(tables))+recipes(tables)
        if data.count(expected_recipe)!=1:
            raise ValueError("本机配方字段或记录回读不符")
    for j,(page,records,prefix) in enumerate(expected):
        if j:
            if extension and j==extension["firstCount"]:first=extension_flag(data,extension)
            if data[first:first+4]!=P(1):
                raise ValueError("窗口槽未启用")
            first+=4
        if not data.startswith(prefix,first):
            raise ValueError("成品窗口与需求不符："+page["title"])
        first+=len(prefix)
        for spec,rec in zip(page["objects"],records,strict=True):
            actual=data[first:first+len(rec)]
            if rec!=actual:
                raise ValueError("成品控件不符")
            if "drawing" in spec:
                if __package__:from . import drawing
                else:import drawing
                obj=drawing.read(actual)
                if any(obj[k]!=spec[k] for k in obj):raise ValueError("图元属性读回不符")
                first+=len(rec);continue
            if spec["kind"] in ("字符显示","字符输入"):
                if __package__:from . import text_native
                else:import text_native
                obj=text_native.read(actual)
                if any(obj[k]!=spec[k] for k in ("kind","device","area","address","dataType","span","rect")):
                    raise ValueError("字符对象读回不符")
                bindings.append(dict(window=page["id"],point=spec["point"],control=spec["kind"],**obj));first+=len(rec);continue
            if spec.get("nativeWordLamp"):
                if __package__:from . import word_lamp_native
                else:import word_lamp_native
                obj=word_lamp_native.read(actual)
                if any(obj[k]!=spec[k] for k in ("device","area","address","kind","rect","states")) or obj["writable"]:
                    raise ValueError("原生三态字灯读回不符")
                bindings.append(dict(window=page["id"],point=spec["point"],control=spec["kind"],**obj))
                first+=len(rec);continue
            if spec["kind"]=="趋势图":
                if __package__:from . import chart_display
                else:import chart_display
                chart_display.verify(actual,spec)
                first+=len(rec)
                continue
            if spec["kind"]=="事件列表":
                if __package__:from . import event_display
                else:import event_display
                event_display.verify(actual,spec)
                first+=len(rec)
                continue
            s=fields(actual)
            typ=actual[2]
            a=s[12 if typ in (21,33,25) else 13 if typ==23 else 23][0]
            if list(struct.unpack_from("<4i",actual,a-63))!=spec["rect"]:
                raise ValueError("成品坐标不符")
            if "address" in spec:
                row=dict(window=page["id"],rect=list(struct.unpack_from("<4i",actual,a-63)),
                         point=spec["point"],control=spec["kind"],**typed_controls.read_binding(actual,spec))
                bindings.append(row)
            if "macro" in spec:
                mid=operation_writers()[1].read_button(actual)
                if mid!=spec["macro"]:raise ValueError("宏按钮回读不符")
                buttons.append(dict(window=page["id"],rect=spec["rect"],button=s[12][2],id=mid,macro=ops.macros[mid]["name"]))
            if "target" in spec and (actual[s[11][1]]!=0 or struct.unpack_from("<H",actual,s[11][1]+2)[0]!=spec["target"]):
                raise ValueError("成品换页按钮不符")
            first+=len(rec)
    result=dict(devices=devices,bindings=bindings)
    if __package__:from . import trends
    else:import trends
    if getattr(ops,"tags",[]):
        if __package__:from . import data_ops,tag_native
        else:import data_ops,tag_native
        all_tags=tag_native.semantic(data_ops.tag_table(data)["rows"])
        if len(all_tags)!=28+len(ops.tags) or all_tags[28:]!=ops.tags:raise ValueError("原生标签回读不符")
        result["addedTags"]=all_tags[28:]
    if getattr(ops,"sampling",[]):result["sampling"]=trends.verify(data,ops.sampling)
    if ops and (ops.alarms or ops.macros):
        alarms=operation_writers()[0].verify(data,list(ops.alarms.values()))
        for m in ops.macros:
            if data.count(string(m["name"])+string(m["body"]))!=1:raise ValueError("成品宏正文回读不符："+m["name"])
        result.update(alarms=alarms,macros=ops.macros,macroButtons=buttons)
    return result
