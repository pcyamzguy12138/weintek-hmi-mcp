# Source: pcyamzguy12138/weintek-hmi-mcp
"""Editable equipment, recipe, macro, alarm and sampling rows for the assembly schema."""
if __package__:from . import engineering_tables as nt
else:import engineering_tables as nt

NET,REC,FIELD,DATA,MAP,MAC,ACT,ALARM,TREND=(
    "通讯设备","配方定义","配方字段","配方初值","配方映射","宏定义","宏动作","报警定义","趋势采样")
ACK=("请求序号","应答序号","结果码","成功码","部分失败码")
GUARD=("条件点位","比较","比较值")
SIMPLE={NET:"通讯",ALARM:"报警",TREND:"趋势"}
ROOTS={"通讯","配方","宏","报警","趋势"}
EMPTY="保留空趋势"
HEAD={
    NET:["序号","动作","设备名","驱动","传输","IP","端口","站号"],
    REC:["序号","表名",*ACK],FIELD:["表名","序号","名称","类型"],DATA:["表名","记录号","字段","值"],
    MAP:["表名","序号","字段","目标点"],MAC:["序号","名称",*GUARD],
    ACT:["宏名","序号","动作","目标点","值","来源点"],
    ALARM:["序号","名称","点位","条件","阈值","等级","文本"],TREND:["序号","名称","点位","周期秒","保存天数"]}
SHEETS={k:(v,[10 if h in ("序号","记录号") else 38 if h=="文本" else 23 for h in v]) for k,v in HEAD.items()}


def split(q):
    if EMPTY in q or not all(isinstance(q.get(k),list) for k in ROOTS-{"趋势"}) or not isinstance(q.get("趋势",[]),list):
        raise ValueError("业务表需要统一需求中的通讯、配方、宏、报警列表")
    base={k:v for k,v in q.items() if k not in ROOTS};tables={k:[] for k in HEAD}
    if q.get("趋势")==[]:base[EMPTY]=True
    for table,key in SIMPLE.items():
        for i,row in enumerate(q.get(key,[]),1):
            tables[table].append([i,*[row[h] for h in HEAD[table][1:]]])
    for i,r in enumerate(q["配方"],1):
        name=r["表名"];ack=r.get("PLC回执",{})
        tables[REC].append([i,name,*[ack.get(h,"") for h in ACK]])
        for j,f in enumerate(r["字段"],1):tables[FIELD].append([name,j,f["名称"],f["类型"]])
        for j,row in enumerate(r["记录"],1):
            for f,v in row.items():tables[DATA].append([name,j,f,v])
        for j,m in enumerate(r.get("应用映射",[]),1):tables[MAP].append([name,j,m["字段"],m["目标点"]])
    for i,m in enumerate(q["宏"],1):
        cond=m.get("条件",{});name=m["名称"]
        tables[MAC].append([i,name,*[cond.get(k,"") for k in ("点位","比较","值")]])
        for j,a in enumerate(m["动作"],1):tables[ACT].append([name,j,a["动作"],a["目标点"],a.get("值",""),a.get("来源点","")])
    return base,tables


def restore(base,tables):
    if ROOTS.intersection(base) or set(tables)!=set(HEAD):raise ValueError("业务表不完整或配置中重复定义业务分类")
    q=dict(base);empty=q.pop(EMPTY,False)
    if type(empty)!=bool:raise ValueError("保留空趋势应为布尔值")
    def rows(table):
        for line,values in tables[table]:
            yield f"{table}:{line}",dict(zip(HEAD[table],values,strict=True))
    def word(v,where):
        if not isinstance(v,str) or not v:raise ValueError(where+" 需要非空文字")
        return v
    def put(d,i,value,where):
        n=nt.ordinal(i,where)
        if n in d:raise ValueError(where+" 序号重复")
        d[n]=value
    def group(index,name,where):
        if name not in index:raise ValueError(where+" 引用的表名或宏名不存在")
        return index[name]
    for table,key in SIMPLE.items():
        indexed={}
        for where,r in rows(table):
            seq=r.pop("序号")
            for h,v in r.items():
                r[h]=nt.scalar(v,where+" "+h) if h in ("端口","站号","阈值","周期秒","保存天数") else word(v,where+" "+h)
            put(indexed,seq,r,where)
        if table!=TREND or indexed or empty:q[key]=nt.ordered(indexed,table)
    recipes={};recipe_order={}
    for where,r in rows(REC):
        name=word(r["表名"],where)
        if name in recipes:raise ValueError(where+" 表名重复")
        spec={"表名":name}
        if any(r[k]!="" for k in ACK):
            spec["PLC回执"]={k:nt.scalar(r[k],where+" "+k) if k in ACK[-2:] else word(r[k],where+" "+k) for k in ACK}
        put(recipe_order,r["序号"],spec,where);recipes[name]=(spec,{},{},{})
    for where,r in rows(FIELD):
        fields=group(recipes,r["表名"],where)[1]
        put(fields,r["序号"],{k:word(r[k],where) for k in ("名称","类型")},where)
    for where,r in rows(DATA):
        records=group(recipes,r["表名"],where)[2];key=word(r["字段"],where)
        record=records.setdefault(nt.ordinal(r["记录号"],where),{})
        if key in record:raise ValueError(where+" 同一记录的字段重复")
        record[key]=nt.scalar(r["值"],where)
    for where,r in rows(MAP):
        maps=group(recipes,r["表名"],where)[3]
        put(maps,r["序号"],{k:word(r[k],where) for k in ("字段","目标点")},where)
    for name,(spec,fields,records,maps) in recipes.items():
        spec["字段"]=nt.ordered(fields,name+" 字段");spec["记录"]=nt.ordered(records,name+" 记录")
        keys={f["名称"] for f in fields.values()}
        if len(keys)!=len(fields) or any(set(r)!=keys for r in records.values()):raise ValueError(name+" 字段名重复或初值与字段定义不一致")
        if maps:spec["应用映射"]=nt.ordered(maps,name+" 映射")
    q["配方"]=nt.ordered(recipe_order,REC)
    macros={};macro_order={}
    for where,r in rows(MAC):
        name=word(r["名称"],where)
        if name in macros:raise ValueError(where+" 宏名重复")
        spec={"名称":name}
        if any(r[k]!="" for k in GUARD):
            spec["条件"]={"点位":word(r["条件点位"],where),"比较":word(r["比较"],where),"值":nt.scalar(r["比较值"],where)}
        put(macro_order,r["序号"],spec,where);macros[name]=(spec,{})
    for where,r in rows(ACT):
        actions=group(macros,r["宏名"],where)[1];op=r["动作"];a={"动作":op,"目标点":word(r["目标点"],where)}
        if op=="写常数" and r["来源点"]=="":a["值"]=nt.scalar(r["值"],where)
        elif op=="复制点位" and r["值"]=="":a["来源点"]=word(r["来源点"],where)
        else:raise ValueError(where+" 选择写常数或复制点位，仅填写对应的值或来源点")
        put(actions,r["序号"],a,where)
    for name,(spec,actions) in macros.items():spec["动作"]=nt.ordered(actions,name+" 动作")
    q["宏"]=nt.ordered(macro_order,MAC)
    return q
