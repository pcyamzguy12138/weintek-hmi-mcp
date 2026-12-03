# Source: pcyamzguy12138/weintek-hmi-mcp
"""Offline evidence from a generated project, stored worksheet cells and declared PLC sources."""
from collections import Counter
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path
import math
import re
import struct
import xml.etree.ElementTree as ET

if __package__:from . import engine,file_audit_core as files,file_audit_tables,macro_lab,native,project_ops,resources_ops,source_view,typed_controls as typed
else:import engine,file_audit_core as files,file_audit_tables,macro_lab,native,project_ops,resources_ops,source_view,typed_controls as typed


def selected(v,a):
    matches=[o for p in v["pages"] if p["title"]==a["window"] for o in p["objects"] if o["key"]==a["control"]]
    if len(matches)!=1:raise ValueError("窗口和控件标识未唯一匹配")
    return matches[0]


def decimal(x):
    if type(x) not in (int,float,str) or len(str(x))>80:raise ValueError("无效数字")
    try:v=Decimal(str(x))
    except InvalidOperation as exc:raise ValueError("无效数字") from exc
    if not v.is_finite() or v and abs(v.adjusted())>100:raise ValueError("不支持的数值范围")
    return v


def display(v,a):
    obj=selected(v,a)
    if obj["kind"]!="数显":raise ValueError("只读显示模型必须选择实际数显控件")
    data_type=obj["dataType"];digits=obj["decimals"]
    scale=decimal(a.get("scale",1));bias=decimal(a.get("bias",0))
    if not isinstance(a["samples"],list) or not 1<=len(a["samples"])<=100:raise ValueError("提供 1~100 个样例")
    results=[]
    with localcontext() as ctx:
        ctx.prec=240
        for n,s in enumerate(a["samples"],1):
            engine.keys(s,(),("raw","quality","expectText"));q=s.get("quality","good")
            if "expectText" in s and not isinstance(s["expectText"],str):raise ValueError("expectText 需要字符串")
            value=None
            if q=="disconnected" and "raw" not in s:text=""
            elif q=="good" and "raw" in s:
                raw=decimal(s["raw"])
                if data_type=="FLOAT32":
                    try:f=struct.unpack("<f",struct.pack("<f",float(raw)))[0]
                    except (OverflowError,struct.error) as exc:raise ValueError("原值超出 FLOAT32 范围") from exc
                    if not math.isfinite(f):raise ValueError("原值超出 FLOAT32 范围")
                    raw=Decimal(str(f))
                else:
                    _,_,_,lo,hi=typed.TYPES[data_type]
                    if not lo<=raw<=hi or raw!=raw.to_integral_value():raise ValueError("原值与实际数据类型不符")
                value=raw*scale+bias
                text=format(value.quantize(Decimal(1).scaleb(-digits),rounding=ROUND_HALF_UP),"f")
            else:raise ValueError("good 需要原值；disconnected 不得附带新值")
            results.append(dict(sample=n,value=str(value) if value is not None else None,text=text,
                                status=("pass" if text==s["expectText"] else "fail") if "expectText" in s else "observed"))
    return dict(sourceSha256=v["sourceSha256"],control=a["control"],dataType=data_type,decimals=digits,scale=str(scale),bias=str(bias),
                samples=results,counts=dict(Counter(r["status"] for r in results)),scope="round-half-up; scale/bias and blank-on-disconnect are model assumptions, not decoded native settings",screenVerified=False)


def workbook(a):
    p=Path(a["path"]).resolve(strict=True);raw=files.read_bytes(p);pin=native.digest(raw)
    if a.get("expected_sha256",pin)!=pin:raise ValueError("工作簿指纹不匹配")
    limit=a.get("limit",50);offset=a.get("offset",0);filters=a.get("equals",{});term=a.get("contains","")
    if type(limit)!=int or not 1<=limit<=500 or type(offset)!=int or offset<0 or not isinstance(filters,dict) or any(type(x)!=str for x in filters.values()) or not isinstance(term,str):raise ValueError("筛选或分页参数错误，equals 匹配单元格文本")
    if (term or filters) and "sheet" not in a:raise ValueError("筛选前请选择 sheet")
    sheets={};items=[];count=0
    def visit(name,n,header,cells,first):
        nonlocal count
        if first:sheets[name]=list(header)
        if name!=a.get("sheet"):return
        if first:
            if len(header)!=len(set(header)) or not all(header) or set(filters)-set(header):raise ValueError("表头不唯一、为空或筛选列不存在")
            return
        row=dict(zip(header,cells))
        if all(row.get(k)==v for k,v in filters.items()) and (not term or any(term.casefold() in val.casefold() for val in cells)):
            if offset<=count<offset+limit:items.append(dict(sheet=name,excelRow=n,values=row))
            count+=1
    inventory=file_audit_tables._xlsx(raw,p.name,0,row_sink=visit)
    for s in inventory:sheets.setdefault(s["sheet"],[])
    if "sheet" in a and a["sheet"] not in sheets:raise ValueError("工作表不存在")
    return dict(workbookSha256=pin,sheets=sheets,matched=count,rows=items,nextOffset=offset+limit if offset+limit<count else None,formulaEvaluation=False)


