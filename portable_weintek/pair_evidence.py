# Source: pcyamzguy12138/weintek-hmi-mcp
"""Publish an exact compile pair, locate native controls, or replay existing UI evidence."""
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
if __package__:from . import engine,handoff,interaction,source_view,window_metrics
else:import engine,handoff,interaction,source_view,window_metrics


def run(a):
    mode=a.get("mode");common=("mode","project")
    if mode=="window-layout":
        engine.keys(a,(*common,"audits","dest"),("business_windows","edge_margin_px","overlap_ratio"))
        files=[Path(x).resolve(strict=True) for x in a["audits"]];pin=handoff.sha(a["project"])
        if not files or len(files)>128:raise ValueError("需要 1..128 个编辑器窗口报告")
        for f in files:
            d=engine.load(f)
            if d.get("source_sha256_before")!=pin or not d.get("source_unchanged") or not d.get("windows"):raise ValueError("编辑器窗口报告不属于该源工程")
        out=Path(a["dest"]).resolve();out.mkdir(parents=True,exist_ok=False)
        return window_metrics.analyze_easybuilder_window_layout(files,out,business_window_ids=a.get("business_windows"),
            edge_margin_px=a.get("edge_margin_px",8),overlap_ratio=a.get("overlap_ratio",.2))
    extra={"publish":("dest",),"locate":(),"transitions":("receipts",)}
    if mode not in extra:raise ValueError("mode: publish/locate/transitions/window-layout")
    engine.keys(a,(*common,"runtime","compile_receipt",*extra[mode]),("index","window","control") if mode=="locate" else ("index",))
    src=Path(a["project"]).resolve(strict=True);rt=Path(a["runtime"]).resolve(strict=True)
    pair=handoff.compile_pair(src,rt,a["compile_receipt"])
    view=source_view.inspect(src,a.get("index"));windows,_=interaction.decoded(rt,pair["runtimeSha256"])
    if mode=="publish":
        out=Path(a["dest"]).resolve()
        if out.exists():raise ValueError("需要新的基线目录")
        out.parent.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as tmp:
            stage=Path(tmp)/"baseline";stage.mkdir()
            for p,name in ((src,"Demo.cmtp"),(rt,"Demo.cxob"),(Path(a.get("index") or src.with_name("layout-index.json")),"layout-index.json")):
                shutil.copyfile(p,stage/name)
                if handoff.sha(p)!=handoff.sha(stage/name):raise ValueError("复制后指纹不一致")
            handoff.compile_pair(stage/"Demo.cmtp",stage/"Demo.cxob",a["compile_receipt"])
            report=dict(**pair,template=view["template"],canvas=view["canvas"],windows=[p["id"] for p in view["pages"]],devices=view["devices"])
            (stage/"baseline.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),"utf8")
            stage.rename(out)
        return dict(directory=str(out),**report)
    if mode=="locate":
        rows=[]
        for p in view["pages"]:
            if "window" in a and p["title"]!=a["window"]:continue
            w,=[w for w in windows if w["id"]==p["id"]]
            for o in p["objects"]:
                if "control" in a and o["key"]!=a["control"]:continue
                found=[c for c in w["controls"] if c.get("decoded") and c.get("rect")==o["rect"] and c.get("kind")==o["kind"]]
                if len(found)!=1:
                    rows.append(dict(window=p["id"],control=o["key"],source=o,runtimeMatches=len(found),matched=False));continue
                c=found[0]; checks={k:(o[k]==c.get(k)) for k in ("area","address","device","target","limits","decimals") if k in o}
                rows.append(dict(window=p["id"],control=o["key"],source=o,runtime=c,checks=checks,matched=all(checks.values())))
        return dict(pair=pair,items=rows,allMatched=bool(rows) and all(r["matched"] for r in rows),fieldVerified=False)
    edges={(p["id"],tuple(o["rect"]),o["target"]) for p in view["pages"] for o in p["objects"] if o["kind"]=="换页"}
    observed=set();details=[]
    titles={p["id"]:next((o.get("text") for o in p["objects"] if o["key"]=="标题"),None) for p in view["pages"]}
    if not isinstance(a["receipts"],list) or not a["receipts"]:raise ValueError("需要离线交互回执")
    for f in a["receipts"]:
        report=engine.load(f)
        if report.get("runtimeSha256")!=pair["runtimeSha256"] or report.get("ok") is not True or not report.get("route"):
            raise ValueError("不是该运行包带真实换页动作的成功回执")
        previous=None
        for step in report["route"]:
            actual=step["actual"];target=actual["target"];rect=tuple(actual["rect"])
            origin=[w["id"] for w in windows for c in w["controls"] if c.get("recordOffset")==actual["recordOffset"]
                    and c.get("kind")=="换页" and tuple(c["rect"])==rect and c["target"]==target]
            if len(origin)!=1 or (origin[0],rect,target) not in edges or previous not in (None,origin[0]):raise ValueError("换页源或目标不一致")
            before,after=step["before"],step["after"]
            if any(handoff.sha(f["path"])!=f["sha256"] for f in (before,after)) or before["sha256"]==after["sha256"]:
                raise ValueError("截图缺失、变化或换页前后无变化")
            anchor=step["ocr"]
            labels=anchor.get("expected",[])
            norm=lambda s:"".join(s.split()).casefold()
            if (not labels or anchor.get("missing")!=[] or not titles.get(target) or norm(titles[target]) not in map(norm,labels)
                or not any(norm(titles[target]) in norm(t) for t,score in zip(anchor.get("texts",[]),anchor.get("scores",[])) if score>=.8)):
                raise ValueError("缺少实际目标标题的页面识别证据")
            observed.add((origin[0],rect,target));previous=target;details.append(dict(source=origin[0],target=target,rect=rect,frameSha256=after["sha256"]))
    return dict(pair=pair,verified=details,untested=sorted(edges-observed),fieldVerified=False)
