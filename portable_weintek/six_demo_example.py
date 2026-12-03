# Source: pcyamzguy12138/weintek-hmi-mcp
"""A fully local six-window station. Every command, readback and alarm is explicitly bound."""
if __package__:from .function_groups_example import order as groups_order
else:from function_groups_example import order as groups_order

def order():
    q=groups_order();pages=q["页面"];names=[p["窗口"] for p in pages]
    q["项目名"]="六区工艺操作台";q["机型"]={"底板文件":"template_1920x1080.cmtp","像素宽":1920,"像素高":1080}
    q["功能需求"][2].update(列数=3,显示表头=True)
    for g in q["功能需求"]:g["表格样式"]="细线"
    for p in q["点位"]:
        p["权限"]="读写"
        if p["寄存区"]=="LW":p.update(下限=0,上限=250)
    def const(k,v):return dict(动作="写常数",目标点=k,值=v)
    def copy(src,k):return dict(动作="复制点位",来源点=src,目标点=k)
    ids=range(1,7);channels=range(1,25);drives=[1,3,5,8]
    q["宏"]=[dict(名称="LoadSampleA",动作=[const(f"温区{i}设定",130+i*2) for i in ids]+[const(f"通道{i}状态",int(i%4!=0)) for i in channels]),
        dict(名称="SampleTemperatures",动作=[copy(f"温区{i}设定",f"温区{i}实际") for i in ids]),
        dict(名称="SampleDrives",动作=[copy(f"传动{i}命令",f"传动{i}反馈") for i in drives]),
        dict(名称="LoadSampleB",动作=[const(f"通道{i}状态",int(i%4==0)) for i in channels]),
        dict(名称="InjectHigh",动作=[const("温区1实际",228)])]
    recipe="ZoneProfiles"
    q["顶部状态栏"]={"设备名":"六区工艺台","副标题":"本机离线演示","配方表":recipe,"报警":"一区高温","报警页":"报警记录"}
    q["配方"]=[dict(表名=recipe,字段=[dict(名称=f"Z{i}",类型="uint16") for i in ids],
        记录=[{f"Z{i}":v+i*2 for i in ids} for v in (130,155,205)],
        应用映射=[dict(字段=f"Z{i}",目标点=f"温区{i}设定") for i in ids])]
    q["报警"]=[dict(名称="一区高温",点位="温区1实际",条件=">",阈值=200,等级="高",文本="一区温度超过 200 °C")]
    q["趋势"]=[dict(名称="一区温度",点位="温区1实际",周期秒=1,保存天数=0)]
    def read(n,caption):return dict(控件="数显",点位=n,标签=caption,单位="°C")
    pages[0]["行"]=[dict(文本="当前工况"),read("温区1设定","一区设定"),read("温区1实际","一区实测"),{"报警状态":"一区高温"},{"趋势图":"一区温度","纵轴":[0,250]}]
    pages[4]["行"]=[{"配方选择":recipe},*[{"配方预览":recipe,"字段":f"Z{i}","标签":f"温区 {i}  /  °C"} for i in ids],{"配方应用":recipe}]
    pages[5]["行"]=[{"报警状态":"一区高温"},read("温区1实际","监测温度"),{"报警确认":"全部"},{"事件列表":"全部"}]
    buttons=[("载入样本 A","LoadSampleA"),("模拟采样","SampleTemperatures"),("模拟反馈","SampleDrives"),("载入样本 B","LoadSampleB"),None,("注入高温","InjectHigh")]
    def band(name,rect,color):
        x,y,r,b=rect
        return dict(名称=name,类型="矩形",位置=[x,y],尺寸=[r-x,b-y],填充=color,线宽=0)
    def entry(name,rect):
        x,y,r,b=rect
        return band(name,[x-3,y-2,r+3,b+2],"#96B2AB")
    for index,(pg,action) in enumerate(zip(pages,buttons)):
        title=pg["窗口"];pg["标题"]=title
        adj={"标题":{"矩形":[38,74,1400,106],"样式":{"字号":18,"文字色":"#213A3E"}}}
        pg["图元"]=[band("底色",[0,0,1920,1080],"#F3F6F5"),
            band("工作面",[24,108,1896,980],"#FFFFFF"),band("导航底色",[0,994,1920,1080],"#243E41")]
        buttons_for=[]
        for j,t in enumerate(names):
            box=[12+318*j,1005,318*(j+1)-2,1069]
            if t==title:
                pg["行"].append(dict(标识="当前页",文本=t));key="当前页"
            else:
                buttons_for.append(dict(名称=t,目标窗口=t));key="按钮."+t
            adj[key]={"矩形":box,"样式":{"字号":19,"文字色":"#FFFFFF" if t==title else "#D3E5E2","文字对齐":"居中"}}
            if t==title:
                pg["图元"]+= [band("当前页底色",box,"#155955"),band("当前页标线",[box[0],996,box[2],1001],"#72D7BC")]
            else:adj[key]["样式"]["按钮底图"]="无"
        if action:
            caption,macro=action;buttons_for.append(dict(名称=caption,执行宏=macro))
            action_rect=[1515,119,1830,169]
            pg["图元"].append(band("操作键底色",action_rect,"#DBEBE5"))
            adj["按钮."+caption]={"矩形":action_rect,"样式":{"字号":19,"文字色":"#185D56","按钮底图":"无","文字对齐":"居中"}}
        pg["按钮"]=buttons_for;pg["控件调整"]=adj
        if index==0:
            adj["当前工况"]={"矩形":[90,165,1405,213],"样式":{"字号":22,"文字色":"#234643"}}
            for j,key in enumerate(("温区1设定.数显","温区1实际.数显","报警状态.一区高温")):
                x=90+j*588
                adj[key+".标签"]={"矩形":[x+12,237,x+548,281],"样式":{"字号":18,"文字色":"#4B6761"}}
                adj[key]={"矩形":[x+12,291,x+548,360],"样式":{"字号":30,"文字色":"#183F39"}}
                pg["图元"].append(band("读数区"+str(j+1),[x,229,x+557,373],"#EDF4F1"))
            adj["一区温度曲线"]={"矩形":[90,454,1830,939]}
            pg["行"][4]["标识"]="一区温度曲线"
            pg["行"].append(dict(标识="曲线标题",文本="一区实测温度趋势  /  °C"))
            adj["曲线标题"]={"矩形":[90,393,1830,443],"样式":{"字号":20,"文字色":"#234643"}}
        if index==5:adj["事件列表.全部"]={"矩形":[90,520,1830,945]}
        if index==4:pg["图元"].append(entry("记录输入底框",[650,171,950,229]))
        in_table=([(f"配方选择.{recipe}.预览记录",171),(f"配方应用.{recipe}.应用配方",829)] if index==4
                  else [("报警确认.全部",359)] if index==5 else [])
        for j,(key,y) in enumerate(in_table):
            rect=[1170,y,1560,y+58]
            pg["图元"].append(band("行操作底色"+str(j+1),rect,"#DBEBE5"))
            adj[key]={"矩形":rect,"样式":{"字号":19,"文字色":"#185D56","文字对齐":"居中","按钮底图":"无"}}
    def item(page,key,kind):return dict(窗口=page,控件=key,控件类型=kind)
    for pg,action in zip(pages,buttons):
        if action:q["功能需求"].append(dict(名称=action[0],类型="页面控件",**item(pg["窗口"],"按钮."+action[0],"执行宏")))
    q["功能需求"].extend([
        dict(名称="配方预览与应用",类型="控件组合",组成=[
            item(names[4],f"配方选择.{recipe}.预览记录","执行宏"),*[item(names[4],f"配方预览.{recipe}.Z{i}","数显") for i in ids],item(names[4],f"配方应用.{recipe}.应用配方","执行宏")]),
        dict(名称="报警监看与确认",类型="控件组合",组成=[item(names[5],"报警状态.一区高温","指示灯"),item(names[5],"报警确认.全部","执行宏"),item(names[5],"事件列表.全部","事件列表")]),
        dict(名称="温度实时趋势",类型="页面控件",**item(names[0],"一区温度曲线","趋势图"))])
    return q


