# Source: pcyamzguy12138/weintek-hmi-mcp
"""Four editable engineering tables, sharing the existing native project assembler."""
import copy
import math
import re
if __package__:from . import word_state_sheets as ws,bit_conditions as gates
else:import word_state_sheets as ws,bit_conditions as gates

FORMAT="weintek-engineer-tables/1"
XLSX="weintek-editable-xlsx/3-engineering"
FULL="weintek-engineer-tables/2"
FULL_XLSX="weintek-editable-xlsx/4-features"
FULL_WORD="weintek-engineer-tables/3"
FORMATS=(FORMAT,FULL,FULL_WORD)
# JSON has an explicit page row for every word control; the workbook's alternate insertion column is unnecessary.
WORD_SHEETS={**ws.SHEETS,ws.CONTROLS:(ws.SHEETS[ws.CONTROLS][0][:-1],ws.SHEETS[ws.CONTROLS][1][:-1])}
PAGES,POINTS,ROWS,BUTTONS="页面定义","工程点表","页面控件","导航按钮"
SHEETS={
    PAGES:(["序号","窗口","标题","排版","导航方式","工段"],[10,24,35,20,15,22]),
    POINTS:(["序号","名称","设备","寄存区","地址","类型","权限","下限","上限","小数位","工程下限","工程上限"],[10,25,21,14,13,16,14,16,16,12,16,16]),
    ROWS:(["窗口","行号","控件","标识","点位","标签","单位","文本"],[24,10,17,27,25,30,12,50]),
    BUTTONS:(["窗口","序号","名称","标识","目标窗口","执行宏"],[24,10,22,27,24,25])}
KINDS={"数显","数值输入","字符显示","字符输入","置位","复位","切换","点动","指示灯"}
EXT="页面扩展"
BUSINESS={"配方选择","配方预览","配方应用","配方回执","报警确认","报警状态","事件列表","采样读数","趋势图"}
FULL_PAGE_SHEETS={**SHEETS,ROWS:(SHEETS[ROWS][0]+["功能引用","字段","纵轴下限","纵轴上限"],SHEETS[ROWS][1]+[24,20,14,14])}


def point_columns(text_words):
    h,w=SHEETS[POINTS]
    return (h[:-2]+["占用字数"]+h[-2:],w[:-2]+[14]+w[-2:]) if text_words else (h,w)


def split(q,*,extended=False,word_refs=False,text_words=False):
    if (not isinstance(q,dict) or q.get("schema")!="weintek-project-assembly/1" or EXT in q
        or not all(isinstance(q.get(k),list) for k in ("页面","点位"))):
        raise ValueError("工程表需要统一组装需求")
    base={k:copy.deepcopy(v) for k,v in q.items() if k not in ("页面","点位")}
    extra={};tables={name:[] for name in SHEETS}
    for n,p in enumerate(q["点位"],1):
        fields=point_columns(text_words)[0][1:-2]
        if not isinstance(p,dict) or set(p)-{*fields,"工程范围"}:raise ValueError("工程点表含未支持字段")
        limits=p.get("工程范围",["",""])
        if not isinstance(limits,list) or len(limits)!=2:raise ValueError("工程范围需要上下限")
        tables[POINTS].append([n,*[p.get(k,"") for k in fields],*limits])
    for n,p in enumerate(q["页面"],1):
        win=p["窗口"];mode="指定" if "按钮" in p else "自动"
        tables[PAGES].append([n,win,p["标题"],p.get("排版",""),mode,p.get("工段","")])
        fields={k:copy.deepcopy(v) for k,v in p.items() if k not in ("窗口","标题","排版","行","按钮","工段")}
        kept=[]
        for i,r in enumerate(p["行"],1):
            if word_refs and ws.LINK in r:
                if set(r)-{ws.LINK,"标识"}:raise ValueError("多态页面引用有未支持的字段")
                tables[ROWS].append([win,i,"多态引用",r.get("标识",""),"","","","",r[ws.LINK],"","",""])
                continue
            kinds=r.keys()&BUSINESS
            if extended and len(kinds)==1:
                kind,=kinds;scale=r.get("纵轴",["",""])
                if not isinstance(scale,list) or len(scale)!=2:raise ValueError("纵轴须有两个值")
                tables[ROWS].append([win,i,kind,r.get("标识",""),"",r.get("标签",""),"","",r[kind],r.get("字段",""),*scale])
                continue
            if "文本" in r and not set(r)-{"文本","标识"}:kind="文本"
            elif r.get("控件") in KINDS and not set(r)-{"点位","控件","标识","标签","单位"}:kind=r["控件"]
            else:
                kept.append(copy.deepcopy(r));continue
            tables[ROWS].append([win,i,kind,*[r.get(k,"") for k in ("标识","点位","标签","单位","文本")],*([""]*4 if extended else [])])
        if kept:fields["保留行"]=kept
        if fields:extra[win]=fields
        for i,b in enumerate(p.get("按钮",[]),1):
            if set(b)-{"名称","标识","目标窗口","执行宏"}:raise ValueError("导航按钮含未支持字段")
            tables[BUTTONS].append([win,i,*[b.get(k,"") for k in SHEETS[BUTTONS][0][2:]]])
    if extra:base[EXT]=extra
    return base,tables


