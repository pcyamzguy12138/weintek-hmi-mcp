# Source: pcyamzguy12138/weintek-hmi-mcp
"""Per-order coverage; planned bindings and authenticated CMTP records are separate evidence."""
import copy
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

if __package__:from . import engine,operations
else:import engine,operations

DIRECT,COMPOSED,NO="可直接生成","需组合实现","暂不支持"
INTENTS="功能需求"
SECTIONS={"点位":"名称","通讯":"设备名","配方":"表名","宏":"名称","报警":"名称","趋势":"名称","地址标签":"名称","原生图库":"名称"}
ERRORS=(ValueError,KeyError,TypeError,AttributeError,IndexError)


def expand(q):
    """Lower a named direct-selection requirement without changing existing controls or navigation."""
    specs=q.get(INTENTS)
    if not isinstance(specs,list) or not any(isinstance(r,dict) and r.get("类型")=="模式直选" for r in specs):return q,{}
    q=copy.deepcopy(q);failures={}
    for i,r in enumerate(specs):
        if not isinstance(r,dict) or r.get("类型")!="模式直选":continue
        try:
            if set(r)!={"名称","类型","窗口","点位","状态表"}:raise ValueError("模式直选需要名称、窗口、点位和状态表")
            title=engine.text(r["名称"],32);point=r["点位"];states=r["状态表"]
            if not isinstance(states,list) or not all(isinstance(s,dict) and set(s)=={"值","文案"} and type(s["值"])==int for s in states) or [s["值"] for s in states]!=[0,1,2]:
                raise ValueError("可自动组装的原生回显目前只支持值 0、1、2")
            labels=[engine.text(s["文案"],9) for s in states]
            if len(set(labels))!=3:raise ValueError("三个按钮的文案不能重复")
            bp=engine.profiles().get(q["母版"],{});pg=next((p for p in q["页面"] if p["窗口"]==r["窗口"]),None)
            pt=next((p for p in q["点位"] if p["名称"]==point),None)
            if not pg or not pt or bp.get("id")!="clean-lab":raise ValueError("需要 clean-lab、已声明的窗口和本机 LW 点位")
            binding=engine.typed_controls.point(pt,engine.modbus.devices(q["通讯"]))
            if (binding["device"],binding["area"],binding["dataType"],binding["access"])!=("Local HMI","LW","UINT16","读写") or binding.get("decimals") or "engineering" in binding or not binding["limits"][0]<=0<=2<=binding["limits"][1]:
                raise ValueError("需要允许写 0～2 的本机未缩放 UINT16 点位")
            key=hashlib.sha256(json.dumps([r["窗口"],point],ensure_ascii=False).encode()).hexdigest()[:10]
            buttons=copy.deepcopy(pg["按钮"]) if "按钮" in pg else engine.default_buttons(q,pg["窗口"],bp)
            macros={m["名称"]:m for m in q["宏"]};append=[]
            for s in states:
                action=[dict(动作="写常数",目标点=point,值=s["值"])]
                hits=[b for b in buttons if b["名称"]==s["文案"]]
                if hits:
                    m=macros.get(hits[0].get("执行宏"),{})
                    if len(hits)!=1 or m.get("动作")!=action or "条件" in m:raise ValueError("同名按钮不是要求的无条件写值："+s["文案"])
                else:
                    name=f'Mode{key}S{s["值"]}';m=dict(名称=name,动作=action)
                    if name in macros and macros[name]!=m:raise ValueError("已存在不同定义的宏："+name)
                    if name not in macros:append.append(m)
                    buttons.append(dict(名称=s["文案"],执行宏=name))
            lamp=any(x.get("控件")=="字状态指示灯" and x.get("点位")==point and x.get("状态表")==states for p in q["页面"] for x in p["行"])
            if len(buttons)>bp["maxButtons"]:raise ValueError("页面导航和模式按钮超过母版按钮容量；请指定其他窗口")
            if not lamp and len(pg["行"])>=bp["maxRows"]:raise ValueError("当前页没有回显位置；请调整页面或声明可复用的状态灯")
            if len(q["宏"])+len(append)>32:raise ValueError("新增动作会超过母版宏容量")
            if buttons!=pg.get("按钮"):pg["按钮"]=buttons
            q["宏"].extend(append)
            if not lamp:pg["行"].append(dict(控件="字状态指示灯",标识=title+".回显",点位=point,标签=title,状态表=copy.deepcopy(states)))
        except ERRORS as exc:failures[f"/{INTENTS}/{i}"]=str(exc)
    return q,failures