def preview_order(q):
    """Opt in only to the demonstrated local controls and macro operations."""
    if q.get("项目名")!="六区工艺操作台" or q.get("母版")!="clean-lab":return None
    ref=order()
    def functions(p):
        # Appearance-only revisions retain the same simulation contract as the actual native order.
        return {k:([r for r in v if "文本" not in r] if k=="行" else v)
                for k,v in p.items() if k not in ("标题","控件调整","图元","样式","排版")}
    if ([functions(p) for p in q.get("页面",[])]!=[functions(p) for p in ref["页面"]] or q.get("通讯")!=[] or q.get("共用配置") or q.get("原生图库")
        or q.get("趋势")!=ref["趋势"]):return None
    if any(g["类型"]!="矩形" for p in q["页面"] for g in p.get("图元",[])):return None
    def group_semantics(rows):
        return [{k:v for k,v in r.items() if k not in ("表格样式","区域","顺序","列数","显示表头")} for r in rows]
    if group_semantics(q.get("功能需求",[]))!=group_semantics(ref["功能需求"]):return None
    if [p.get("名称") for p in q["点位"]]!=[p["名称"] for p in ref["点位"]] or any(
            p.get("设备")!="Local HMI" or p.get("类型")!=r["类型"] for p,r in zip(q["点位"],ref["点位"])):return None
    if len(q["配方"])!=1 or {k:v for k,v in q["配方"][0].items() if k!="记录"}!={k:v for k,v in ref["配方"][0].items() if k!="记录"}:return None
    if len(q["报警"])!=1 or q["报警"][0].get("名称")!="一区高温":return None
    if [m.get("名称") for m in q["宏"]]!=[m["名称"] for m in ref["宏"]] or any("条件" in m for m in q["宏"]):return None
    return {k:q[k] for k in ("点位","宏","配方","报警","趋势")}
