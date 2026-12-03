# Source: pcyamzguy12138/weintek-hmi-mcp
"""Pixel-defined local station status bar shared by the six ordinary native windows."""
if __package__:from . import drawing
else:import drawing

def attach(q,pages,profile,ops,origins):
    cfg=q["顶部状态栏"]
    if (not isinstance(cfg,dict) or set(cfg)!={"设备名","副标题","配方表","报警","报警页"} or
        not all(isinstance(v,str) and v.strip() for v in cfg.values()) or len(cfg["设备名"])>9 or len(cfg["副标题"])>15):
        raise ValueError("顶部状态栏需要设备名、副标题、配方表、报警和报警页")
    if profile["id"]!="clean-lab" or q["通讯"]:raise ValueError("此状态栏用于无外部通讯的本机横屏示例")
    recipe=ops.recipes.get(cfg["配方表"],{});alarm=ops.alarms.get(cfg["报警"])
    dest=next((p["id"] for p in pages if p["title"]==cfg["报警页"]),None)
    if "applied" not in recipe or not alarm or dest is None:raise ValueError("顶部需本机配方应用、已声明报警及其窗口")
    for page in pages:
        other=page["objects"];items=[];shapes=[];prefix="状态栏."
        if any(o["rect"][1]<72 for o in other if "drawing" not in o):raise ValueError("顶部 72 像素必须为状态栏留空")
        def item(key,kind,rect,text,pt,color,**extra):
            items.append(dict(key=prefix+key,kind=kind,rect=rect,text=text,style={"字号":pt,"文字色":color},**extra))
        def rect(key,box,color):
            l,t,r,b=box;shapes.append(dict(名称=prefix+key,类型="矩形",位置=[l,t],尺寸=[r-l,b-t],填充=color,线宽=0))
        def tx(key,s,box,pt,color):item(key,"文本",box,s,pt,color)
        def word(key,addr,point,box,digits,color="#EDF7F4"):
            item(key,"数显",box,"",16,color,device="Local HMI",area="LW",dataType="UINT16",access="只读",
                 address=addr,span=1,decimals=0,displayDigits=digits,point=point)
        rect("背景",[0,0,1920,72],"#172D32")
        for j in range(3):
            x=23+j*12
            shapes.append(dict(名称=prefix+"标记"+str(j+1),类型="直线",起点=[x,23],终点=[x+12,48],线宽=6,线色="#7BDABB"))
        for x in (266,580,1001):rect("隔线"+str(x),[x,12,x+2,61],"#486063")
        rect("摘要底色",[1225,8,1708,64],"#264247")
        tx("设备",cfg["设备名"],[69,5,255,40],19,"#F1F7F6")
        tx("副标题",cfg["副标题"],[69,40,255,69],11,"#B7CCCE")
        for key,x,r,value,color in (("操作模式",282,420,"本机演示","#F1F7F6"),("运行状态",432,565,"未采集","#C2CED0"),
               ("已生效配方",598,815,None,None),("当前层 / 总层",828,990,"未配置","#C2CED0"),
               ("PLC 通讯",1018,1210,"未配置","#C2CED0"),("报警摘要",1241,1510,None,None),("本机时间",1740,1915,None,None)):
            tx(key+".标题",key,[x,4,r,29],12,"#ADC3C6")
            if value:tx(key+".值",value,[x,31,r,68],16,color)
        tx("配方前缀","记录号",[598,31,683,68],16,"#F1F7F6")
        word("配方值",recipe["applied"],cfg["配方表"]+".生效",[684,30,799,67],len(str(recipe["count"])))
        item("报警值","指示灯",[1240,30,1510,65],"",16,"#F1F7F6",point=cfg["报警"],device="Local HMI",area="LB",
             address=12400+alarm["category"],dataType="BOOL",access="只读",alarm=True)
        if page["id"]!=dest:
            item("查看报警","换页",[1525,13,1695,60],"查看报警",15,"#DFF2ED",target=dest)
            items[-1]["style"].update(按钮底图="无",文字对齐="居中")
        else:tx("报警页提示","报警记录",[1545,24,1695,61],14,"#B7CCCE")
        for j,(label,addr) in enumerate((("时",9019),("分",9018),("秒",9017))):
            x=1734+59*j;word("时钟"+label,addr,"本机时间."+label,[x,30,x+44,68],2)
            if j<2:tx("冒号"+str(j),":",[x+45,30,x+58,68],16,"#EDF7F4")
        backs=drawing.plan({"图元":shapes},profile,{o["key"] for o in other})
        if {o["key"] for o in items}&{o["key"] for o in other}:raise ValueError("状态栏控件重名")
        if origins:
            for o in backs+items:o["origin"]="/顶部状态栏"
        page["objects"]=[o for o in other if "drawing" in o]+backs+[o for o in other if "drawing" not in o]+items
