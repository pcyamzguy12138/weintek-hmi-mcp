# Source: pcyamzguy12138/weintek-hmi-mcp
"""Editable relational sheets for word-state bindings, ordered states and sealed images."""
import copy
import re

FORMAT="weintek-editable-xlsx/2-word-states"
LINK="多态表引用"
CONTROLS,STATES,ART="多态控件","多态状态","状态图资源"
SHEETS={
    CONTROLS:(["窗口","控件引用","控件类型","反馈点位","写点位","动作","标签","尺寸策略","新增到第几行"],[22,28,21,23,23,20,26,17,19]),
    STATES:(["窗口","控件引用","顺序","状态值","显示文案","填色","图态SHA256"],[22,28,10,13,40,15,68]),
    ART:(["图态SHA256","格式","宽(px)","高(px)","块序号","数据块"],[68,10,12,12,11,48])}
KINDS=("多态开关","字状态指示灯")
FIELDS=("控件","点位","写点位","动作","标签","尺寸策略")


def project(q,force=False):
    pages=q.get("页面") if isinstance(q,dict) else None
    if not isinstance(q,dict) or q.get("schema")!="weintek-project-assembly/1" or not isinstance(pages,list):
        if force:raise ValueError("多态分类表需要统一需求和已有页面")
        return q,None
    if not force and not any(isinstance(r,dict) and r.get("控件") in KINDS for p in pages if isinstance(p,dict) and isinstance(p.get("行"),list) for r in p["行"]):
        return q,None
    if __package__:from . import layout,art_order
    else:import layout,art_order
    body=copy.deepcopy(q);tables={name:[] for name in SHEETS};seen=set();images={}
    for page in body["页面"]:
        window=page["窗口"]
        for i,row in enumerate(page.get("行",[])):
            if LINK in row:raise ValueError("多态表引用是工作簿保留字段")
            if row.get("控件") not in KINDS:continue
            key=layout.row_name(row)
            if (window,key) in seen:raise ValueError(f"多态控件引用重复：{window}/{key}")
            seen.add((window,key))
            tables[CONTROLS].append([window,key,*[row.get(k,"") for k in FIELDS],""])
            for n,s in enumerate(row["状态表"],1):
                if not isinstance(s,dict) or not {"值","文案"}<=s.keys() or s.keys()-{"值","文案","填色","图态"}:raise ValueError("多态状态字段不完整或未支持")
                pic=s.get("图态");sha=""
                if pic is not None:
                    sha=pic["SHA256"]
                    if sha not in images:
                        art_order.raw_state(pic);images[sha]=pic
                        for j,chunk in enumerate(pic["数据块"],1):
                            tables[ART].append([sha,pic["格式"],*pic["尺寸"],j,chunk])
                    elif images[sha]!=pic:raise ValueError("相同图态指纹对应不同图项")
                tables[STATES].append([window,key,n,s["值"],s["文案"],s.get("填色",""),sha])
            page["行"][i]={k:v for k,v in row.items() if k not in (*FIELDS,"状态表")}
            page["行"][i][LINK]=key
    return body,tables


def number(v,low,high,label):
    if not re.fullmatch(r"[0-9]{1,8}",v) or not low<=int(v)<=high:raise ValueError(f"{label} 应为 {low} 到 {high} 的整数")
    return int(v)