def stripped(st):
    # Keep physical ST line numbers; ignore comments (including nested blocks) and literals.
    out=[];i=0;depth=0;quote=None
    while i<len(st):
        c=st[i];pair=st[i:i+2]
        if depth:
            if pair=="(*":depth+=1;i+=2;out.append("  ");continue
            if pair=="*)":depth-=1;i+=2;out.append("  ");continue
            out.append("\n" if c=="\n" else " ")
        elif quote:
            if c=="$" and i+1<len(st):out.append("\n" if st[i+1]=="\n" else "  ");i+=2;continue
            if c==quote:
                if st[i+1:i+2]==quote:i+=2;out.append("  ");continue
                quote=None
            out.append("\n" if c=="\n" else " ")
        elif pair=="(*":depth=1;out.append("  ");i+=2;continue
        elif pair=="//":
            end=st.find("\n",i)
            if end<0:break
            out.append("\n");i=end+1;continue
        elif c in ("'",'"'):quote=c;out.append(" ")
        else:out.append(c)
        i+=1
    if depth or quote:raise ValueError("PLC 源码有未闭合的注释或字符串")
    return "".join(out)


def plc_snapshot(path,symbols):
    p=Path(path).resolve(strict=True)
    if p.suffix.lower()!=".plcproj":raise ValueError("PLC 快照需要 .plcproj")
    def document(f):
        raw=files.read_bytes(f,maximum=8*1024**2)
        if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():raise ValueError("不支持带 DTD 的 PLC XML")
        return ET.fromstring(raw),native.digest(raw)
    doc,pin=document(p);entries=[];unresolved=[];origins=[]
    patterns={}
    for s in symbols:
        if not isinstance(s,str) or not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*|\[\d+\])*",s,re.ASCII):raise ValueError("仅支持明确的 PLC 符号路径")
        patterns[s]=re.compile(r"(?<![\w.])"+re.escape(s)+r"(?![\w.])",re.I)
    for node in doc.findall(".//{*}Compile"):
        name=node.get("Include","");f=(p.parent/name.replace("\\","/")).resolve()
        if not f.is_relative_to(p.parent) or not f.is_file():unresolved.append(name);continue
        if f.suffix.casefold() not in (".tcpou",".tcgvl",".tcdut",".tcio"):unresolved.append(name);continue
        tree,digest=document(f);origins.append(dict(file=name,sha256=digest))
        for b in tree.iter():
            kind=b.tag.rsplit("}",1)[-1]
            if kind not in ("ST","Declaration") or not b.text:continue
            for i,line in enumerate(stripped(b.text).splitlines(),1):
                for sym,regex in patterns.items():
                    for m in regex.finditer(line):
                        assignment=bool(re.match(r"\s*:=",line[m.end():]))
                        entries.append(dict(symbol=sym,file=name,section=kind,lineInSection=i,usage="literal assignment" if assignment else "reference",sourceSha256=digest))
    return dict(plcProjectSha256=pin,compiledFiles=origins,unresolvedFiles=unresolved,occurrences=entries,scope="literal paths in listed sources; aliases, pointers, indirect writes and runtime execution are not proven")


def stopped(v,a):
    obj=selected(v,a)
    if obj["kind"]!="数值输入":raise ValueError("请选择可写数值输入")
    point={k:obj[k] for k in ("device","area","address")}
    refs=resources_ops.references(dict(project=a["project"],index=a.get("index"),**point))
    contract=a.get("contract");snapshot=None
    if ("plc_project" in a)!=("contract" in a):raise ValueError("请成对提供 PLC 源工程和显式契约")
    if contract is not None:
        engine.keys(contract,("value_symbol","permit_symbol","permit_when","request_symbol","ack_symbol","result_symbol"))
        symbols=[contract[k] for k in ("value_symbol","permit_symbol","request_symbol","ack_symbol","result_symbol")]
        if type(contract["permit_when"])!=bool or len(set(symbols))!=len(symbols):raise ValueError("许可极性必须为布尔值，契约各角色须明确且不同")
        snapshot=plc_snapshot(a["plc_project"],symbols)
    return dict(sourceSha256=v["sourceSha256"],window=a["window"],control=a["control"],point=point,limits=obj["limits"],
                nativeWriteEntrypoints=refs["items"],declaredContract=contract,plcSnapshot=snapshot,
                bindingBetweenSymbolAndRegisterProven=False,permitEnforcedByPLC="not established",fieldAccepted=False,deviceActions=False)


def run(a):
    mode=a.get("mode")
    if mode=="workbook":
        engine.keys(a,("mode","path"),("expected_sha256","sheet","equals","contains","limit","offset"));return workbook(a)
    if mode=="display":
        engine.keys(a,("mode","project","window","control","samples"),("index","scale","bias"))
    elif mode=="stopped_parameter":
        engine.keys(a,("mode","project","window","control"),("index","contract","plc_project"))
    else:raise ValueError("mode: display/workbook/stopped_parameter")
    v=source_view.inspect(a["project"],a.get("index"))
    return display(v,a) if mode=="display" else stopped(v,a)
