# Source: pcyamzguy12138/weintek-hmi-mcp
"""Rebuild a matching source and requirement together when object counts change."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:from . import engine,handoff,layout,native,project_ops,review,source_view
else:import engine,handoff,layout,native,project_ops,review,source_view

def process(a):
    engine.keys(a,("project","request_path","expected_sha256","actions"),("index","dest","template_path"))
    src=Path(a["project"]);view=source_view.inspect(src,a.get("index"))
    if view["sourceSha256"]!=a["expected_sha256"]:raise ValueError("基线工程指纹不同")
    q=engine.load(a["request_path"]);prof=engine.profiles()[q["母版"]]
    model,net,tables,ops=engine.plan(q,prof,origins=True)
    factory=engine.find_factory(prof,a.get("template_path"))
    if engine.rebuild_digest(q,prof,model,tables,net,ops,factory)!=view["sourceSha256"]:
        raise ValueError("输入需求不能重建当前工程，不从过期需求改版")
    actions=a["actions"]
    if not isinstance(actions,list) or not 1<=len(actions)<=128:raise ValueError("需要 1~128 项动作")
    pages={p["窗口"]:p for p in q["页面"]};known={};rows={};touched=set();allowed=set()
    for p in model:
        title=p["title"];pg=pages[title]
        for o in p["objects"]:
            key=(title,o["key"]);known[key]=o
            if "/行/" in o["origin"]:rows[key]=pg["行"][int(o["origin"].rsplit("/",1)[-1])]
    def override(pg,k,box=None,style=None):
        item=pg.setdefault("控件调整",{}).setdefault(k,{})
        if box is not None:item["矩形"]=box
        if style is not None:item["样式"]={**item.get("样式",{}),**layout.style(style)}
    for x in actions:
        if not isinstance(x,dict) or x.get("window") not in pages:raise ValueError("窗口不存在")
        win=x["window"];pg=pages[win];op=x.get("op")
        if win not in touched:
            for (w,k),o in known.items():
                if w==win:override(pg,k,o["rect"])
            touched.add(win)
        if op=="insert_button":
            engine.keys(x,("op","window","key","text","rect"),("target","macro","style"))
            if ("target" in x)==("macro" in x):raise ValueError("新按钮需要一个目标窗口或一个已定义宏")
            key=engine.text(x["key"],32);label=engine.text(x["text"],9);k="按钮."+key
            if (win,k) in known or ("控件",win,k) in allowed:raise ValueError("新按钮标识重复")
            buttons=pg["按钮"] if "按钮" in pg else pg.setdefault("按钮",engine.default_buttons(q,win,prof))
            buttons.append({"名称":label,"标识":key,**({"目标窗口":x["target"]} if "target" in x else {"执行宏":x["macro"]})})
            override(pg,k,x["rect"],x.get("style"));allowed.add(("控件",win,k));continue
        key=(win,x.get("control"));obj=known.get(key)
        if not obj:raise ValueError("原控件不存在："+str(key))
        if op=="clone_text":
            engine.keys(x,("op","window","control","key","rect"),("text","style"))
            k=engine.text(x["key"],52)
            if obj["kind"]!="文本" or (win,k) in known or ("控件",win,k) in allowed:raise ValueError("仅可克隆文本到新的语义标识")
            pg["行"].append({"标识":k,"文本":x.get("text",obj["text"])})
            font=x.get("style")
            if font is None:
                v=next(o for p in view["pages"] if p["title"]==win for o in p["objects"] if o["key"]==key[1])["fonts"][0]
                font={"字体":v["family"],"字号":v["size"],"文字色":v["color"]}
            override(pg,k,x["rect"],font);allowed.add(("控件",win,k))
        elif op=="delete_text":
            engine.keys(x,("op","window","control"));r=rows.get(key)
            if obj["kind"]!="文本" or not r or "文本" not in r:raise ValueError("只可删除独立文字行；标题和点位标签不做隐式删除")
            pg["行"].remove(r);pg["控件调整"].pop(key[1]);allowed.add(("控件",*key))
        elif op=="properties":
            engine.keys(x,("op","window","control"),("rect","style"))
            if len(x)==3:raise ValueError("未给出属性变更")
            override(pg,key[1],x.get("rect"),x.get("style"));allowed.add(("控件",*key))
        else:raise ValueError("op: clone_text/delete_text/insert_button/properties")
    design,pin=review.prepare(q)
    result=dict(schema="weintek-page-edit/1",sourceSha256=view["sourceSha256"],reviewSha256=pin,actions=actions,deviceActions=False,guiUsed=False)
    if "dest" not in a:return dict(result,request=q,plannedOnly=True)
    dest=Path(a["dest"]).resolve()
    if dest.exists():raise ValueError("生成须使用新目录")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as temp:
        out=Path(temp)/"edit";out.mkdir()
        r=review.export(dict(request=q,dest=out/"review"))
        f=review.build(dict(review_dir=out/"review",confirmed_sha256=r["reviewSha256"],dest=out/"build",template_path=factory))
        after=source_view.inspect(out/"build"/"Demo.cmtp")
        before=project_ops.entity_map(view);after=project_ops.entity_map(after)
        changed={k for k in before.keys()|after.keys() if before.get(k)!=after.get(k)}
        if changed!=allowed:raise ValueError("实际修改与选择的控件集合不符："+str(sorted(changed^allowed)))
        result.update(resultSha256=f["sourceSha256"],actualChanged=[list(k) for k in sorted(changed)])
        (out/"page-changes.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8");out.rename(dest)
    return dict(result,project=str(dest/"build"/"Demo.cmtp"),requestPath=str(dest/"review"/"需求.json"),preview=str(dest/"review"/"预览.html"))