def scalar(v,what):
    if isinstance(v,str) and re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?",v):
        v=float(v) if re.search("[.eE]",v) else int(v)
    if type(v) not in (int,float) or type(v)==float and not math.isfinite(v):raise ValueError(what+" 不是有限数字")
    return v


def ordinal(v,label):
    n=scalar(v,label)
    if type(n)!=int or not 1<=n<=50000:raise ValueError(label+" 应为从 1 开始的整数")
    return n


def ordered(items,label,retained=()):
    final=[];original=iter(retained)
    if items and max(items)>len(items)+len(retained):raise ValueError(label+" 序号不连续或超过最终行数")
    for i in range(1,len(items)+len(retained)+1):
        final.append(items[i] if i in items else next(original))
    return final


def restore(base,tables,*,extended=False,word_refs=False,text_words=False):
    if not isinstance(base,dict) or base.get("schema")!="weintek-project-assembly/1" or {"点位","页面"}&base.keys():
        raise ValueError("配置与工程表不能重复定义页面或点位")
    if tables.keys()!=SHEETS.keys():raise ValueError("四张工程表不完整")
    q=copy.deepcopy(base);extra=q.pop(EXT,{})
    points={};pages={};by_name={};controls={};buttons={}
    def put(index,n,value,where):
        if n in index:raise ValueError(where+" 序号重复")
        index[n]=value
    def compact(keys,vals):return {k:v for k,v in zip(keys,vals,strict=True) if v!=""}
    for line,values in tables[POINTS]:
        where=f"{POINTS}:{line}";n=ordinal(values[0],where);p=compact(point_columns(text_words)[0][1:-2],values[1:-2])
        if not all(isinstance(p.get(k),str) and p[k] for k in ("名称","设备","地址")):raise ValueError(where+" 名称、设备、地址须为文字")
        for k in ("小数位","下限","上限","占用字数"):
            if k in p:p[k]=scalar(p[k],where+" "+k)
        lo,hi=values[-2:]
        if (lo=="")!=(hi==""):raise ValueError(where+" 工程范围必须成对填写")
        if lo!="":p["工程范围"]=[scalar(lo,where),scalar(hi,where)]
        put(points,n,p,where)
    for line,(seq,win,title,layout,mode,group) in tables[PAGES]:
        where=f"{PAGES}:{line}"
        if not isinstance(win,str) or not win or not title or win in by_name or mode not in ("自动","指定"):raise ValueError(where+" 窗口、标题或导航方式无效")
        p={"窗口":win,"标题":title}
        if group:p["工段"]=group
        if layout:p["排版"]=layout
        if mode=="指定":p["按钮"]=[]
        put(pages,ordinal(seq,where),p,where);by_name[win]=p;controls[win]={};buttons[win]={}
    if not isinstance(extra,dict) or extra.keys()-by_name.keys():raise ValueError("页面扩展引用不存在的窗口")
    point_names={p["名称"] for p in points.values()}
    for line,cells in tables[ROWS]:
        win,seq,kind,key,point,label,unit,text=cells[:8]
        ref,field,lo,hi=cells[8:] if extended else ("","","","")
        where=f"{ROWS}:{line}"
        if win not in by_name:raise ValueError(where+" 窗口不存在")
        if kind=="多态引用" and word_refs:
            if not isinstance(ref,str) or not ref or any(v!="" for v in (point,label,unit,text,field,lo,hi)):
                raise ValueError(where+" 多态引用只填功能引用；点位和状态写在多态分类表")
            if key and key!=ref:raise ValueError(where+" 多态标识与功能引用不一致")
            r={ws.LINK:ref}
        elif kind in BUSINESS and extended:
            if not isinstance(ref,str) or not ref or any((point,unit,text)):raise ValueError(where+" 业务控件须填功能引用，不填点位或静态文本")
            r={kind:ref}
            if kind=="配方预览" and isinstance(field,str) and field and isinstance(label,str) and label:r.update(字段=field,标签=label)
            elif kind=="配方预览" or label or field:raise ValueError(where+" 仅配方预览需要字段和标签")
            if (lo,hi)!=("",""):
                if kind!="趋势图":raise ValueError(where+" 仅趋势图使用纵轴")
                r["纵轴"]=[scalar(lo,where),scalar(hi,where)]
        elif (ref,field,lo,hi)!=("","","",""):raise ValueError(where+" 普通控件不能填业务引用列")
        elif kind=="文本" and text and not any((point,label,unit)):r={"文本":text}
        elif isinstance(kind,str) and kind in KINDS and point and not text:
            if point not in point_names:raise ValueError(f"{where} {win} 第 {seq} 行的点位「{point}」不在工程点表")
            r=compact(("点位","控件","标签","单位"),(point,kind,label,unit))
        else:raise ValueError(where+" 控件类型或内容不符")
        if key:r["标识"]=key
        put(controls[win],ordinal(seq,where),r,where)
    for line,(win,seq,name,key,target,macro) in tables[BUTTONS]:
        where=f"{BUTTONS}:{line}"
        if win not in by_name or "按钮" not in by_name[win] or not name or bool(target)==bool(macro):
            raise ValueError(where+" 指定导航页需要按钮名，换页与执行宏二选一")
        put(buttons[win],ordinal(seq,where),compact(("名称","标识","目标窗口","执行宏"),(name,key,target,macro)),where)
    for win,p in by_name.items():
        fields=extra.get(win,{})
        if not isinstance(fields,dict) or fields.keys()-{"操作台布局","保留行","样式","控件调整","局部调整","图元","页型","编号","动作",gates.SHEET} or not isinstance(fields.get("保留行",[]),list):
            raise ValueError(win+" 未识别的页面扩展")
        if word_refs and any(not isinstance(v,dict) or ws.LINK in v or v.get("控件") in ws.KINDS for v in fields.get("保留行",[])):
            raise ValueError(win+" 多态控件不能同时在保留行定义")
        p.update({k:v for k,v in fields.items() if k!="保留行"})
        p["行"]=ordered(controls[win],win+" 控件",fields.get("保留行",[]))
        if "按钮" in p:p["按钮"]=ordered(buttons[win],win+" 导航")
    q["页面"]=ordered(pages,PAGES);q["点位"]=ordered(points,POINTS)
    return q