def business(q,model,ops):
    """Check concrete contracts, not keywords in a human label."""
    all_objs={(p["title"],o["key"]):o for p in model for o in p["objects"]}
    requests=q.get(INTENTS,[])
    if not isinstance(requests,list) or len(requests)>512:
        return [(INTENTS,NO,"功能需求需要不超过 512 项的数组",[])]
    names=Counter(r.get("名称") for r in requests if isinstance(r,dict) and isinstance(r.get("名称"),str))
    result=[]
    for i,r in enumerate(requests):
        name=str(r.get("名称",i+1)) if isinstance(r,dict) else str(r)
        try:
            if not isinstance(r,dict) or not isinstance(r.get("名称"),str) or not r["名称"].strip() or names[name]!=1:
                raise ValueError("需要唯一的功能名称和明确类型")
            kind=r.get("类型")
            if i in ops.group_errors:raise ValueError(ops.group_errors[i])
            if i in ops.groups:
                recipe,links=ops.groups[i];keys=[(r["窗口"],key) for key,_,_,_,_ in links]
                if any(all_objs[k]["kind"]!=ln[1] or all_objs[k].get("point")!=ln[2] for k,ln in zip(keys,links)):
                    raise ValueError("生成的控件与功能绑定不符")
                result.append((name,COMPOSED,f"{recipe}：{len(set(v[3] for v in links))} 项，按声明顺序和列数排布",keys))
            elif kind in ("页面控件","控件组合"):
                fields={"名称","类型","窗口","控件","控件类型"} if kind=="页面控件" else {"名称","类型","组成"}
                if set(r)!=fields:raise ValueError("请明确填写窗口、控件标识和控件类型，组合使用组成列表")
                refs=[{k:r[k] for k in ("窗口","控件","控件类型")}] if kind=="页面控件" else r["组成"]
                if not isinstance(refs,list) or not (1 if kind=="页面控件" else 2)<=len(refs)<=128:raise ValueError("无效的组成数量")
                keys=[]
                for x in refs:
                    if not isinstance(x,dict) or set(x)!={"窗口","控件","控件类型"}:raise ValueError("无效的控件引用")
                    key=(x["窗口"],x["控件"]);o=all_objs.get(key)
                    if not o or o["kind"]!=x["控件类型"] or o.get("reviewOnly") or key in keys:raise ValueError("引用不存在、类型不符、仅能预览或重复："+str(key))
                    keys.append(key)
                combo=kind=="控件组合" or any(all_objs[k]["kind"]=="执行宏" for k in keys)
                result.append((name,COMPOSED if combo else DIRECT,"按明确列出的原生对象与绑定核对",keys))
            elif kind=="模式直选":
                if set(r)!={"名称","类型","窗口","点位","状态表"}:raise ValueError("模式直选需要窗口、点位和状态表")
                states=r["状态表"];point=r["点位"];page=r["窗口"]
                if (not isinstance(states,list) or not 2<=len(states)<=256 or any(not isinstance(s,dict) or set(s)!={"值","文案"} or
                        type(s["值"])!=int or not isinstance(s["文案"],str) for s in states) or
                        len({s["值"] for s in states})!=len(states) or len({s["文案"] for s in states})!=len(states)):
                    raise ValueError("状态表须逐行填写不重复的值和文案")
                macros={m["名称"]:m for m in q["宏"]};keys=[]
                for s in states:
                    matches=[]
                    for k,o in all_objs.items():
                        if k[0]!=page or o["kind"]!="执行宏" or o["text"]!=s["文案"]:continue
                        m=macros.get(ops.macros[o["macro"]]["name"],{})
                        if m.get("动作")==[{"动作":"写常数","目标点":point,"值":s["值"]}] and "条件" not in m:matches.append(k)
                    if len(matches)!=1:raise ValueError(f'{page} 缺少唯一的「{s["文案"]}」按钮，须无条件向 {point} 直接写 {s["值"]}')
                    keys+=matches
                feedback=[k for k,o in all_objs.items() if o.get("point")==point and o.get("nativeWordLamp") and
                          [(s["value"],s["caption"]) for s in o["states"]]==[(s["值"],s["文案"]) for s in states]]
                if not feedback:raise ValueError("缺少同点位、相同值与文案的原生状态回显")
                result.append((name,COMPOSED,"每个按钮写一个指定值，状态灯独立回读同一点位",keys+feedback))
            else:raise ValueError("没有此类型的生成规则："+str(kind or "未指定类型"))
        except ERRORS as exc:result.append((name,NO,str(exc),[]))
    return result


