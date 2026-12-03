# Source: pcyamzguy12138/weintek-hmi-mcp
"""Three reusable engineer intents rendered with existing native object writers."""
import math

if __package__:from . import engine,layout,parameter_groups_core as pg
else:import engine,layout,parameter_groups_core as pg

PARAM,CMD,STATE="参数行","命令＋独立反馈","状态矩阵"
ROLES={PARAM:(("设定点","设定","setpoint"),("实际点","实际","feedback")),
       CMD:(("命令点","命令","command"),("反馈点","反馈","feedback")),
       STATE:(("状态点","状态","status"),)}
ALIASES={k:k for k in ROLES}|{"命令+独立反馈":CMD}
NAMES={**ALIASES,"温区设定":PARAM,"温度设定":PARAM,"参数设定":PARAM,"传动命令与反馈":CMD,"启停与反馈":CMD,"输入状态":STATE,"通道状态":STATE}


def category(r):
    if not isinstance(r,dict):return None
    if "类型" in r:return ALIASES.get(r["类型"]) if isinstance(r["类型"],str) else None
    if isinstance(r.get("名称"),str) and r["名称"] in NAMES:return NAMES[r["名称"]]
    items=r.get("项目");first=r.get("模板") if "模板" in r else items[0] if isinstance(items,list) and items else None
    if isinstance(first,dict):
        found=[k for k,roles in ROLES.items() if all(f in first for f,_,_ in roles)]
        if len(found)==1:return found[0]
    return None


def numbered(n):
    if type(n)!=int or not 0<=n<=65535:raise ValueError("编号必须是 0 至 65535 的整数")
    return n


def rows(spec,kind):
    if "项目" in spec:
        if "模板" in spec or "编号" in spec:raise ValueError("逐项填写与编号模板不能混用")
        source=spec["项目"]
        if not isinstance(source,list) or not 1<=len(source)<=64:raise ValueError("每组需要 1 至 64 项")
        data=[]
        for i,r in enumerate(source,1):
            if not isinstance(r,dict):raise ValueError("每项必须是对象")
            data.append((numbered(r.get("编号",i)),{k:v for k,v in r.items() if k!="编号"}))
    else:
        nums=spec.get("编号");tpl=spec.get("模板")
        if not isinstance(nums,list) or not 1<=len(nums)<=64 or not isinstance(tpl,dict) or not all(isinstance(v,str) for v in tpl.values()):
            raise ValueError("需要编号数组及文字模板，{n} 表示当前编号")
        data=[(numbered(n),{k:v.replace("{n}",str(n)) for k,v in tpl.items()}) for n in nums]
    ids=[i for i,_ in data]
    if len(set(ids))!=len(ids):raise ValueError("组内编号不能重复")
    for n,r in data:
        engine.keys(r,("名称",*(f for f,_,_ in ROLES[kind])),("单位",) if kind==PARAM else ())
        engine.text(r["名称"],28)
        if "单位" in r:engine.text(r["单位"],12)
    order=spec.get("顺序","原序")
    if isinstance(order,list):
        if len(order)!=len(ids) or set(map(numbered,order))!=set(ids):raise ValueError("显示顺序必须恰好列出所有声明的编号")
        byid=dict(data);return [(n,byid[n]) for n in order]
    if order not in ("原序","反序"):raise ValueError("顺序应为原序、反序或明确的编号列表")
    return data if order=="原序" else data[::-1]


def overlaps(a,b):return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]