def features():
    if __package__:from . import feature_tables
    else:import feature_tables
    return feature_tables


def export(q,*,feature_tables=False,word_state_tables=False):
    if word_state_tables and not feature_tables:raise ValueError("多态工程 JSON 需要 feature_tables")
    projected,words=ws.project(q,force=True) if word_state_tables else (q,None)
    if __package__:from . import drawing_tables as drawings
    else:import drawing_tables as drawings
    projected,shape_rows=drawings.project(projected)
    projected,gate_rows=gates.flatten(projected)
    text_words=any("占用字数" in r for r in projected.get("点位",[]))
    base,data=split(projected,extended=feature_tables,word_refs=word_state_tables,text_words=text_words)
    specs=SHEETS
    if feature_tables:
        codec=features();base,more=codec.split(base);data.update(more);specs={**FULL_PAGE_SHEETS,**codec.SHEETS}
    if words is not None:
        words[ws.CONTROLS]=[row[:-1] for row in words[ws.CONTROLS]]
        data.update(words);specs={**specs,**WORD_SHEETS}
    specs={**specs,POINTS:point_columns(text_words)}
    doc={"schema":FULL_WORD if word_state_tables else FULL if feature_tables else FORMAT,"配置":base,**{k:[dict(zip(specs[k][0],r,strict=True)) for r in rows] for k,rows in data.items()}}
    if shape_rows:doc[drawings.SHEET]=shape_rows
    if gate_rows:doc[gates.SHEET]=gate_rows
    if "功能需求" in base:doc["功能需求"]=base.pop("功能需求")
    if load(doc)!=q:raise ValueError("工程表不能无损表达需求")
    return doc


