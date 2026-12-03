# Source: pcyamzguy12138/weintek-hmi-mcp
"""Persist selected source edits as semantic request overrides, proved by rebuilding."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
if __package__:from . import engine,layout,source_view,edits,engineering_tables as nt
else:import engine,layout,source_view,edits,engineering_tables as nt

SCHEMA="weintek-control-changes/1"


def apply_page(page,model,profile,windows):
    overrides=page.get("局部调整",{})
    if not isinstance(overrides,dict):raise ValueError("局部调整必须按控件标识填写")
    cells={o["key"]:o for o in model["objects"]}
    w,h=profile["canvas"]
    for key,s in overrides.items():
        if key not in cells:raise ValueError("局部调整找不到控件："+key)
        engine.keys(s,(),("rect","style","text","target","drawing_style"))
        o=cells[key];rect=s.get("rect",o["rect"])
        if not isinstance(rect,list) or len(rect)!=4 or any(type(n)!=int for n in rect) or not (0<=rect[0]<rect[2]<=w and 0<=rect[1]<rect[3]<=h):
            raise ValueError("局部调整矩形越界："+key)
        if "drawing" in o:
            if s.keys()-{"rect","drawing_style"}:raise ValueError("图元调整字段不适用")
            if __package__:from . import drawing
            else:import drawing
            spec=drawing.edited_spec(o,rect,s.get("drawing_style",{}),profile["canvas"])
            o.update(drawing=spec["drawing"],rect=spec["rect"]);continue
        if "drawing_style" in s:raise ValueError("只有图元可修改绘图样式")
        o["rect"]=rect
        if "style" in s:
            st={**o.get("style",{}),**layout.style(s["style"])};layout.check_object_style(o,st);o["style"]=st
        if "text" in s:
            if o["kind"] not in ("文本","换页","执行宏",*engine.typed_controls.BIT_ACTIONS):raise ValueError("该控件不支持局部标题")
            o["text"]=engine.text(s["text"],52 if o["kind"]=="文本" else 18)
        if "target" in s:
            if o["kind"]!="换页" or s["target"] not in windows:raise ValueError("局部调整换页目标无效")
            o["target"]=windows[s["target"]]
    if any("rect" in s for s in overrides.values()):
        objs=[o for o in cells.values() if "drawing" not in o]
        for i,o in enumerate(objs):
            a=o["rect"]
            for peer in objs[:i]:
                b=peer["rect"]
                if max(a[0],b[0])<min(a[2],b[2]) and max(a[1],b[1])<min(a[3],b[3]):raise ValueError("局部调整控件重叠："+o["key"]+" / "+peer["key"])


def merge(a):
    engine.keys(a,("mode","change_set","dest"),("request","request_path","workbook","select","excel","template_path","pack_path"))
    if sum(k in a for k in ("request","request_path","workbook"))!=1:raise ValueError("提供一份与改前工程同源的标准需求")
    if type(a.get("excel",False))!=bool:raise ValueError("excel 必须是布尔值")
    if "workbook" in a:
        if __package__:from . import xlsx_input
        else:import xlsx_input
        q=xlsx_input.read(a["workbook"])
    else:q=copy.deepcopy(a["request"]) if "request" in a else engine.load(a["request_path"])
    if q.get("schema") in nt.FORMATS:q=nt.load(q)
    if __package__:from . import group_navigation,design_pack,order_coverage
    else:import group_navigation,design_pack,order_coverage
    pack=design_pack.load(a["pack_path"]) if "pack_path" in a else None
    def expand(source):
        result=copy.deepcopy(source)
        if pack:
            result,missing=design_pack.expand(result,pack)
            if missing:raise ValueError("源需求或工程包有缺失绑定："+str(missing))
        result,_=group_navigation.expand(result,engine.profiles()[result["母版"]])
        result,errors=order_coverage.expand(result)
        if errors:raise ValueError("功能需求无法展开："+str(errors))
        return result
    original=q;q=expand(original);compact_input=q!=original
    cs=engine.load(a["change_set"]);engine.keys(cs,("schema","sourceSha256","resultSha256","items"))
    if cs["schema"]!=SCHEMA or not isinstance(cs["items"],list) or not 1<=len(cs["items"])<=128:raise ValueError("变更单格式不符")
    all_changes={}
    for change in cs["items"]:
        k=(change["window"],change["control"])
        if k in all_changes:raise ValueError("变更单有重复目标")
        all_changes[k]=change
    chosen=list(all_changes)
    if "select" in a:
        if not isinstance(a["select"],list) or not a["select"]:raise ValueError("select 不能为空")
        chosen=[]
        for s in a["select"]:
            engine.keys(s,("window","control"));k=(s["window"],s["control"])
            if k in chosen or k not in all_changes:raise ValueError("目标重复或不在变更单内："+str(k))
            chosen.append(k)
    out=Path(a["dest"]).resolve()
    if out.exists():raise ValueError("输出目录必须是新目录")
    out.parent.mkdir(parents=True,exist_ok=True)
    opt={k:a[k] for k in ("template_path",) if k in a}
    with TemporaryDirectory(dir=out.parent) as tmp:
        d=Path(tmp);src=engine.build(dict(request=q,dest=d/"base",**opt))
        if src["sourceSha256"]!=cs["sourceSha256"]:raise ValueError("基准工程不一致：请用改前核对目录的需求，或重新局改")
        # Replay the whole receipt even when merging a subset; reject altered or stale input.
        patched=edits.modify(dict(project=src["project"],expected_sha256=cs["sourceSha256"],dest=d/"replay",changes=list(all_changes.values())))
        if patched["resultSha256"]!=cs["resultSha256"]:raise ValueError("重放结果与原变更单指纹不符")
        actual=source_view.inspect(patched["project"])
        targets={(p["title"],o["key"]):o for p in actual["pages"] for o in p["objects"]}
        pages={p["窗口"]:p for p in q["页面"]};profile=engine.profiles()[q["母版"]]
        plan=engine.plan(q,profile)[0];models={(p["title"],o["key"]):o for p in plan for o in p["objects"]}
        for k in chosen:
            change=all_changes[k];mods={f:copy.deepcopy(v) for f,v in change.items() if f not in ("window","control","limits","align_to")}
            if "align_to" in change:mods["rect"]=targets[k]["rect"]
            if "limits" in change:
                name=models[k]["point"];point=next(p for p in q["点位"] if p["名称"]==name)
                point["下限"],point["上限"]=change["limits"]
            if mods:
                existing=pages[k[0]].setdefault("局部调整",{}).setdefault(k[1],{})
                for field,v in mods.items():
                    if field in ("style","drawing_style"):existing.setdefault(field,{}).update(v)
                    else:existing[field]=v
        built=engine.build(dict(request=q,dest=d/"candidate",**opt));after=source_view.inspect(built["project"])
        base=source_view.inspect(src["project"]);audit=edits.audit(base,after,set(chosen))
        final={(p["title"],o["key"]):o for p in after["pages"] for o in p["objects"]}
        for k in chosen:
            if final[k]!=targets[k]:raise ValueError("此变更不能从需求等效重建，未合并："+str(k))
        folder=d/"export";folder.mkdir()
        result=dict(sourceSha256=cs["sourceSha256"],rebuiltSha256=built["sourceSha256"],merged=len(chosen),audit=audit)
        device_input=None
        if compact_input:
            trial=copy.deepcopy(original);original_pages={pg["窗口"]:pg for pg in trial["页面"]}
            for name,pg in pages.items():
                if "局部调整" in pg and name in original_pages:original_pages[name]["局部调整"]=copy.deepcopy(pg["局部调整"])
            trial["点位"]=copy.deepcopy(q["点位"])
            if expand(trial)==q:
                device_input=trial
                (folder/"设备需求.json").write_text(json.dumps(trial,ensure_ascii=False,indent=2),"utf8")
        for name,value in (("需求.json",q),("合并结果.json",result)):
            (folder/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),"utf8")
        if a.get("excel"):
            if __package__:from . import xlsx_input
            else:import xlsx_input
            xlsx_input.write(q,folder/"需求核对.xlsx",engineering_tables=True,feature_tables=True)
            if xlsx_input.read(folder/"需求核对.xlsx")!=q:raise ValueError("合并后的 Excel 回读不符")
        folder.rename(out)
    return dict(result,ok=True,request=str(out/"需求.json"),deviceRequest=str(out/"设备需求.json") if device_input else None,
                excel=str(out/"需求核对.xlsx") if a.get("excel") else None)