def create(spec,kind,points,objects,profile,style,origin):
    required=("名称","窗口")
    engine.keys(spec,required,("类型","项目","模板","编号","顺序","列数","区域","表格样式",*(("动作",) if kind==CMD else ("显示表头",) if kind==STATE else ())))
    name=engine.text(spec["名称"],32);data=rows(spec,kind)
    if profile["canvas"]!=[1920,1080]:raise ValueError("可重复控件组目前适配 1920×1080 横屏")
    if kind==CMD and spec.get("动作") not in engine.typed_controls.BIT_ACTIONS:raise ValueError("命令组须明确动作：置位、复位、切换或点动")
    cols=spec.get("列数",4 if kind==STATE else 1)
    if type(cols)!=int or not 1<=cols<=(8 if kind==STATE else 3):raise ValueError("列数超过该组的布局容量")
    def rect_ok(r):return isinstance(r,list) and len(r)==4 and all(type(x)==int for x in r) and 0<=r[0]<r[2]<=1920 and 0<=r[1]<r[3]<=1080
    occupied=[o["rect"] for o in objects if "drawing" not in o];bounds=spec.get("区域",[90,171,1830,923])
    if not rect_ok(bounds):raise ValueError("区域须为画布内的 [左,上,右,下] 像素坐标")
    show_head=spec.get("显示表头",kind!=STATE)
    if type(show_head)!=bool:raise ValueError("显示表头须为布尔值")
    if "表格样式" in spec and spec["表格样式"]!="细线":raise ValueError("组表格样式须为细线，省略时不生成装饰")
    l,t,r,b=bounds;header=96 if show_head else 54;pitch=76;height=header+math.ceil(len(data)/cols)*pitch
    if "区域" not in spec:
        for top in sorted({t,*(box[3]+12 for box in occupied if box[3]+12>=t)}):
            if top+height<=b and not any(overlaps([l,top,r,top+height],box) for box in occupied):t=top;break
        else:raise ValueError("没有足够的连续空位；调整列数、区域或指定其他窗口")
    if t+height>b:raise ValueError("区域高度不足，不能裁掉项目")
    gap=20;cell=(r-l-(cols-1)*gap)//cols
    if cell<(150 if kind==STATE else 400):raise ValueError("区域宽度不足")
    out=[];keys={o["key"] for o in objects};writes=set();feedback=set();links=[]
    def emit(key,kind,box,text="",**kw):
        if key in keys:raise ValueError("组控件标识与已有对象重名："+key)
        if not rect_ok(box) or box[2]-box[0]<1 or any(overlaps(box,old) for old in occupied):raise ValueError("组控件与已有对象重叠或越界："+key)
        keys.add(key);occupied.append(box);o=dict(key=key,kind=kind,rect=box,text=text,**kw)
        if origin:o["origin"]=origin
        if style:layout.check_object_style(o,style);o["style"]=style
        out.append(o)
    prefix="组."+name+"."
    emit(prefix+"标题","文本",[l,t,r,t+42],name)
    def spans(x):
        edges=([0,.32,.58,.84,1] if kind==PARAM else [0,.42,.72,1] if kind==CMD else [0,.59,1])
        return [(x+int(cell*a),x+int(cell*z)-8) for a,z in zip(edges,edges[1:])]
    if show_head:
        labels=["名称","设定值","当前值","单位"] if kind==PARAM else ["名称","命令","实际反馈"] if kind==CMD else ["输入通道","当前状态"]
        for col in range(min(cols,len(data))):
            for h,(x,z) in zip(labels,spans(l+col*(cell+gap)),strict=True):
                emit(prefix+f"列{col+1}."+h,"文本",[x,t+48,z,t+88],h)
    for j,(n,row) in enumerate(data):
        y=t+header+(j//cols)*pitch;s=spans(l+j%cols*(cell+gap));ident=prefix+str(n)+"."
        def box(index):return [s[index][0],y,s[index][1],y+58]
        emit(ident+"名称","文本",box(0),row["名称"])
        for idx,(field,role,semantic) in enumerate(ROLES[kind],1):
            point=engine.text(row[field],32);binding=points.get(point)
            if binding is None:raise ValueError("未声明点位："+point)
            if (kind==PARAM and binding["dataType"] in ("BOOL","STRING")) or (kind!=PARAM and binding["dataType"]!="BOOL"):
                raise ValueError("点位类型不符合"+role+"："+point)
            native_kind=pg.kind(semantic,binding,spec["动作"] if kind==CMD and field=="命令点" else None)
            slots=pg.binding_slots(binding)
            (writes if semantic in pg.WRITES else feedback).update(slots)
            key=ident+role
            emit(key,native_kind,box(idx),spec["动作"] if kind==CMD and field=="命令点" else "",point=point,**binding)
            links.append((key,native_kind,point,n,role))
        if kind==PARAM and row.get("单位"):emit(ident+"单位","文本",box(3),row["单位"])
    if writes&feedback:raise ValueError("命令或设定与独立实际反馈不能共用物理地址")
    if spec.get("表格样式")=="细线":
        if __package__:from . import drawing
        else:import drawing
        paint=[]
        def band(key,rect,fill):
            x,y,r,b=rect
            paint.append(dict(名称=prefix+key,类型="矩形",位置=[x,y],尺寸=[r-x,b-y],填充=fill,线宽=0))
        if show_head:band("表头底色",[l,t+48,r,t+88],"#ECF2F1")
        for o in out:
            if o["kind"]=="数值输入":
                # The numeric editor paints its own opaque face. Keep the indicator outside its hit box.
                x,y,z,h=o["rect"]
                band(o["key"][len(prefix):]+".底框",[x-3,y-2,z+3,h+2],"#96B2AB")
        for j,y in enumerate(sorted({o["rect"][3] for o in out if "point" in o}),1):
            # A 1 px filled rectangle degenerates to (1,1,3,3) in the vendor compiler.
            band(f"行分隔{j}",[l,y+3,r,y+7],"#E7EEEB")
        # Backgrounds are native drawing records; no inactive shape is added to the touch map.
        back=drawing.plan({"图元":paint},profile,keys)
        if origin:
            for o in back:o["origin"]=origin
        out=back+out
    return out,links,writes,feedback


def append(q,model,profile,points,ops,origins,review_only):
    pages={p["title"]:p for p in model};styles={p["窗口"]:p.get("样式",{}) for p in q["页面"]}
    used=set();writes=set();feedback=set();ops.groups={};ops.group_errors={}
    specs=q.get("功能需求",[])
    if not isinstance(specs,list):return used
    for i,r in enumerate(specs):
        kind=category(r)
        if not kind:continue
        try:
            page=pages.get(r.get("窗口"))
            if page is None:raise ValueError("控件组引用未声明窗口")
            style={**layout.style(q.get("样式",{})),**layout.style(styles[page["title"]])}
            objects,links,w,f=create(r,kind,points,page["objects"],profile,style,f"/功能需求/{i}" if origins else "")
            if writes&f or feedback&w:raise ValueError("不同控件组的写地址与独立反馈地址冲突")
            writes.update(w);feedback.update(f)
            combined=page["objects"]+objects
            page["objects"]=[o for o in combined if "drawing" in o]+[o for o in combined if "drawing" not in o]
            ops.groups[i]=(kind,links);used.update(v[2] for v in links)
        except (ValueError,KeyError,TypeError) as exc:
            if not review_only:raise ValueError(f"/功能需求/{i}: {exc}") from exc
            ops.group_errors[i]=str(exc)
    return used
