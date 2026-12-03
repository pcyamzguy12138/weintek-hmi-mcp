# Source: pcyamzguy12138/weintek-hmi-mcp
"""Engineer-declared word states: review geometry and commands, not a native writer."""
import re
import hashlib
import json
from collections import Counter
from pathlib import Path

if __package__:from . import engine
else:import engine

KINDS=("多态开关","字状态指示灯")
BLOCKER="该多态配置不能生成原生 CMTP：目前仅支持已适配底板、本机 LW、值 0/1/2 的纯文案只读字灯"


def group(row,points,y):
    kind=row["控件"]; switch=kind==KINDS[0]
    engine.keys(row,("点位","控件","状态表",*(("写点位","动作") if switch else ())),("标签","尺寸策略"))
    def endpoint(field):
        name=engine.text(row[field],32)
        if name not in points:raise ValueError("多态控件引用未声明的点位："+name)
        b=points[name]
        if b["dataType"]!="UINT16" or b["decimals"] or "engineering" in b:
            raise ValueError("多态控件仅支持未缩放、无小数的 UINT16 点位")
        return name,b
    name,read=endpoint("点位"); used={name}
    o=dict(kind=kind,text="",point=name,**read,reviewOnly=True,rect=[1170,y,1560,y+58])
    if switch:
        w,write=endpoint("写点位");used.add(w)
        if write["access"]!="读写" or row["动作"]!="按反馈循环":raise ValueError("多态开关需可写点位，动作须为 按反馈循环")
        o.update(writePoint=w,writeBinding=write,action="按反馈循环")
    states=row["状态表"]
    if not isinstance(states,list) or not 2<=len(states)<=256:raise ValueError("状态表需要 2~256 个按切换顺序排列的状态")
    seen=set();items=[];images=False
    for state in states:
        engine.keys(state,("值","文案"),("填色","图态"))
        value=state["值"];lo,hi=write["limits"] if switch else (0,65535)
        if type(value)!=int or not 0<=value<=65535 or value in seen or not lo<=value<=hi:
            raise ValueError("状态值须为不重复的 UINT16，且处于写点位允许的范围")
        seen.add(value);item=dict(value=value,caption=engine.text(state["文案"],96))
        if "填色" in state:
            if not re.fullmatch("#[0-9a-fA-F]{6}",str(state["填色"])):raise ValueError("填色须为 #RRGGBB")
            item["fill"]=state["填色"]
        if "图态" in state:
            if __package__:from . import art_order
            else:import art_order
            pic=state["图态"];art_order.raw_state(pic)
            item["picture"]=pic;images=True
        items.append(item)
    if "尺寸策略" in row and not images:raise ValueError("没有图态时不应设置尺寸策略")
    if images:
        o["pictureFit"]=row.get("尺寸策略","原尺寸")
        if o["pictureFit"] not in ("原尺寸","按控件矩形"):raise ValueError("未知图态尺寸策略")
    o["states"]=items
    return [dict(kind="文本",text=engine.text(row.get("标签",name),28),rect=[90,y,1120,y+58]),o],used


def check_images(model):
    encoded=0
    for page in model:
        for obj in page["objects"]:
            l,t,r,b=obj["rect"]
            for s in obj.get("states",[]):
                if "picture" not in s:continue
                pic=s["picture"];encoded+=sum(map(len,pic["数据块"]))
                if encoded>8*1024**2:raise ValueError("多态核对稿的封存图态总量超过 8 MiB（Base64）")
                if obj["pictureFit"]=="原尺寸" and pic["尺寸"]!=[r-l,b-t]:
                    raise ValueError("多态原图尺寸不等于控件矩形："+obj["key"])


def runtime_tables(runtime,pin,windows):
    if __package__:from . import runtime_records as rr
    else:import runtime_records as rr
    data,meta=rr.archive(runtime)
    if meta["runtimeSha256"]!=pin:raise ValueError("运行包指纹不符")
    devs,_=rr.devices(data)
    try:resources=rr.assets(data)
    except ValueError:resources=[]
    pages={}
    for p in rr.windows(data,devs,resources,windows):
        if p["id"] not in windows:continue
        if p["id"] in pages or p["issues"]:raise ValueError("窗口记录不唯一或解码不完整")
        pages[p["id"]]=p["controls"]
    return resources,pages