def describe(q,model,ops,*,issues=(),invalid=None):
    invalid=invalid or {};byorigin=defaultdict(list);refs=defaultdict(list);byname=defaultdict(list);context={}
    points={p["名称"]:p for p in q["点位"]}
    coords={(p["title"],o["key"]):(p,o) for p in model for o in p["objects"]}
    for key,(pg,o) in coords.items():
        byorigin[o["origin"]].append(key)
        if o.get("point") in points:refs[o["point"]].append(key)
        if o.get("writePoint") in points:refs[o["writePoint"]].append(key)
        gate=o.get("condition",{})
        if gate:refs[gate["point"]].append(key)
        if o.get("macro") is not None:
            macro=ops.macros[o["macro"]];byname[macro["name"]].append(key)
            context[key]=macro
    net=engine.modbus.devices(q["通讯"])
    bindings={n:engine.typed_controls.point(p,net) for n,p in points.items()}
    for n,b in bindings.items():
        operand=operations.io(b)
        for k,m in context.items():
            if operand in m["body"]:refs[n].append(k)
    items=[]
    def add(path,label,status,why,keys=(),pointnames=()):
        keys=list(dict.fromkeys(keys));names=dict.fromkeys(pointnames)
        for k in keys:
            o=coords[k][1]
            for n in (o.get("point"),o.get("writePoint"),o.get("condition",{}).get("point")):
                if n in points:names[n]=None
            if k in context:
                for n,b in bindings.items():
                    if operations.io(b) in context[k]["body"]:names[n]=None
        if (path.startswith("/页面/") or path.startswith("/功能需求/")) and any(coords[k][1].get("reviewOnly") for k in keys) and status!=NO:status,why=NO,"包含只能在 HTML 中预览的控件"
        if path in invalid:label,status,why=invalid[path][0],NO,invalid[path][1];keys=[];names={}
        controls=[]
        for k in keys:
            pg,o=coords[k];target=dict(page=pg["title"],window=pg["id"],control=o["key"],kind=o["kind"])
            if k in context:target["macro"]=context[k]["name"]
            if "target" in o:target["targetWindow"]=o["target"]
            controls.append(target)
        items.append(dict(path=path,name=str(label),classification=status,reason=why,controls=controls,
            points=[dict(name=n,**{a:bindings[n][a] for a in ("device","area","address")}) for n in names if n in bindings]))
    for i,pg in enumerate(q["页面"]):
        page=pg["窗口"];pre=f"/页面/{i}";add(pre,page,DIRECT,"原生窗口",byorigin[pre+"/标题"])
        for j,r in enumerate(pg["行"]):
            ptr=pre+f"/行/{j}";keys=byorigin[ptr];combo=any(coords[k][1]["kind"]=="执行宏" for k in keys)
            label=r.get("标识") or r.get("标签") or r.get("点位") or next(iter(r.values()))
            add(ptr,label,COMPOSED if combo else DIRECT,"页面控件与原生宏配合" if combo else "按页面行生成原生控件",keys)
        for j,r in enumerate(pg.get("按钮",[])):
            path=pre+f"/按钮/{j}";m="执行宏" in r
            add(path,r["名称"],COMPOSED if m else DIRECT,"功能键调用具名宏" if m else "原生换页按钮",byorigin[path])
        if "按钮" not in pg:
            for k in byorigin[pre+"/窗口"]:add(pre+"/窗口/"+str(coords[k][1]["target"]),k[1],DIRECT,"自动导航", [k])
        for j,r in enumerate(pg.get("图元",[])):
            path=pre+f"/图元/{j}";add(path,r["名称"],DIRECT,"原生背景图元",byorigin[path])
        for j,r in enumerate(pg.get("控件条件",[])):add(pre+f"/控件条件/{j}",r["控件"],DIRECT,"按钮自身的原生条件属性",[(page,r["控件"])],[r["条件点"]])
        for k in pg.get("控件调整",{}):add(pre+"/控件调整/"+k,k,DIRECT,"具名控件的位置或样式",[(page,k)])
        for k in pg.get("局部调整",{}):add(pre+"/局部调整/"+k,k,DIRECT,"已合并到需求的具名控件变更",[(page,k)])
    for section,namefield in SECTIONS.items():
        for i,r in enumerate(q.get(section,[])):
            name=r[namefield];keys=[];names=[];combo=False
            if section=="点位":keys=refs[name];names=[name]
            elif section=="通讯":names=[n for n,b in bindings.items() if b["device"]==name]
            elif section=="宏":
                keys=byname[name];names=[n for n,b in bindings.items() if operations.io(b) in ops.macros[ops.named[name]]["body"]]
            elif section=="配方":
                prefix=f"RecipeUI{i+1}";keys=[k for k,m in context.items() if m["name"] in {prefix+s for s in ("Preview","Apply","Receipt")}]
                keys+=[k for k,(_,o) in coords.items() if o.get("point","").startswith(name+".")]
                names=[x["目标点"] for x in r.get("应用映射",[])];combo=bool(keys)
                names.extend(r["PLC回执"][s] for s in ("请求序号","应答序号","结果码") if "PLC回执" in r)
            elif section in ("报警","趋势"):
                names=[r["点位"]];keys=[k for k,(_,o) in coords.items() if o.get("trendName")==name or
                    (section=="报警" and (o.get("alarm") and o.get("point")==name or o["kind"]=="事件列表"))]
            elif section=="地址标签":names=[r["点位"]] if "点位" in r else []
            elif section=="原生图库":keys=[(t["窗口"],t["控件"]) for t in r["目标"]]
            add(f"/{section}/{i}",name,COMPOSED if combo else DIRECT,"配方表、映射和执行宏" if combo else section+"配置",keys,names)
    if "顶部状态栏" in q:add("/顶部状态栏","六页顶部状态栏",COMPOSED,"共用布局，关联已生效配方、报警及本机时钟",byorigin["/顶部状态栏"])
    for kind,rows in q.get("共用配置",{}).items():
        for j,r in enumerate(rows):
            if kind=="底层引用":add(f"/共用配置/{kind}/{j}",r["页面"],DIRECT,"引用原生共用窗口")
            else:add(f"/共用配置/{kind}/{j}",str(r),DIRECT,"原生开机宏")
    for j,(name,status,why,keys) in enumerate(business(q,model,ops)):
        add(f"/{INTENTS}/{j}",name,status,why,keys)
        if j in ops.groups:
            for c,(_,_,point,n,role) in zip(items[-1]["controls"],ops.groups[j][1]):
                c.update(point=point,itemId=n,role=role)
    return report(items,issues)


