# Source: pcyamzguy12138/weintek-hmi-mcp
"""Lower named points, manual actions and recipe workflows to EBPro macros."""
import re


def exact(obj, *names):
    if not isinstance(obj,dict) or set(obj)!=set(names):
        raise ValueError("需要字段："+"/".join(names))


def label(s,n=32):
    if not isinstance(s,str) or not s.strip() or not s.isprintable() or len(s)>n:
        raise ValueError("无效名称或文本")
    return s


def word(points,name,write=False):
    p=points.get(name) if isinstance(name,str) else None
    if not p or p["dataType"]!="UINT16" or write and p["access"]!="读写":
        raise ValueError("需要已声明的"+("可写" if write else "")+" UINT16 点位："+str(name))
    return p


def macro_operand(points,name,write=False):
    p=points.get(name) if isinstance(name,str) else None
    if p and p["device"]=="Local HMI" and p["area"]=="LB" and p["dataType"]=="BOOL":
        if write and p["access"]!="读写":raise ValueError("本机位不可写："+name)
        return p
    return word(points,name,write)


def io(p):
    return f'"{p["device"]}", {p["area"]}, {p["address"]}, 1'


def lw(addr,lo=0,hi=65535):
    return dict(device="Local HMI",area="LW",address=addr,dataType="UINT16",access="读写",limits=[lo,hi])


def in_range(v,p):
    a,b=p["limits"]
    return f"({v} >= {a} and {v} <= {b})"