def settings_cache(path,pin,pair):
    with Path(path).open("rb") as stream:raw=stream.read(4*1024**2+1)
    if len(raw)>4*1024**2 or hashlib.sha256(raw).hexdigest()!=pin:raise ValueError("缓存属性回执指纹不符")
    cached=json.loads(raw)
    if (cached.get("schema")!="word-state-settings/1" or cached.get("ok") is not True or cached.get("inputsUnchanged") is not True
        or cached.get("sourceSha256")!=pair["sourceSha256"]):raise ValueError("缓存属性不是这份未改动的 CMTP 的成功结果")
    return cached


def read_table(a, *, context=None, evidence=None):
    if __package__:from . import runtime_records as rr
    else:import runtime_records as rr
    proof=("project","compile_receipt","settings_receipt","expected_settings_sha256")
    engine.keys(a,("mode","runtime","expected_runtime_sha256","window_id","rect"),(*proof,"language_slot","expected_states"))
    if 0<len(set(proof)&a.keys())<len(proof):raise ValueError("缓存属性须与 CMTP、编译配对回执、属性回执及其指纹一起提供")
    slot=a.get("language_slot")
    if "language_slot" in a and (type(slot)!=int or not 1<=slot<=24):raise ValueError("language_slot 从 1 起算")
    if "expected_states" in a:
        expected=a["expected_states"]
        if (not isinstance(expected,list) or not 1<=len(expected)<=256
            or any(not isinstance(s,dict) or set(s)!={"值","文案"} or type(s["值"])!=int or not 0<=s["值"]<=65535
                   or not isinstance(s["文案"],str) or len(s["文案"])>4096 for s in expected)
            or len({s["值"] for s in expected})!=len(expected)):raise ValueError("expected_states 需要不重复的 UINT16 值及文案")
    rect=a["rect"];wid=a["window_id"];pin=a["expected_runtime_sha256"]
    if (type(wid)!=int or not 0<=wid<=65535 or not isinstance(rect,list) or len(rect)!=4 or
            any(type(v)!=int or not 0<=v<=65535 for v in rect) or rect[2]<=rect[0] or rect[3]<=rect[1] or
            not isinstance(pin,str) or not re.fullmatch("[0-9a-f]{64}",pin)):raise ValueError("需要确切窗口号、矩形和运行包 SHA256")
    resources,pages=context if context is not None else runtime_tables(a["runtime"],pin,{wid})
    controls=pages.get(wid,[])
    rows=[o for o in controls if o.get("rect")==rect and o.get("kind") in KINDS]
    if len(rows)!=1:raise ValueError("此窗口和矩形没有唯一可识别的多态对象")
    o=rows[0];labels=o.get("textStates",[]);n=o["stateCount"]
    slot_count=o.get("languageSlotCount",1 if labels else 0)
    if slot is not None:
        if slot>slot_count:raise ValueError("该控件没有可读的指定语言槽")
        if o.get("languageSlotCount"):
            labels=rr.word_caption_slots(resources[o["captionResourceIndex"]],n)[slot-1]
    result=dict(kind=o["kind"],window=wid,rect=rect,readBinding=o["readBinding"],writeBinding=o.get("writeBinding"),
                runtimeSha256=pin,stateCount=n,captionStatus=o["captionStatus"],
                states=[{"值":None,"文案":labels[i]["text"] if labels else None} for i in range(n)],
                languageSlotCount=slot_count,selectedLanguageSlot=slot,activeLanguageKnown=False,
                languageSelectionRequired=slot is None and slot_count>1,
                valuesInferred=False,actionInferred=False,built=False,deviceActions=False)
    if slot and labels:result["captionStatus"]="decoded"
    if "settings_receipt" in a:
        if __package__:from . import handoff
        else:import handoff
        if evidence:pair,cached=evidence
        else:
            pair=handoff.compile_pair(a["project"],a["runtime"],a["compile_receipt"])
            cached=settings_cache(a["settings_receipt"],a["expected_settings_sha256"],pair)
        if pair["runtimeSha256"]!=pin:raise ValueError("缓存属性回执或运行包指纹不符")
        joined=match_settings(o,wid,controls,cached)
        result["editorEvidence"]=dict(joined,sourceSha256=pair["sourceSha256"],settingsSha256=a["expected_settings_sha256"],newEditorLaunch=False)
        if joined["nominalStateValues"] is not None:
            for s,value in zip(result["states"],joined["nominalStateValues"],strict=True):s["值"]=value
            result["valuesInferred"]=True
    if "expected_states" in a:
        diffs=[];unknown=[]
        actual=result["states"]
        if len(expected)!=len(actual):diffs.append(dict(field="stateCount",expected=len(expected),actual=len(actual)))
        for i,(want,got) in enumerate(zip(expected,actual)):
            for k in ("值","文案"):
                if got[k] is None:unknown.append(dict(stateIndex=i,field=k))
                elif got[k]!=want[k]:diffs.append(dict(stateIndex=i,field=k,expected=want[k],actual=got[k]))
        result["comparison"]=dict(status="mismatch" if diffs else "partial" if unknown else "matched",
                                  differences=diffs,unknown=unknown,behaviorTested=False)
    return result