def report(items,issues=()):
    counts=Counter(i["classification"] for i in items)
    functions=Counter(i["classification"] for i in items if i["path"].startswith("/功能需求/"))
    return dict(schema="weintek-order-coverage/1",stage="需求核对",items=items,summary={k:counts[k] for k in (DIRECT,COMPOSED,NO)},
                functionSummary={k:functions[k] for k in (DIRECT,COMPOSED,NO)},
                blockers=list(issues),generatable=not issues and not counts[NO],fieldVerified=False)


def recover(raw,issues):
    """A diagnostic projection is never returned as an order and can never be built."""
    if __package__:from . import engineering_tables as nt,word_states
    else:import engineering_tables as nt,word_states
    q=copy.deepcopy(raw);bad={};extra=[]
    try:
        if q.get("schema") in nt.FORMATS:
            pageix={r["窗口"]:int(r["序号"])-1 for r in q[nt.PAGES]}
            for row in q[nt.ROWS]:
                kind=row["控件"]
                if kind not in nt.KINDS|nt.BUSINESS|{"文本","多态引用"}:
                    ptr=f'/页面/{pageix[row["窗口"]]}/行/{int(row["行号"])-1}'
                    bad[ptr]=(row.get("标识") or kind,"没有此类原生控件："+str(kind))
                    keep={k:row[k] for k in ("窗口","行号","标识") if k in row}
                    row.clear();row.update(keep,控件="文本",文本="诊断占位")
            q=nt.load(q)
        p=engine.profiles()[q["母版"]];net=engine.modbus.devices(q["通讯"])
        pts={r["名称"]:engine.typed_controls.point(r,net) for r in q["点位"]}
        allowed={"schema","母版","项目名",*engine.SECTIONS,"趋势","样式","机型","原生图库","地址标签","共用配置","顶部状态栏",INTENTS}
        for k in q.keys()-allowed:
            extra.append(("/"+k,k,"未知的需求分类"));q.pop(k)
        for i,pg in enumerate(q["页面"]):
            for j,row in enumerate(pg["行"]):
                ptr=f"/页面/{i}/行/{j}"
                try:
                    if "控件" in row:
                        if row["控件"] in word_states.KINDS:word_states.group({k:v for k,v in row.items() if k!="标识"},pts,171)
                        else:engine.typed_controls.validate_kind(pts[row["点位"]],row["控件"])
                    elif not row.keys()&(nt.BUSINESS|{"文本"}):raise ValueError("未识别的页面功能")
                except ERRORS as exc:
                    bad[ptr]=(str(row.get("标识") or row.get("控件") or row),str(exc))
                    pg["行"][j]={"文本":"诊断占位",**({"标识":row["标识"]} if "标识" in row else {})}
        model,_,_,ops=engine.plan(q,p,review_only=True,origins=True,diagnostic=True)
        out=describe(q,model,ops,issues=issues,invalid=bad)
        for path,name,why in extra:out["items"].append(dict(path=path,name=name,reason=why,classification=NO,controls=[],points=[]))
        return report(out["items"],issues)
    except ERRORS:
        # On a malformed cross-reference, don't mark unvalidated declarations as natively supported.
        rows=[]
        if isinstance(raw,dict):
            for k,ls in raw.items():
                if not isinstance(ls,list):continue
                for i,r in enumerate(ls):
                    name=next((str(r[f]) for f in ("名称","窗口","标识","点位","表名","控件") if isinstance(r,dict) and r.get(f)),str(i+1))
                    rows.append(dict(path=f"/{k}/{i}",name=name,classification=None,reason="整单输入有误，未判定",controls=[],points=[]))
        return report(rows,issues)


