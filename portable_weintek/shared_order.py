# Source: pcyamzguy12138/weintek-hmi-mcp
"""Describe shared backgrounds and startup bindings by engineering name in the ordinary request."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
if __package__:from . import engine,native,native_shared
else:import engine,native,native_shared


def plan(section,model,ops,profile):
    engine.keys(section,(),("底层引用","开机宏"))
    if profile["id"]!="clean-lab":raise ValueError("共用配置只支持已核实的横屏底板")
    ids={p["title"]:p["id"] for p in model};macros={m["name"]:m for m in ops.macros}
    links=section.get("底层引用",[]);names=section.get("开机宏",[])
    if not isinstance(links,list) or not isinstance(names,list) or not (links or names):raise ValueError("共用配置需要底层引用或开机宏")
    edges={};startup=[]
    for row in links:
        engine.keys(row,("页面","底层"))
        name,base=row["页面"],row["底层"]
        if name not in ids or base not in ids or name==base or name in edges:raise ValueError("未知、自引或重复底层引用")
        edges[name]=base
    if set(edges)&set(edges.values()):raise ValueError("仅支持一级共用底层")
    if any(not isinstance(n,str) or n not in macros for n in names) or len(set(names))!=len(names):
        raise ValueError("开机宏须为工程中已声明的唯一宏名称")
    for n in names:
        startup.append(dict(macro=n,body_sha256=native.digest(macros[n]["body"].encode()),before="manual",after="startup_once"))
    return dict(underlays=[dict(window=n,before=0,after=b) for n,b in edges.items()],startup=startup)


def apply(folder,base,ops):
    sample=Path(os.environ.get("WEINTEK_SHARED_SAMPLE") or base.with_name("cmt_svr_demo_1024x748.cmtp"))
    if not sample.is_file():raise ValueError("共用配置需要匹配的厂商样例，可用 WEINTEK_SHARED_SAMPLE 指定；不需要复制至需求目录")
    project=folder/"Demo.cmtp"
    with TemporaryDirectory(dir=folder.parent) as tmp:
        out=Path(tmp)/"shared"
        result=native_shared.run(dict(mode="apply",project=project,factory_path=base,sample_path=sample,
            source_sha256=native.digest(project.read_bytes()),dest=out,**ops.shared))
        for f in ("Demo.cmtp","layout-index.json"):(out/f).replace(folder/f)
    return project.read_bytes(),result["changes"]
