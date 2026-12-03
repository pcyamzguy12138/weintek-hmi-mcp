# Source: pcyamzguy12138/weintek-hmi-mcp
"""Resolve engineer-named acceptance cases against one source/compiled pair."""
from collections import deque
import hashlib
import json
from pathlib import Path

if __package__:
    from . import engine,handoff,interaction,review
else:
    import engine,handoff,interaction,review


def key(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def run(a):
    engine.keys(a,("mode","request_path","project","runtime","compile_receipt"),
                ("template_path","jobs","dest","viewer","prior","prior_sha256"))
    mode=a["mode"]
    if mode not in ("plan","run"):raise ValueError("mode: plan/run")
    src=Path(a["project"]);rt=Path(a["runtime"]).resolve(strict=True);q=engine.load(a["request_path"])
    pair=handoff.compile_pair(src,rt,a["compile_receipt"]);p=engine.profiles()[q["母版"]]
    model,net,tables,ops=engine.plan(q,p,origins=True)
    if engine.rebuild_digest(q,p,model,tables,net,ops,engine.find_factory(p,a.get("template_path")))!=pair["sourceSha256"]:
        raise ValueError("需求与编译源工程不一致")
    ww,_=interaction.decoded(rt,pair["runtimeSha256"]);pages={w["title"]:w for w in model}
    names={w["id"]:w["title"] for w in model};objects={};edges={n:[] for n in pages}
    titles={w["title"]:next(o["text"] for o in w["objects"] if o["key"]=="标题") for w in model}
    candidates=[]
    for w in model:
        for o in w["objects"]:
            kind=o["kind"];page=w["title"];target=dict(window=w["id"],rect=o["rect"])
            if kind not in ("换页","数值输入","切换") and not o.get("nativeWordLamp"):continue
            actual=interaction.control(ww,target,{kind})
            if any(actual.get(k)!=o[k] for k in ("device","area","address","target") if k in o):
                raise ValueError("编译控件绑定不符："+page+"/"+o["key"])
            if kind=="换页":
                dest=names[actual["target"]]
                edges[page].append((dest,dict(**target,target_window=actual["target"],expected_texts=[titles[dest]])))
            else:
                eligible=actual.get("device")=="Local HMI" and actual.get("area")==("LB" if kind=="切换" else "LW")
                candidates.append(dict(page=page,control=o["key"],point=o.get("point"),kind=kind,
                    eligible=eligible,reason=None if eligible else "不是本机离线 LB/LW；不写设备"))
            objects[page,o["key"]]=(kind,target,o,actual)
    start=model[0]["title"];routes={start:[]};queue=deque([start])
    while queue:
        page=queue.popleft()
        for dest,step in edges[page]:
            if dest not in routes:routes[dest]=routes[page]+[step];queue.append(dest)
    jobs=a.get("jobs",[]);steps=[];seen=set()
    if not isinstance(jobs,list) or len(jobs)>128:raise ValueError("jobs 须为最多 128 条验收项")
    for j in jobs:
        engine.keys(j,("id","mode","page"),("control","cases","driver_control"))
        ident=engine.text(j["id"],60);name=j["page"]
        if ident in seen or name not in routes:raise ValueError("重复验收项或页面不可达")
        seen.add(ident);route=routes[name];m=j["mode"]
        if "driver_control" in j and m!="word-lamp":raise ValueError("仅字灯验收使用 driver_control")
        if m=="word-lamp":
            engine.keys(j,("id","mode","page","control","driver_control"))
            kind,target,o,actual=objects[name,j["control"]]
            _,driver,_,num=objects[name,j["driver_control"]]
            if not o.get("nativeWordLamp"):raise ValueError("需要已生成的三态字灯")
            if __package__:from . import interaction_word_lamp
            else:import interaction_word_lamp
            states=[s["caption"] for s in o["states"]];interaction_word_lamp.verify_targets(actual,num,states)
            params=dict(mode=m,route=route,target=target,driver=driver,states=states)
        elif m=="navigate":
            if not route or set(j)!={"id","mode","page"}:raise ValueError("导航至少需一次真实换页")
            params=dict(mode=m,route=route)
        elif m in ("numeric","switch"):
            kind,target,o,actual=objects[name,j["control"]]
            if (kind!=("切换" if m=="switch" else "数值输入") or actual.get("device")!="Local HMI" or
                actual.get("area")!=("LB" if m=="switch" else "LW")):raise ValueError("不是支持的本机控件")
            params=dict(mode=m,target=target,route=route,expected_texts=[titles[name]])
            if m=="numeric":
                cases=j.get("cases")
                if not isinstance(cases,list) or not 1<=len(cases)<=16:raise ValueError("数值输入须给出用例和预期值")
                for c in cases:
                    engine.keys(c,("value","commit","expected"))
                    if type(c["commit"])!=bool or not all(isinstance(c[k],str) and c[k] for k in ("value","expected")):raise ValueError("数值用例字段不符")
                params["cases"]=cases
            elif "cases" in j:raise ValueError("开关验收不接受数值用例")
        else:raise ValueError("模式仅限 navigate/numeric/switch/word-lamp")
        steps.append(dict(id=ident,contract=key([pair,params]),parameters=params))
    report=dict(schema="public-semantic-acceptance/1",pair=pair,startPage=start,routes=routes,
                candidates=candidates,unreachable=sorted(set(pages)-set(routes)),jobs=steps,
                results=[],executed=False,fieldVerified=False)
    if mode=="plan":return report
    if not steps or "dest" not in a:raise ValueError("执行需要非空 jobs 和新目录")
    out=Path(a["dest"]).resolve();out.mkdir(parents=True,exist_ok=False)
    old={}
    if "prior" in a or "prior_sha256" in a:
        prev=Path(a["prior"]).resolve(strict=True)
        if handoff.sha(prev)!=a["prior_sha256"]:raise ValueError("历史验收清单指纹不匹配")
        last=engine.load(prev)
        if last.get("schema")!=report["schema"] or last.get("pair")!=pair:raise ValueError("历史验收清单不属于同一工程")
        old={s["contract"]:s for s in last["results"] if s["ok"]}
    report["executed"]=True
    for i,s in enumerate(steps):
        cached=old.get(s["contract"])
        if cached:
            receipt=Path(cached["receipt"]);r=engine.load(receipt)
            if handoff.sha(receipt)!=cached["receiptSha256"] or r.get("ok") is not True or r.get("runtimeSha256")!=pair["runtimeSha256"]:
                raise ValueError("缓存回执已变化")
            row=dict(cached,reused=True,id=s["id"])
        else:
            sub=out/f"case-{i:03d}"
            args=dict(s["parameters"],runtime=str(rt),expected_runtime_sha256=pair["runtimeSha256"],dest=str(sub))
            if a.get("viewer"):args["executable_path"]=a["viewer"]
            if args["mode"]=="word-lamp":
                if __package__:from . import interaction_word_lamp
                else:import interaction_word_lamp
                r=interaction_word_lamp.run(args)
            else:r=interaction.run(args)
            receipt=Path(r["receipt"])
            row=dict(id=s["id"],contract=s["contract"],ok=r["ok"],receipt=str(receipt),receiptSha256=handoff.sha(receipt),error=r.get("error"),reused=False)
        report["results"].append(row)
        report["ok"]=len(report["results"])==len(steps) and all(x["ok"] for x in report["results"])
        (out/"suite.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),"utf8")
        if not row["ok"]:break
    return report