def load(doc):
    if not isinstance(doc,dict) or doc.get("schema") not in FORMATS:raise ValueError("工程表格式不符")
    word_refs=doc["schema"]==FULL_WORD;full=doc["schema"] in (FULL,FULL_WORD)
    specs={**FULL_PAGE_SHEETS,**features().SHEETS} if full else SHEETS
    if word_refs:specs={**specs,**WORD_SHEETS}
    if __package__:from . import drawing_tables as drawings
    else:import drawing_tables as drawings
    if doc.keys()-{drawings.SHEET,gates.SHEET,"功能需求"}!={"schema","配置",*specs} or not isinstance(doc["配置"],dict):
        raise ValueError("工程表格式或分类不符")
    text_words=isinstance(doc[POINTS],list) and any(isinstance(r,dict) and "占用字数" in r for r in doc[POINTS])
    specs={**specs,POINTS:point_columns(text_words)}
    tables={}
    for k,(headers,_) in specs.items():
        if not isinstance(doc[k],list) or len(doc[k])>50000:raise ValueError(k+" 应为有限行列表")
        rows=[]
        for i,r in enumerate(doc[k],2):
            if not isinstance(r,dict) or r.keys()-set(headers):raise ValueError(f"{k}:{i} 未定义的表头")
            vals=[r.get(h,"") for h in headers]
            if any(type(v) not in (int,float,str) for v in vals):raise ValueError(f"{k}:{i} 只支持文字和数字单元格")
            if k in ws.SHEETS:
                numeric={"顺序","状态值","宽(px)","高(px)","块序号"}
                if any(not isinstance(v,str) and not (type(v)==int and h in numeric) for h,v in zip(headers,vals)):
                    raise ValueError(f"{k}:{i} 数字只可填写于整数列，文案和引用必须是文字")
                vals=list(map(str,vals))
                if k==ws.CONTROLS:vals.append("")
            rows.append((i,vals))
        tables[k]=rows
    base=doc["配置"]
    if "功能需求" in doc:
        if "功能需求" in base:raise ValueError("功能需求不得重复定义")
        base={**base,"功能需求":doc["功能需求"]}
    if full:base=features().restore(base,{k:tables.pop(k) for k in features().SHEETS})
    words={k:tables.pop(k) for k in ws.SHEETS} if word_refs else None
    q=restore(base,tables,extended=full,word_refs=word_refs,text_words=text_words)
    q=ws.restore(q,words,named_links=True) if word_refs else q
    if gates.SHEET in doc:q=gates.restore(q,doc[gates.SHEET])
    return drawings.restore(q,doc[drawings.SHEET]) if drawings.SHEET in doc else q