def reconcile(planned,asbuilt):
    """Only the handoff with a byte-identical reconstruction can certify these references."""
    if not planned["generatable"] or "trace" not in asbuilt:raise ValueError("没有完整需求或已认证的竣工追溯")
    source=asbuilt["source"];objects={(p["id"],o["key"]):(p,o) for p in source["pages"] for o in p["objects"]}
    trace={r["path"]:r["evidence"] for r in asbuilt["trace"]};macros={m["id"]:m for m in source["macros"]}
    out=copy.deepcopy(planned)
    for row in out["items"]:
        for ref in row["controls"]:
            p,o=objects[ref["window"],ref["control"]]
            if p["title"]!=ref["page"] or o["kind"]!=ref["kind"]:raise ValueError("成品控件不符："+row["path"])
            ref.update(rect=o["rect"],recordSha256=o["recordSha256"])
            for k in ("device","area","address","dataType","condition","target","writable"):
                if k in o:ref[k]=o[k]
            if "states" in o:ref["states"]=[{k:s[k] for k in ("value","caption") if k in s} for s in o["states"]]
            if "macro" in ref:
                m=macros[o["macroId"]]
                if ref["macro"]!=m["name"]:raise ValueError("成品宏绑定不符："+row["path"])
                ref["macroId"]=m["id"]
                ref["macroIO"]=[dict(operation=op,device=dev,area=area,address=int(addr)) for op,dev,area,addr in
                    re.findall(r'(GetData|SetData)\([^,\n]+, "([^"\n]+)", ([^,\n]+), (\d+), 1\)',m["body"])]
                simple=re.fullmatch(r'macro_command main\(\)\nunsigned short v0 = (\d+)\nSetData\(v0, "[^"\n]+", [^,\n]+, \d+, 1\)\nend macro_command',m["body"])
                if simple and len(ref["macroIO"])==1:ref["macroIO"][0]["constant"]=int(simple[1])
        if not row["controls"] and row["path"] not in trace:raise ValueError("成品缺少对应证据："+row["path"])
        if row["path"] in trace and not row["controls"]:row["projectEvidence"]=trace[row["path"]]
    out.update(stage="CMTP 已读回",sourceSha256=source["sourceSha256"],runtimePaired=bool(asbuilt.get("compile")))
    return out


