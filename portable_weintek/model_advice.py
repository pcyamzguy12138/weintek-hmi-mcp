# Source: pcyamzguy12138/weintek-hmi-mcp
"""Explain the selected native profile against actual requirements and source rows."""
from collections import Counter
import json
from pathlib import Path
import re
if __package__:from . import engine,order_coverage as oc
else:import engine,order_coverage as oc

DIRECT,COMBO,MANUAL,FIX,WAIT=oc.DIRECT,oc.COMPOSED,"需在 EBPro 核实或手工配置","需补充或修正输入","待判定"
TABLES={"页面":("页面定义","窗口"),"点位":("工程点表","名称"),"通讯":("通讯设备","设备名"),
        "配方":("配方定义","表名"),"宏":("宏定义","名称"),"报警":("报警定义","名称"),"趋势":("趋势采样","名称")}


def table_rows(doc):
    return {k:[(i,r) for i,r in enumerate(rows,2) if isinstance(r,dict)] for k,rows in doc.items() if isinstance(rows,list)}


def source(path,q,original,rows,nav):
    parts=path.strip("/").split("/");section=parts[0];sheet=None;line=None;generated=False;lookup={}
    original_path=path
    if section in TABLES and len(parts)>1 and parts[1].isdigit():
        n=int(parts[1]);items=q.get(section,[])
        if n<len(items) and isinstance(items[n],dict):
            namefield=TABLES[section][1];name=items[n].get(namefield)
            raw=original.get(section,[])
            index=next((i for i,v in enumerate(raw) if isinstance(v,dict) and v.get(namefield)==name),None)
            if index is None and section=="页面" and nav:
                names=[r["page"] for r in nav.get("groups",[]) if name in (r["directory"],r["menu"])]
                index=next((i for i,v in enumerate(raw) if v.get(namefield) in names),None)
                generated=True
            if index is not None:
                sheet=TABLES[section][0];lookup={namefield:raw[index][namefield]}
                original_path="/"+"/".join([section,str(index),*parts[2:]])
                if section=="页面" and len(parts)>=4 and parts[2] in ("行","按钮") and parts[3].isdigit():
                    j=int(parts[3]);sub=parts[2]
                    if not generated and j<len(raw[index].get(sub,[])):
                        sheet="页面控件" if sub=="行" else "导航按钮";lookup={"窗口":name,("行号" if sub=="行" else "序号"):str(j+1)}
                    else:generated=True;original_path=f"/页面/{index}"
                elif generated:original_path=f"/页面/{index}"
            else:generated=True
    elif section=="功能需求" and len(parts)>1 and parts[1].isdigit():
        i=int(parts[1])
        if i>=len(original.get(section,[])) and i<len(q.get(section,[])):
            win=q[section][i].get("窗口");found=next((j for j,v in enumerate(original.get("页面",[])) if v.get("窗口")==win),None)
            if found is not None:sheet,lookup,original_path,generated="页面定义",{"窗口":win},f"/页面/{found}",True
    for n,row in rows.get(sheet,[]):
        if lookup and all(str(row.get(k,""))==str(v) for k,v in lookup.items()):line=n;break
    if line is None:
        keys=tuple(int(t) if t.isdigit() else t for t in original_path.strip("/").split("/"))
        paths=rows.get("_paths",{})
        while keys:
            if keys in paths:sheet,line=paths[keys];break
            keys=keys[:-1]
    loc=dict(path=original_path)
    if line is not None:loc.update(sheet=sheet,row=line)
    if generated:loc["generated"]=True
    return loc


