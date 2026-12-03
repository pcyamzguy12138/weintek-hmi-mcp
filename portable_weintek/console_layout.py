# Source: pcyamzguy12138/weintek-hmi-mcp
"""Generate the preview scene and native objects from engineer-entered pairs."""
if __package__:from . import engine,typed_controls,console_native
else:import engine,typed_controls,console_native

MODES=("分区总览","分区参数","驱动操作","I/O监视")

def plan(q,profile,pi,windows,points,origins):
    page=q["页面"][pi];title=page["窗口"];cfg=page["操作台布局"]
    engine.keys(cfg,("类型","分组标题"),("反馈标题","输出标题"))
    mode=cfg["类型"];section=engine.text(cfg["分组标题"],24)
    if profile["id"]!="clean-lab" or mode not in MODES:
        raise ValueError(f"{title}：操作台布局需要 clean-lab 和已支持的页型")
    for k in ("反馈标题","输出标题"):
        if k in cfg:engine.text(cfg[k],12)
    incompatible={"图元","排版","控件调整","样式","局部调整","控件条件"} & page.keys()
    if incompatible or q.get("顶部状态栏") or q.get("样式") or any(g.get("窗口")==title for g in q.get("功能需求",[]) if "模板" in g):
        raise ValueError(f"{title}：操作台自带状态栏、排版和样式，请勿叠加另一套布局")
    rows=page["行"];limit=9 if mode=="I/O监视" else 8
    if not isinstance(rows,list) or not 2<=len(rows)<=2*limit or len(rows)%2:
        raise ValueError(f"{title}：每对两行（先反馈、后输出），每页 1～{limit} 对")
    fields=[];where={};names=set()
    for i,row in enumerate(rows):
        engine.keys(row,("控件","点位"),("标签","单位","标识"))
        name=engine.text(row["点位"],32)
        if name not in points:raise ValueError(f"{title} 第 {i+1} 行：未声明点位 {name}")
        b=points[name];kind=row["控件"];typ=b["dataType"]
        if typ not in ("BOOL","UINT16"):raise ValueError(f"{title}：此操作台仅支持 BOOL 或 UINT16，收到 {name}/{typ}")
        read="指示灯" if typ=="BOOL" else "数显"
        expected={"I/O监视":read,"分区总览":"数显","分区参数":"数值输入" if i%2 else "数显",
                  "驱动操作":"切换" if i%2 else "指示灯"}[mode]
        if kind!=expected:raise ValueError(f"{title} 第 {i+1} 行：应使用{expected}，不是{kind}")
        typed_controls.validate_kind(b,kind)
        key=("IO." if mode=="I/O监视" else "点.")+engine.text(row.get("标识",name),32)
        if key in where:raise ValueError(f"{title} 控件标识重复：{key}")
        where[key]=f"/行/{i}";names.add(name)
        fields.append(dict(b,key=key,kind=kind,point=name,text="",signal=engine.text(row.get("标签",name),28),
                           unit=engine.text(row["单位"],4) if "单位" in row else "",ioRow=i//2,ioSide=i%2))
    pairs=list(zip(fields[::2],fields[1::2],strict=True))
    if any(a["point"]==b["point"] for a,b in pairs):raise ValueError(title+"：反馈和输出必须是两个独立点位")
    if mode=="分区参数" and any(a["unit"]!=b["unit"] for a,b in pairs):
        raise ValueError(title+"：参数行的反馈与设定须使用相同单位")
    sources=sorted({o["device"] for o in fields});source=sources[0] if len(sources)==1 else f"{len(sources)} 台设备"
    controls=[]
    def add(role,key,rect,text="",**more):
        controls.append(dict(role=role,key=key,rect=list(rect),text=text,**more))
    def shape(key,rect,color):
        add("shape",key,rect,fill=color)
    def label(key,rect,text,role="label"):
        add(role,key,rect,text)
    def bind(o,role,rect):
        controls.append(dict(o,role=role,rect=list(rect)))
    for name,rect,color in (("底色",[0,0,1920,1080],"#F3F6F5"),("工作面",[24,108,1896,980],"#FFFFFF"),("导航底色",[0,994,1920,1080],"#243E41")):
        shape(name,rect,color)
    shape("状态栏.背景",[0,0,1920,72],"#172D32")
    for i in range(3):
        x=23+i*12
        add("line","状态栏.标记"+str(i),[x,23,x+12,48],stroke="#7BDABB",width=6)
    label("状态栏.设备",[72,4,340,39],q["项目名"],"device")
    local=sources==["Local HMI"]
    label("状态栏.副标题",[72,39,340,66],"本机离线演示" if local else "设备操作台","sub")
    for x in (353,677,1157,1595):
        shape("状态栏.分隔"+str(x),[x,12,x+2,60],"#486063")
    for x,r,k,v in [(385,655,"操作模式","本机演示" if local else "设备监视"),(711,1120,"当前窗口",title),
                     (1190,1560,"点位来源",source),(1630,1880,"本机时间","")]:
        label("状态栏."+k+".标题",[x,5,r,28],k,"meta")
        label("状态栏."+k,[x,30,r,66],v,"clock" if not v else "metaValue")
    pageTitle=engine.text(page["标题"],30)
    label("标题",[38,74,1400,106],pageTitle,"breadcrumb")
    headers=[];xs=[];rows=[]
    if mode=="分区总览":
        for i,(a,b) in enumerate(pairs):
            x=90+(i%4)*441;y=235+(i//4)*335;k=f"区{i+1}"
            shape(k+".边框",[x,y,x+417,y+309],"#D4E0DC")
            shape(k+".底色",[x+1,y+1,x+416,y+308],"#FFFFFF")
            shape(k+".表头",[x+1,y+1,x+416,y+55],"#EAF1EE")
            label(k+".名称",[x+24,y+4,x+393,y+52],a["signal"],"row")
            label(k+".实际标题",[x+24,y+77,x+392,y+111],cfg.get("反馈标题","实际值"),"monitorLabel")
            shape(k+".分隔",[x+24,y+230,x+393,y+232],"#E5ECE9")
            label(k+".设定标题",[x+24,y+244,x+170,y+291],cfg.get("输出标题","设定值"),"monitorLabel")
            bind(dict(a,variant="actual"),"read",[x+24,y+113,x+393,y+212])
            bind(dict(b,variant="target"),"read",[x+176,y+241,x+393,y+294])
    elif mode=="I/O监视":
        label("IO.页说明",[1430,160,1830,212],f"{len(fields)} 点 · 只读","ioNote")
        for side,name in enumerate(("输入反馈","输出命令／设定")):
            x=90+side*882;r=x+858;key="IO."+str(side)
            shape(key+".栏头",[x,220,r,269],"#DDEAE5")
            label(key+".栏名",[x+17,220,r-94,269],name,"ioGroup")
            label(key+".数量",[r-94,220,r-16,269],f"{len(pairs)} 点","ioNote")
            shape(key+".表头",[x,270,r,311],"#EFF4F2")
            for j,(left,right,column) in enumerate(((x+17,x+180,"地址"),(x+194,x+565,"信号名称"),(x+592,r-18,"当前值"))):
                label(f"{key}.列{j}",[left,270,right,311],column,"ioNote" if j==2 else "ioCol")
        for o in fields:
            i=o["ioRow"];x=90+o["ioSide"]*882;r=x+858;y=312+i*65;k=o["key"]
            if i%2:shape(k+".底色",[x,y,r,y+64],"#F7F9F8")
            # EBPro collapses one-pixel filled rectangles to (1,1)-(3,3) on compile.
            shape(k+".分隔",[x,y+63,r,y+65],"#DCE5E2")
            label(k+".地址",[x+17,y,x+180,y+64],f'{o["area"]}{o["address"]}',"ioAddress")
            label(k+".名称",[x+194,y,x+565,y+64],o["signal"],"ioName")
            bind(o,"ioBit" if o["dataType"]=="BOOL" else "ioValue",[x+592,y,r-18,y+64])
    elif mode=="分区参数":
        headers=["名称","设定值","当前值","单位"];xs=[96,650,1110,1560]
        rows=[[(a["signal"],None),("",b),("",a),(a["unit"],None)] for a,b in pairs]
    else:
        headers=["名称","操作命令","实际反馈"];xs=[96,650,1220]
        rows=[[(a["signal"],None),("",b),("",a)] for a,b in pairs]
    shape("分组.标线",[90,171,96,201],"#148270")
    label("分组.标题",[109,157,1050,213],section,"section")
    if headers:shape("表头底色",[90,219,1830,259],"#EAF1EE")
    right=xs[1:]+[1830]
    for j,col in enumerate(headers):
        label("列名."+str(j),[xs[j]+4,219,right[j]-12,259],col,"head")
    for i,row in enumerate(rows):
        top=263+i*76
        shape("分隔."+str(i),[90,top+66,1830,top+69],"#E5ECE9")
        for j,(text,o) in enumerate(row):
            x=xs[j]+4;r=right[j]-16
            if o is None:
                label(f"行{i}.列{j}",[x,top+4,r,top+60],text,"row" if j==0 else "detail")
                continue
            role={"数值输入":"input","数显":"read","点动":"jog","切换":"toggle","指示灯":"lamp"}[o["kind"]]
            if role in ("jog","toggle"):r=x+240
            elif role=="input":r=min(r,x+422)
            bind(o,role,[x,top+4,r,top+60])
    buttons=page.get("按钮",engine.default_buttons(q,title,profile))
    if not isinstance(buttons,list) or len(buttons)>profile["maxButtons"]:raise ValueError(title+"：导航超出容量")
    links=[]
    for j,b in enumerate(buttons):
        engine.keys(b,("名称","目标窗口"),("标识",))
        dest=b["目标窗口"]
        if dest not in windows or dest==title:raise ValueError(title+"：导航目标无效")
        key="按钮."+engine.text(b.get("标识",b["名称"]),32)
        where[key]=f"/按钮/{j}" if "按钮" in page else "/窗口"
        links.append((key,engine.text(b["名称"],18),windows[dest]))
    active=("当前页",title,windows[title])
    if "按钮" in page:links=[active,*links]
    else:links=sorted([active,*links],key=lambda item:item[2])
    for j,(key,name,target) in enumerate(links):
        count=len(links);x=12+1896*j//count;r=1896*(j+1)//count
        current=target==windows[title]
        if current:
            shape("当前页底色",[x,1005,r,1069],"#155955")
            shape("当前页标线",[x,996,r,1001],"#72D7BC")
        add("nav",key,[x,1005,r,1069],name,target=target,active=current)
    if len({o["key"] for o in controls})!=len(controls):raise ValueError(title+"：控件标识冲突")
    scene=dict(title=title,id=windows[title],objects=controls)
    model=console_native.convert(scene,profile)
    if origins:
        for o in model["objects"]:
            key=o["key"];o["origin"]=f"/页面/{pi}"+where.get(key,where.get(key.rsplit(".",1)[0],"/标题"))
    model["consolePreview"]=scene
    return model,names