def restore(body,tables,*,named_links=False):
    if __package__:from . import art_order,layout
    else:import art_order,layout
    if tables.keys()!=SHEETS.keys():raise ValueError("缺少已登记的多态分类表")
    controls={};states={};assets={};pictures={};used=set();new={}
    def error(sheet,line,message):raise ValueError(f"{sheet}:{line}：{message}")
    for line,(window,key,kind,point,write,action,label,fit,position) in tables[CONTROLS]:
        ident=(window,key)
        if not window or not key or not point or ident in controls or kind not in KINDS:error(CONTROLS,line,"绑定缺失、重复或控件类型无效")
        if kind==KINDS[0] and (not write or action!="按反馈循环") or kind==KINDS[1] and (write or action):error(CONTROLS,line,"开关需要写点位和按反馈循环；指示灯不能写入")
        controls[ident]={k:v for k,v in zip(FIELDS,(kind,point,write,action,label,fit)) if v!=""}
        if position:new[ident]=number(position,1,50000,f"{CONTROLS}:{line} 新增到第几行")
    for line,(sha,fmt,w,h,index,data) in tables[ART]:
        if not re.fullmatch("[a-f0-9]{64}",sha) or not data:error(ART,line,"图态指纹或数据缺失")
        i=number(index,1,685,f"{ART}:{line} 块序号")
        spec=fmt,(number(w,1,16000000,f"{ART}:{line} 宽"),number(h,1,16000000,f"{ART}:{line} 高"))
        old,parts=assets.setdefault(sha,(spec,{}))
        if old!=spec or i in parts:error(ART,line,"同一图态的规格不一致或数据块重复")
        parts[i]=data
    for sha,((fmt,size),parts) in assets.items():
        if set(parts)!=set(range(1,len(parts)+1)):raise ValueError(f"{ART}：图态块序号不连续：{sha}")
        pic={"格式":fmt,"尺寸":list(size),"SHA256":sha,"数据块":[parts[j] for j in sorted(parts)]}
        try:art_order.raw_state(pic)
        except (ValueError,OSError) as exc:raise ValueError(f"{ART}：图态数据与声明不符：{sha}") from exc
        pictures[sha]=pic
    values={}
    for line,(window,key,seq,value,caption,fill,sha) in tables[STATES]:
        ident=window,key
        if ident not in controls:error(STATES,line,"状态没有对应的窗口和控件引用")
        i=number(seq,1,256,f"{STATES}:{line} 顺序");v=number(value,0,65535,f"{STATES}:{line} 状态值")
        group=states.setdefault(ident,{});seen=values.setdefault(ident,set())
        if i in group or v in seen or not caption:error(STATES,line,"状态顺序或值重复，或文案为空")
        seen.add(v);s={"值":v,"文案":caption}
        if fill:
            if not re.fullmatch("#[0-9a-fA-F]{6}",fill):error(STATES,line,"填色应为 #RRGGBB")
            s["填色"]=fill
        if sha:
            if sha not in pictures:error(STATES,line,"找不到引用的图态")
            used.add(sha);s["图态"]=pictures[sha]
        group[i]=s
    if used!=set(pictures):raise ValueError("状态图资源里有未引用的图态")
    linked=set()
    if body.get("schema")!="weintek-project-assembly/1" or not isinstance(body.get("页面"),list):
        raise ValueError("多态表需要统一需求的页面列表")
    def attach(row,ident):
        group=states.get(ident,{})
        if len(group)<2 or set(group)!=set(range(1,len(group)+1)):raise ValueError(f"{ident}：状态顺序须从 1 连续编号，至少两态")
        row.update(controls[ident]);row["状态表"]=[group[j] for j in sorted(group)];linked.add(ident)
        if named_links and layout.row_name(row)!=ident[1]:row["标识"]=ident[1]
    for p in body["页面"]:
        if not isinstance(p,dict) or not isinstance(p.get("行",[]),list):raise ValueError("多态页面结构无效")
        for row in p.get("行",[]):
            if not isinstance(row,dict):raise ValueError("页面行需要对象")
            if LINK not in row:continue
            ident=p.get("窗口"),row.pop(LINK)
            if not all(isinstance(v,str) for v in ident):raise ValueError("页面多态引用不是文字")
            if ident not in controls or ident in linked or ident in new or any(k in row for k in (*FIELDS,"状态表")):
                raise ValueError(f"页面的多态关联缺失、重复或与绑定表冲突：{ident}")
            attach(row,ident)
        inserts=sorted((i,ident) for ident,i in new.items() if ident[0]==p.get("窗口"))
        if inserts:
            rows=p.setdefault("行",[])
            if len({i for i,_ in inserts})!=len(inserts) or inserts[-1][0]>len(rows)+len(inserts):
                raise ValueError(f"{p['窗口']}：新增行位置重复或超出最终页面行数")
            for i,ident in inserts:
                if ident in linked:raise ValueError("新增控件窗口或引用重复")
                row={"标识":ident[1]};attach(row,ident);rows.insert(i-1,row)
    if linked!=set(controls):raise ValueError("多态控件表存在未关联到页面的控件")
    return body
