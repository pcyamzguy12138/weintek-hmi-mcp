# Source: pcyamzguy12138/weintek-hmi-mcp
"""Expand a data-only design pack into an ordinary, self-contained project order."""
import copy
from pathlib import Path
if __package__:from . import engine, function_groups as fg, layout
else:import engine, function_groups as fg, layout

SCHEMA="weintek-design-pack/1"
APPEARANCE=("样式","图元","控件调整","排版","操作台布局")


def load(path):
    path=Path(path)
    if path.suffix.lower()!=".json" or path.stat().st_size>2_000_000:
        raise ValueError("工程包须为不超过 2 MB 的本地 JSON")
    pack=engine.load(path)
    engine.keys(pack,("schema","名称","版本","母版","页型"),("样式",))
    if pack["schema"]!=SCHEMA or pack["母版"] not in engine.profiles():raise ValueError("未知工程包格式或母版")
    engine.text(pack["名称"],64);engine.text(pack["版本"],32);layout.style(pack.get("样式",{}))
    if not isinstance(pack["页型"],dict) or not 1<=len(pack["页型"])<=64:raise ValueError("工程包需要 1～64 个页型")
    for name,t in pack["页型"].items():
        engine.text(name,32);engine.keys(t,(),(*APPEARANCE,"分组"))
        layout.style(t.get("样式",{}))
        if "分组" in t:
            g=t["分组"];engine.keys(g,("类型","模板"),("列数","顺序","区域","表格样式","显示表头"))
            kind=fg.category(g)
            if not kind:raise ValueError("未知控件组类型："+str(g["类型"]))
            if not isinstance(g["模板"],dict):raise ValueError("分组需要角色与点名模板")
            # Enumerated order depends on the submitted IDs; verify the template in isolation.
            fg.rows({"编号":[1],"模板":g["模板"]},kind)
    return pack


def describe(pack):
    types=[]
    for name,t in pack["页型"].items():
        g=t.get("分组");roles={} if not g else {role:g["模板"][role] for role,_,_ in fg.ROLES[fg.category(g)]}
        item=dict(name=name,roles=roles,needsAction=bool(g and fg.category(g)==fg.CMD))
        if "操作台布局" in t:
            if __package__:from .console_layout import MODES
            else:from console_layout import MODES
            c=t["操作台布局"];engine.keys(c,("类型","分组标题"),("反馈标题","输出标题"))
            if c["类型"] not in MODES:raise ValueError("未知操作台布局")
            item.update(consoleLayout=c["类型"],pairOrder=["反馈","输出"],maxPairs=9 if c["类型"]=="I/O监视" else 8,
                        readOnly=c["类型"] in ("I/O监视","分区总览"))
        types.append(item)
    return dict(name=pack["名称"],version=pack["版本"],profile=pack["母版"],pageTypes=types)


def expand(request,pack):
    q=copy.deepcopy(request)
    if q.get("schema")!="weintek-project-assembly/1" or q.get("母版")!=pack["母版"]:
        raise ValueError("工程包需要统一需求且母版必须匹配")
    if not isinstance(q.get("页面"),list) or not isinstance(q.get("点位"),list):raise ValueError("缺少页面或点位表")
    q["样式"]={**pack.get("样式",{}),**q.get("样式",{})}
    points={p["名称"]:p for p in q["点位"]}
    missing=[]
    def bind(win,role,point):
        p=points.get(point)
        required=["设备","寄存区","地址","类型","权限"]
        if role in ("设定点","数值输入"):required.extend(["下限","上限"])
        absent=required if p is None else [k for k in required if p.get(k) is None or str(p[k]).strip()==""]
        if absent:
            item=dict(window=win,role=role,point=point,reason="点位未声明" if p is None else "未填写："+"/".join(absent))
            if item not in missing:missing.append(item)
    for page in q["页面"]:
        win=page["窗口"];name=page.pop("页型",None);ids=page.pop("编号",None);action=page.pop("动作",None)
        for row in page["行"]:
            if "点位" in row:bind(win,row.get("控件","点位"),row["点位"])
        if name is None:
            if ids is not None or action is not None:raise ValueError(win+"：编号或动作需要指定页型")
            continue
        if name not in pack["页型"]:raise ValueError(win+"：工程包没有页型 "+str(name))
        t=pack["页型"][name]
        for k in APPEARANCE:
            if k not in t:continue
            v=copy.deepcopy(t[k])
            if k in ("样式","控件调整"):page[k]={**v,**page.get(k,{})}
            elif k=="图元":page[k]=v+page.get(k,[])
            else:page.setdefault(k,v)
        if "分组" not in t:
            if ids is not None or action is not None:raise ValueError(win+"：此页型没有重复分组")
            continue
        g=dict(copy.deepcopy(t["分组"]),名称=win,窗口=win,编号=ids)
        kind=fg.category(g)
        if kind==fg.CMD:
            if action not in engine.typed_controls.BIT_ACTIONS:raise ValueError(win+"：在设备需求中明确动作：点动、切换、置位或复位")
            g["动作"]=action
        elif action is not None:raise ValueError(win+"：只有命令组可指定动作")
        for _,row in fg.rows(g,kind):
            for field,_,_ in fg.ROLES[kind]:bind(win,field,row[field])
        q.setdefault("功能需求",[]).append(g)
    return q,missing