def assess(q,original,rows,info,nav=None,missing=()):
    def shaped(obj):
        if not isinstance(obj,dict):return {}
        return {k:(v if isinstance(v,list) else []) if k in {*TABLES,"功能需求"} else v for k,v in obj.items()}
    q=shaped(q);original=shaped(original)
    p=engine.profiles().get(q.get("母版"));model=q.get("机型")
    mismatch=bool(p and model is not None and model!={"底板文件":p["baseFile"],"像素宽":p["canvas"][0],"像素高":p["canvas"][1]})
    entries={};net={};bad_devices=set();accepted=[]
    def put(path,name,status,why,**context):
        entries[path]=dict(path=path,name=name,status=status,reason=why,source=source(path,q,original,rows,nav),**context)
    for r in info.get("items",[]):
        st={oc.NO:MANUAL,None:WAIT}.get(r.get("classification"),r.get("classification"))
        put(r["path"],r["name"],st,r["reason"],controls=r.get("controls",[]),points=r.get("points",[]))
    for i,row in enumerate(q.get("通讯",[])):
        if not isinstance(row,dict):continue
        path=f"/通讯/{i}";name=row.get("设备名","");driver=row.get("驱动","")
        try:
            net=engine.modbus.devices([*accepted,row]);accepted.append(row)
            if entries.get(path,{}).get("status") in (None,WAIT):
                put(path,name,DIRECT,"本行驱动和通讯参数可生成；整机仍需通过覆盖检查。",driver=driver)
        except (ValueError,KeyError,TypeError) as exc:
            bad_devices.add(name)
            manual=bool(driver and driver!="MODBUS TCP/IP")
            put(path,name,MANUAL if manual else FIX,
                f"公共母版没有 {driver} 的原生驱动写入器；在 EBPro 确认机型支持并配置该驱动。" if manual else str(exc),driver=driver)
    pts={};slots={}
    for i,pt in enumerate(q.get("点位",[])):
        if not isinstance(pt,dict):continue
        path=f"/点位/{i}";name=pt.get("名称","");device=pt.get("设备")
        if device in bad_devices:put(path,name,WAIT,"先处理所引用设备的通讯配置。",device=device);continue
        try:
            pts[name]=engine.typed_controls.point(pt,net)
            bind=pts[name];occupied=[(bind["device"],bind["area"],bind["address"]+i) for i in range(bind.get("span",1))]
            conflicts={slots[s] for s in occupied if s in slots}
            if conflicts:
                for other,other_name in conflicts|{(path,name)}:
                    put(other,other_name,FIX,"点位占用范围与其他声明重叠；请核对设备、起始地址及占用字数。")
            elif entries.get(path,{}).get("status") in (None,WAIT):
                put(path,name,DIRECT,"本行地址和数据类型已匹配；整机仍需核对地址冲突和用途。",device=device)
            for s in occupied:slots.setdefault(s,(path,name))
        except (ValueError,KeyError,TypeError) as exc:put(path,name,FIX,str(exc),device=device)
    for i,pg in enumerate(q.get("页面",[])):
        if not isinstance(pg,dict):continue
        for j,r in enumerate(pg["行"] if isinstance(pg.get("行"),list) else []):
            if not isinstance(r,dict) or "控件" not in r:continue
            kind=r["控件"];path=f"/页面/{i}/行/{j}";name=r.get("标识") or kind;pt=r.get("点位")
            if not p:continue
            if p["id"]!="clean-lab" and kind in ("字符输入","字符显示","字状态指示灯","多态开关"):
                put(path,name,MANUAL,f"{p['id']} 未适配此原生控件；请选择已适配的控件，或在 EBPro 中配置。",page=pg.get("窗口"),point=pt)
            elif pt not in pts:
                put(path,name,FIX if not any(isinstance(e,dict) and e.get("名称")==pt for e in q.get("点位",[])) else WAIT,
                    "先补齐或修正引用点位及其通讯，再判断这个控件。",page=pg.get("窗口"),point=pt)
            elif kind not in ("字状态指示灯","多态开关"):
                try:
                    engine.typed_controls.validate_kind(pts[pt],kind)
                    if entries.get(path,{}).get("status") in (None,WAIT):
                        put(path,name,DIRECT,"目标点位类型及读写权限适配该控件；不代表整页可生成。",page=pg.get("窗口"),point=pt)
                except (ValueError,TypeError) as exc:
                    known=kind in {*engine.typed_controls.BIT_ACTIONS,"数显","数值输入","字符显示","字符输入","指示灯"}
                    put(path,name,FIX if known else MANUAL,str(exc),page=pg.get("窗口"),point=pt)
    for i,m in enumerate(missing):
        pi=next((j for j,pt in enumerate(q.get("点位",[])) if pt.get("名称")==m["point"]),None)
        wi=next((j for j,pg in enumerate(q.get("页面",[])) if pg.get("窗口")==m["window"]),None)
        path=f"/点位/{pi}" if pi is not None else f"/页面/{wi}" if wi is not None else "/功能需求"
        put(path+f"/缺项/{i}",m["point"],FIX,m["reason"],page=m["window"],role=m["role"])
        entries[path+f"/缺项/{i}"]["source"]=source(path,q,original,rows,nav)
    if not p or mismatch:
        for e in entries.values():
            if e["status"] in (DIRECT,COMBO):e.update(status=WAIT,reason="先确认目标机型与已登记母版。")
        put("/机型" if mismatch or model else "/母版",str(model or q.get("母版")),MANUAL,"型号、分辨率或底板未匹配。选择已登记母版或在 EBPro 中手工核实，不会自动套用相近机型。")
    if nav and nav.get("unreachable"):
        for name in nav["unreachable"]:
            i=next(i for i,pg in enumerate(q["页面"]) if pg["窗口"]==name)
            put(f"/页面/{i}/可达性",name,FIX,"首页无法到达此页；在导航按钮中增加入口。")
    return dict(profile=q.get("母版"),model=model,canvas=p["canvas"] if p else None,baseFile=p["baseFile"] if p else None,
                devices=[dict(name=d.get("设备名"),driver=d.get("驱动")) for d in q.get("通讯",[]) if isinstance(d,dict)],
                verdicts=dict(Counter(r["status"] for r in entries.values())),items=list(entries.values()),
                blockers=info.get("blockers",[]),fieldVerified=False)


def invalid(message):
    m=re.search(r"([^\s:：]+)[:：](\d+)",message);loc=dict(sheet=m[1],row=int(m[2])) if m else {}
    return dict(profile=None,verdicts={FIX:1},items=[dict(name="输入表",status=FIX,reason=message,source=loc)],blockers=[message],fieldVerified=False)


def save(result,folder):
    folder=Path(folder);data=folder/"机型能力.json";md=folder/"机型能力.md"
    data.write_text(json.dumps(result,ensure_ascii=False,indent=2),"utf8")
    def esc(v):return str(v).replace("|","\\|").replace("\n"," ")
    lines=["# 机型能力核对","",f"母版：{result.get('profile')}；底板：{result.get('baseFile') or '未确认'}。手工项不是厂家兼容性承诺。"]
    if result.get("blockers"):lines+=["","整单阻断："+"；".join(map(esc,result["blockers"]))]
    lines+=["","| 输入位置 | 需求 | 判定 | 原因 / 下一步 |","|---|---|---|---|"]
    for e in result["items"]:
        loc=e["source"];where=(f'{loc["sheet"]}:{loc["row"]}' if "row" in loc else loc.get("path","工作簿"))
        lines.append("| "+" | ".join(map(esc,(where,e["name"],e["status"],e["reason"])))+" |")
    md.write_text("\n".join(lines)+"\n","utf8");return dict(json=str(data),markdown=str(md))