class Operations:
    def __init__(self,q,points,tables):
        self.used=set()
        self.macros=[]
        self.named={}
        self.alarms={}
        self.recipes={}
        self.attached=set()
        occupied={p["address"]+i for p in points.values() if p["device"]=="Local HMI" and p["area"]=="LW" for i in range(p.get("span",1))}
        scratch=iter(n for n in range(7999,99,-1) if n not in occupied)
        def allocate():
            adr=next(scratch,None)
            if adr is None:raise ValueError("屏内配方暂存空间不足")
            return adr
        if len(q["宏"])>32 or len(q["报警"])>8:raise ValueError("公共模板最多 32 个按钮宏、8 条报警")
        for a in q["报警"]:
            exact(a,"名称","点位","条件","阈值","等级","文本")
            name=label(a["名称"]);pt=word(points,a["点位"]);message=label(a["文本"],32)
            if (name in self.alarms or "%" in message or a["条件"] not in (">","<","==") or type(a["阈值"])!=int
                    or not 0<=a["阈值"]<=65535 or a["等级"] not in ("低","中","高","紧急")):
                raise ValueError("报警名称、文案、阈值、比较符或等级无效："+name)
            self.used.add(a["点位"])
            self.alarms[name]=dict(name=name,message=message,device=pt["device"],area=pt["area"],address=pt["address"],
                condition=a["条件"],threshold=a["阈值"],level=("低","中","高","紧急").index(a["等级"]),category=len(self.alarms))
        for m in q["宏"]:
            exact(m,"名称","动作",*(("条件",) if "条件" in m else ()));name=label(m["名称"]);actions=m["动作"]
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}",name) or name.lower().startswith("recipeui") or name.lower() in (x.lower() for x in self.named):
                raise ValueError("宏名须为唯一英文标识，RecipeUI 前缀留给配方")
            if not isinstance(actions,list) or not 1<=len(actions)<=32:raise ValueError("按钮宏需要 1~32 个动作")
            decl=[];reads=[];writes=[];guards=[];targets=set()
            if "条件" in m:
                guard=m["条件"];exact(guard,"点位","比较","值")
                src=word(points,guard["点位"]);cmp=guard["比较"];x=guard["值"]
                if cmp not in ("==","<>",">","<",">=","<=") or type(x)!=int or not 0<=x<=65535:
                    raise ValueError("宏条件须用 UINT16 点位与常数比较")
                self.used.add(guard["点位"]);decl.append("unsigned short gate = 0")
                reads.append(f"GetData(gate, {io(src)})");guards.append(f"(gate {cmp} {x})")
            for i,a in enumerate(actions):
                op=a.get("动作") if isinstance(a,dict) else None
                if op not in ("写常数","复制点位"):raise ValueError("支持写常数或复制点位")
                exact(a,"动作","目标点","值" if op=="写常数" else "来源点")
                k=a["目标点"];dst=macro_operand(points,k,True);self.used.add(k)
                if k in targets:raise ValueError("同一宏内重复目标点："+k)
                targets.add(k);v=f"v{i}";bit=dst["dataType"]=="BOOL"
                if op=="写常数":
                    x=a["值"]
                    low,high=(0,1) if bit else dst["limits"]
                    if type(x)!=int or not low<=x<=high:raise ValueError("常数超出目标限值："+k)
                    decl.append(f"bool {v} = "+("true" if x else "false") if bit else f"unsigned short {v} = {x}")
                else:
                    k=a["来源点"];src=macro_operand(points,k);self.used.add(k)
                    if src["dataType"]!=dst["dataType"]:raise ValueError("复制点位不能混用字与位")
                    decl.append(("bool " if bit else "unsigned short ")+v);reads.append(f"GetData({v}, {io(src)})")
                    if not bit:guards.append(in_range(v,dst))
                writes.append(f"SetData({v}, {io(dst)})")
            self.named[name]=self.add(name,decl+reads+(["if "+" and ".join(guards)+" then",*writes,"end if"] if guards else writes))
        for ti,(spec,(name,fields,rows)) in enumerate(zip(q["配方"],tables,strict=True),1):
            if "应用映射" not in spec:
                if "PLC回执" in spec:raise ValueError("PLC 回执需要应用映射")
                continue
            maps=spec["应用映射"]
            if not isinstance(maps,list) or not 1<=len(maps)<=8:raise ValueError("配方需要 1~8 个字段映射")
            candidate,selected=allocate(),allocate()
            mapped={};targets=set()
            for m in maps:
                exact(m,"字段","目标点");f=m["字段"];key=m["目标点"];dst=word(points,key,True)
                if f not in fields or f in mapped or key in targets:raise ValueError("配方映射字段或目标重复、或字段不存在")
                if any(not dst["limits"][0]<=r[f]<=dst["limits"][1] for r in rows):raise ValueError("配方初值超出目标限值："+key)
                mapped[f]=(allocate(),dst,key);targets.add(key);self.used.add(key)
            count=len(rows)
            prefix=["unsigned short choice = 0","unsigned short shown = 0"]
            vals=[f"unsigned short v{i} = 0" for i in range(len(mapped))]
            readchoice=f"GetData(choice, {io(lw(candidate))})"
            preview=prefix+["short idx = 0","bool ok = true",*vals,readchoice,
                f"SetData(shown, {io(lw(selected))})",f"if choice >= 1 and choice <= {count} then","idx = choice - 1"]
            apply=prefix+vals+[readchoice,f"GetData(shown, {io(lw(selected))})",
                f"if shown == choice and choice >= 1 and choice <= {count} then"]
            writes=[];guards=[];stage=[]
            for i,(f,(addr,dst,_)) in enumerate(mapped.items()):
                v=f"v{i}"
                preview+=["if ok then",f'ok = RecipeGetData({v}, "{name}.{f}", idx)',"end if"]
                stage.append(f"SetData({v}, {io(lw(addr))})")
                apply.append(f"GetData({v}, {io(lw(addr))})")
                guards.append(in_range(v,dst));writes.append(f"SetData({v}, {io(dst)})")
            preview+=["if ok then",*stage,f"SetData(choice, {io(lw(selected))})","end if","end if"]
            handshake={}
            if "PLC回执" in spec:
                proto=spec["PLC回执"];exact(proto,"请求序号","应答序号","结果码","成功码","部分失败码")
                request,ack,result=(word(points,proto[k],k=="请求序号") for k in ("请求序号","应答序号","结果码"))
                success,partial=proto["成功码"],proto["部分失败码"]
                if (len({proto[k] for k in ("请求序号","应答序号","结果码")})!=3 or
                    any(proto[k] in targets for k in ("请求序号","应答序号","结果码")) or
                    request["device"]=="Local HMI" or any(pt["device"]!=request["device"] for pt in (ack,result)) or
                    any(pt["device"]!=request["device"] for _,pt,_ in mapped.values()) or
                    request["limits"][0]>1 or request["limits"][1]!=65535 or
                    type(success)!=int or type(partial)!=int or not 0<=success<=65535 or not 0<=partial<=65535 or success==partial):
                    raise ValueError("回执与所有映射目标须在同一台 PLC，三个序号/结果点独立，请求须覆盖 1..65535，结果码不能相同")
                self.used.update(proto[k] for k in ("请求序号","应答序号","结果码"))
                pending,state=allocate(),allocate()
                decls=["unsigned short seq = 0","unsigned short lastAck = 0","unsigned short phase = 0"]
                apply[1:1]=decls
                apply+=["if "+" and ".join(guards)+" then",f"GetData(seq, {io(request)})",f"GetData(lastAck, {io(ack)})",
                        "if seq == lastAck then","if seq == 65535 then","seq = 1","else","seq = seq + 1","end if","phase = 1",
                        f"SetData(phase, {io(lw(state))})",f"SetData(seq, {io(lw(pending))})",*writes,
                        f"SetData(seq, {io(request)})","end if","end if","end if"]
                poll=decls+["unsigned short code = 0",f"GetData(seq, {io(lw(pending))})","if seq <> 0 then",
                    f"GetData(lastAck, {io(ack)})","if lastAck == seq then",f"GetData(code, {io(result)})",
                    f"if code == {success} then","phase = 2",f"else if code == {partial} then","phase = 4",
                    "else","phase = 3","end if",f"SetData(phase, {io(lw(state))})","end if","end if"]
                handshake=dict(state=state,poll=self.add(f"RecipeUI{ti}Receipt",poll))
            else:
                bar=q.get("顶部状态栏")
                if isinstance(bar,dict) and bar.get("配方表")==name:
                    applied=allocate();handshake["applied"]=applied
                    writes.append(f"SetData(choice, {io(lw(applied))})")
                apply+=["if "+" and ".join(guards)+" then",*writes,"end if","end if"]
            self.recipes[name]=dict(choice=candidate,shown=selected,count=count,fields=mapped,**handshake,
                preview=self.add(f"RecipeUI{ti}Preview",preview),apply=self.add(f"RecipeUI{ti}Apply",apply))

    def add(self,name,lines):
        ix=len(self.macros)
        self.macros.append(dict(name=name,id=ix,body="\n".join(["macro_command main()",*lines,"end macro_command"])))
        return ix

    def row(self,r,y):
        def rect(x,z):return [x,y,z,y+58]
        def tx(t,x=90,z=1120):return dict(kind="文本",rect=rect(x,z),text=t)
        def key(t,ix,x=1170,z=1560):return dict(kind="执行宏",text=t,macro=ix,rect=rect(x,z))
        def numeric(pt,kind,point,x=1170,z=1560):return dict(kind=kind,text="",rect=rect(x,z),point=point,**pt)
        if not isinstance(r,dict):return None
        if "报警确认" in r:
            exact(r,"报警确认")
            if not self.alarms or r["报警确认"]!="全部":raise ValueError("报警确认使用：全部，并须先声明报警")
            if not hasattr(self,"ack_macro"):
                self.ack_macro=self.add("RecipeUIAckEvents",["bool ack = true",'SetData(ack, "Local HMI", LB, 9042, 1)'])
            return [tx("当前未确认报警"),key("确认全部报警",self.ack_macro)]
        if "报警状态" in r:
            exact(r,"报警状态");a=self.alarms.get(r["报警状态"])
            if not a:raise ValueError("引用了未知报警")
            self.attached.add(("alarm",a["name"]))
            return [tx(a["message"]),dict(kind="指示灯",rect=rect(1170,1560),text="",point=a["name"],device="Local HMI",
                    area="LB",address=12400+a["category"],dataType="BOOL",access="只读",alarm=True)]
        modes=[k for k in ("配方选择","配方预览","配方应用","配方回执") if k in r]
        if not modes:return None
        mode,=modes;name=r[mode];p=self.recipes.get(name)
        if not p:raise ValueError("该配方未声明应用映射："+str(name))
        if mode=="配方预览":
            exact(r,mode,"字段","标签");f=r["字段"]
            if f not in p["fields"]:raise ValueError("预览字段不在应用映射中")
            self.attached.add((mode,name,f));addr=p["fields"][f][0]
            return [tx(label(r["标签"],28)),numeric(lw(addr),"数显",name+"."+f)]
        exact(r,mode);self.attached.add((mode,name))
        if mode=="配方回执":
            if "poll" not in p:raise ValueError("配方未声明 PLC回执")
            return [tx("0未请求  1待回执  2成功  3拒绝  4部分失败",90,960),
                    numeric(lw(p["state"]),"数显",name+".回执",980,1120),key("读取回执",p["poll"])]
        if mode=="配方应用":
            return [tx("已预览记录号",90,640),numeric(lw(p["shown"]),"数显",name+".已预览",650,950),key("应用配方",p["apply"])]
        return [tx("选择记录号",90,640),numeric(lw(p["choice"],1,p["count"]),"数值输入",name+".选择",650,950),key("预览记录",p["preview"])]

    def finish(self):
        required={("alarm",k) for k in self.alarms}|{("macro",k) for k in self.named}
        for name,p in self.recipes.items():
            required.update({("配方选择",name),("配方应用",name),*(("配方预览",name,f) for f in p["fields"])})
            if "poll" in p:required.add(("配方回执",name))
        if required-self.attached:raise ValueError("缺少操作控件或映射字段预览："+str(sorted(required-self.attached)))
