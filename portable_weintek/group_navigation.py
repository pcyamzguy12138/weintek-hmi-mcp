# Source: pcyamzguy12138/weintek-hmi-mcp
"""Lower engineer group names into ordinary, editable EBPro navigation buttons."""
import copy
from collections import deque
if __package__:from . import engine
else:import engine


def describe(q,p,model=None):
    pages=q["页面"];names=[v["窗口"] for v in pages]
    links={n:[] for n in names}
    if model is None:
        for page in pages:
            n=page["窗口"]
            links[n]=[b["目标窗口"] for b in (page["按钮"] if "按钮" in page else engine.default_buttons(q,n,p)) if "目标窗口" in b]
    else:
        titles={pg["id"]:pg["title"] for pg in model}
        links={pg["title"]:[titles[o["target"]] for o in pg["objects"] if o["kind"]=="换页"] for pg in model}
    reached=set();todo=deque(names[:1])
    while todo:
        n=todo.popleft()
        if n in reached or n not in links:continue
        reached.add(n);todo.extend(links[n])
    return dict(home=names[0] if names else None,windowCount=len(names),limit=p["maxPages"],
                unreachable=[n for n in names if n not in reached],links=links)


def expand(q,p):
    pages=q["页面"]
    if not any(isinstance(pg,dict) and "工段" in pg for pg in pages):return q,None
    result=copy.deepcopy(q);pages=result["页面"]
    if not any(pg.get("工段") for pg in pages):
        for pg in pages:pg.pop("工段",None)
        return result,None
    groups={};occupied={pg["窗口"] for pg in pages}
    if len(occupied)!=len(pages):raise ValueError("分组导航需要唯一窗口名称")
    for pg in pages:
        group=engine.text(pg.pop("工段",None) or "未分组",30);groups.setdefault(group,[]).append(pg)
    generated=[];assignments=[]
    def fresh(name):
        if name in occupied:raise ValueError("自动目录名与已有窗口重名："+name)
        occupied.add(name);return name
    def chunks(items,parent):
        slots=p["maxButtons"]-int(parent);batches=[]
        if slots<3:raise ValueError("母版导航容量不足以分页")
        while len(items)>slots-int(bool(batches)):
            n=slots-1-int(bool(batches));batches.append(items[:n]);items=items[n:]
        return [*batches,items]
    root_chunks=chunks(list(groups),False)
    roots=[fresh("总目录" if i==0 else f"总目录{i+1}") for i in range(len(root_chunks))]
    root_for={g:wid for wid,gs in zip(roots,root_chunks) for g in gs}
    menus={g:[fresh(f"工段{j}目录{i+1}") for i,_ in enumerate(chunks(rows,True))]
           for j,(g,rows) in enumerate(groups.items(),1)}
    required=len(occupied)
    if required>p["maxPages"]:raise ValueError(f"分组导航共需 {required} 页（设备页 {len(pages)}、目录页 {required-len(pages)}），母版上限 {p['maxPages']}")
    def link(label,target,key):return {"名称":label,"目标窗口":target,"标识":key}
    def menu_series(ids,batches,caption,back,entries):
        for i,items in enumerate(batches):
            buttons=[];rows=[]
            for j,(label,target) in enumerate(entries(items),1):
                rows.append({"文本":f"{j}. {label}","标识":f"项目{j}"})
                buttons.append(link(f"{j}.{label[:7]}",target,f"入口{j}"))
            if i:buttons.append(link("上一组",ids[i-1],"向前"))
            if i+1<len(ids):buttons.append(link("下一组",ids[i+1],"向后"))
            if back:buttons.append(link("总目录",back,"目录"))
            generated.append({"窗口":ids[i],"标题":caption,"行":rows,"按钮":buttons})
    menu_series(roots,root_chunks,"总目录",None,lambda gs:[(g,menus[g][0]) for g in gs])
    for g,rows in groups.items():
        batches=chunks(rows,True);ids=menus[g]
        menu_series(ids,batches,g,root_for[g],lambda pgs:[(x["窗口"],x["窗口"]) for x in pgs])
        for dest,pg in ((wid,pg) for wid,batch in zip(ids,batches) for pg in batch):
            buttons=pg.setdefault("按钮",[])
            if not any(btn.get("目标窗口")==dest for btn in buttons):
                if len(buttons)>=p["maxButtons"]:raise ValueError(pg["窗口"]+"：没有空余按钮位置返回工段，请留出一个导航位")
                used={b.get("标识",b["名称"]) for b in buttons};key="返回工段"
                while key in used:key+="_"
                buttons.append(link("返回工段",dest,key))
            assignments.append(dict(group=g,page=pg["窗口"],menu=dest,directory=root_for[g]))
    result["页面"]=generated+pages
    report=describe(result,p)
    if report["unreachable"]:raise ValueError("生成的分组导航包含不可达窗口")
    return result,dict(report,groups=assignments,menuCount=len(generated))