def match_settings(obj,wid,controls,cached):
    if __package__:from . import word_state_properties as wp
    else:import word_state_properties as wp
    tag=obj["recordTag"]
    siblings=[o for o in controls if o["recordTag"]==tag]
    if any(not o.get("decoded") or o.get("kind")!=obj["kind"] for o in siblings):
        raise ValueError("本页有未解码的同类记录，不能合并属性")
    inventory=[s for s in cached["windowInventory"].get(str(wid),[]) if s.startswith(tag+"_")]
    viewed=[o for o in cached["items"] if o["window"]==wid and o["objectId"].startswith(tag+"_")]
    entries=dict(wp.listed_address(s) for s in inventory)
    if (len(entries)!=len(inventory) or len({v["objectId"] for v in viewed})!=len(viewed)
        or any(v["editorEntry"] not in inventory for v in viewed)):
        raise ValueError("源对象清单与所读属性不一致")
    if (any(o["device"]!="Local HMI" for o in siblings) or
        Counter(entries.values())!=Counter((o["area"],o["address"]) for o in siblings)):
        raise ValueError("源对象清单与同页编译记录在读点上不一致")
    def runtime_key(o):return (o["device"],o["area"],o["address"],o["stateCount"])
    endpoint=(obj["area"],obj["address"])
    required={ident for ident,addr in entries.items() if addr==endpoint}
    enriched=[]
    for v in viewed:
        ident,addr=wp.listed_address(v["editorEntry"])
        if ident!=v["objectId"] or v["fields"].get("device")!="Local HMI":
            raise ValueError("仅支持明确的本机 LW/PLW 编辑器读点")
        if ident not in required:continue
        d=wp.interpret(v["objectId"],v["fields"])
        enriched.append((("Local HMI",*addr,d["stateCount"]),ident,d))
    if {ident for _,ident,_ in enriched}!=required:raise ValueError("请一次读取该页全部同类同读点对象以排除歧义")
    local=[s for s in siblings if (s["area"],s["address"])==endpoint]
    if Counter(k for k,_,_ in enriched)!=Counter(map(runtime_key,local)):
        raise ValueError("源对象清单与同页编译记录在读点或状态数上不一致")
    candidates=[(k,d) for identity,k,d in enriched if identity==runtime_key(obj)]
    out=dict(match="unique" if len(candidates)==1 else "shared-fields-only",
             sourceObjectCandidates=[k for k,d in candidates],differingFields=[],inventoryCount=len(inventory),requiredPropertyCount=len(required))
    for key in ("nominalStateValues","switchDirection","cyclic"):
        vals=[d[key] for _,d in candidates];agreed=all(v==vals[0] for v in vals)
        out[key]=vals[0] if agreed else None
        if not agreed:out["differingFields"].append(key)
    return out