def save(out,folder):
    folder=Path(folder);data=folder/"需求覆盖.json";md=folder/"需求覆盖.md"
    def esc(s):return str(s).replace("<","&lt;").replace(">","&gt;").replace("[","\\[").replace("|","\\|").replace("\n"," ").replace("\r"," ")
    lines=["# 工程需求覆盖", "",out["stage"]+"。按结构化需求逐项核对；不代表离线动作或现场验收。","",
           "全单明细（含点位、导航等）："+"；".join(f"{k}：{v}" for k,v in out["summary"].items())]
    if any(out["functionSummary"].values()):lines.append("工程师具名功能："+"；".join(f"{k}：{v}" for k,v in out["functionSummary"].items()))
    unresolved=sum(r["classification"] is None for r in out["items"])
    if unresolved:lines.append(f"另有 {unresolved} 项因输入有误未判定。")
    if out["blockers"]:lines+=["","不能生成整单："+"；".join(map(esc,out["blockers"]))]
    lines+=["","| 需求位置 | 功能 | 判定 | 实现或原因 | 页面 / 控件 | 点位 |","|---|---|---|---|---|---|"]
    for r in sorted(out["items"],key=lambda x:(not x["path"].startswith("/功能需求/"),x["classification"]!=NO)):
        def endpoint(c):
            label=f'{c["window"]} {c["page"]} / {c["control"]}'+(" → "+c["macro"] if "macro" in c else "")
            if "role" in c and "address" in c:label+=f'（{c["point"]}，{c["area"]}-{c["address"]}）'
            for op in c.get("macroIO",[]):
                if "constant" in op:label+=f'（{op["area"]}-{op["address"]} 写 {op["constant"]}）'
            return label
        controls="；".join(endpoint(c) for c in r["controls"])
        points="；".join(f'{p["name"]}（{p["device"]} {p["area"]}-{p["address"]}）' for p in r["points"])
        lines.append("| "+" | ".join(map(esc,(r["path"],r["name"],r["classification"] or "未判定",r["reason"],controls or ("工程级配置" if "projectEvidence" in r else ""),points)))+" |")
    md.write_text("\n".join(lines)+"\n","utf8");data.write_text(json.dumps(out,ensure_ascii=False,indent=2),"utf8")
    return dict(markdown=str(md),json=str(data),summary=out["summary"],functionSummary=out["functionSummary"])