def resolve(a):
    if __package__:from . import handoff,vendor,word_state_properties as wp
    else:import handoff,vendor,word_state_properties as wp
    core=("mode","project","runtime","compile_receipt","window_id","rect")
    engine.keys(a,core,("dest","editor","settings_receipt","expected_settings_sha256","language_slot","expected_states"))
    cache={"settings_receipt","expected_settings_sha256"} & a.keys()
    if cache and (len(cache)!=2 or "dest" in a or "editor" in a):
        raise ValueError("复用属性需同时提供回执及指纹，不接受 dest 或 editor")
    if not cache and "dest" not in a:raise ValueError("首次读取原厂属性请指定新 dest；已有回执可无 GUI 复用")
    pair=handoff.compile_pair(a["project"],a["runtime"],a["compile_receipt"])
    args={k:a[k] for k in ("runtime","window_id","rect","language_slot","expected_states") if k in a}
    args.update(mode="read-state-table",expected_runtime_sha256=pair["runtimeSha256"])
    if cache:
        path=a["settings_receipt"];pin=a["expected_settings_sha256"]
    else:
        base=read_table(args);read=base["readBinding"];family="WL" if base["kind"]==KINDS[1] else "MS"
        if read["device"]!="Local HMI" or read["area"] not in ("LW","PLW"):raise ValueError("仅支持明确的本机字地址")
        props=wp.read_settings(dict(a,expected_source_sha256=pair["sourceSha256"]),[(a["window_id"],None)],
                               (family,(read["area"],read["address"])))
        if not props["ok"]:return dict(props,stage="read-editor-settings")
        path=props["receipt"];pin=vendor.sha256(path)
    table=read_table(dict(args,project=a["project"],compile_receipt=a["compile_receipt"],settings_receipt=path,expected_settings_sha256=pin))
    out=dict(table,ok=table.get("comparison",{}).get("status","matched")=="matched",newEditorLaunch=not cache,
             settingsReceipt=str(path),settingsSha256=pin,sourceSha256=pair["sourceSha256"])
    return out if cache else vendor.receipt(Path(path).parent,"resolved-state-table",out)


def resolve_many(a):
    if __package__:from . import handoff,vendor,word_state_properties as wp
    else:import handoff,vendor,word_state_properties as wp
    engine.keys(a,("mode","project","runtime","compile_receipt","controls"),("dest","editor","settings_receipt","expected_settings_sha256"))
    targets=a["controls"];cache="settings_receipt" in a
    if (cache!=("expected_settings_sha256" in a) or cache==("dest" in a) or cache and "editor" in a):
        raise ValueError("首次读取指定新 dest；复用时只提供属性回执及指纹")
    if not isinstance(targets,list) or not 1<=len(targets)<=32:raise ValueError("一次需要 1~32 个控件")
    windows=set()
    for t in targets:
        engine.keys(t,("window_id","rect"),("language_slot","expected_states"))
        w=t["window_id"]
        if type(w)!=int or not 0<=w<=1999:raise ValueError("窗口号超出支持范围")
        windows.add(w)
    pair=handoff.compile_pair(a["project"],a["runtime"],a["compile_receipt"])
    context=runtime_tables(a["runtime"],pair["runtimeSha256"],windows)
    args=[];endpoints={};seen=set()
    for t in targets:
        q=dict(t,mode="read-state-table",runtime=a["runtime"],expected_runtime_sha256=pair["runtimeSha256"])
        base=read_table(q,context=context);w=t["window_id"];ident=w,tuple(t["rect"]),t.get("language_slot")
        if ident in seen:raise ValueError("重复的窗口、矩形和语言槽")
        seen.add(ident);args.append(q);b=base["readBinding"]
        if b["device"]!="Local HMI" or b["area"] not in ("LW","PLW"):raise ValueError("仅支持明确的本机字地址")
        endpoints.setdefault(w,set()).add(("WL" if base["kind"]==KINDS[1] else "MS",(b["area"],b["address"])))
    if cache:path=a["settings_receipt"];pin=a["expected_settings_sha256"]
    else:
        props=wp.read_settings(dict(a,expected_source_sha256=pair["sourceSha256"]),[(w,None) for w in endpoints],endpoints)
        if not props["ok"]:return dict(props,stage="read-editor-settings")
        path=props["receipt"];pin=vendor.sha256(path)
        if vendor.sha256(a["runtime"])!=pair["runtimeSha256"]:raise ValueError("读取源属性期间运行包已变化")
    stored=settings_cache(path,pin,pair)
    tables=[read_table(dict(q,project=a["project"],compile_receipt=a["compile_receipt"],settings_receipt=path,expected_settings_sha256=pin),
                       context=context,evidence=(pair,stored)) for q in args]
    ok=all(t.get("comparison",{}).get("status","matched")=="matched" for t in tables)
    out=dict(ok=ok,schema="word-state-batch/1",tables=tables,settingsReceipt=str(path),settingsSha256=pin,
             sourceSha256=pair["sourceSha256"],runtimeSha256=pair["runtimeSha256"],newEditorLaunch=not cache,
             deviceActions=False,fieldVerified=False)
    return out if cache else vendor.receipt(Path(path).parent,"resolved-state-tables",out)
