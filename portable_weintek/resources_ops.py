# Source: pcyamzguy12138/weintek-hmi-mcp
"""Additional engineering exports and convenience operations on local copies."""
import importlib.util
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
if __package__:from . import engine,project_ops,vendor
else:import engine,project_ops,vendor


def installation(args):
    engine.keys(args,(),("editor","viewer"))
    apps={}
    for key,name in (("editor","EasyBuilder Pro.exe"),("viewer","cMTViewer.exe")):
        try:
            p=vendor.discover(name,args.get(key));apps[key]=dict(path=str(p),sha256=vendor.sha256(p))
        except FileNotFoundError as exc:apps[key]=dict(found=False,reason=str(exc))
    deps={name:importlib.util.find_spec(name) is not None for name in ("Crypto","PIL","psutil","win32gui","pywinauto")}
    return dict(apps=apps,pythonModules=deps,templates=engine.catalog(),launched=False)


def compare_images(args):
    engine.keys(args,("images",))
    if __package__:from . import vendor_offline
    else:import vendor_offline
    return vendor_offline.compare(args["images"])


def compile_offline(args):
    engine.keys(args,("project","dest"),("editor","viewer"))
    d=Path(args["dest"]).resolve()
    if d.exists():raise ValueError("请指定一个新的验收目录")
    d.mkdir(parents=True)
    def exe(k):return {"executable_path":args[k]} if k in args else {}
    compiled=vendor.compile_project(dict(project=args["project"],dest=d/"compile",**exe("editor")))
    sim=vendor.offline(dict(runtime=compiled["runtime"],dest=d/"offline",**exe("viewer"))) if compiled["ok"] else None
    r=dict(ok=bool(sim and sim["ok"]),compile=compiled,offline=sim,fieldAccepted=False)
    (d/"result.json").write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf8")
    return r


def export(args):
    engine.keys(args,("project","dest"),("index",))
    v=project_ops.read(args["project"],args.get("index"));d=Path(args["dest"]).resolve()
    if d.exists():raise ValueError("请指定新的导出目录")
    d.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=d.parent) as td:
        out=Path(td)/"export";out.mkdir()
        controls=project_ops.flat(v);points={}
        for o in controls:
            if "address" not in o:continue
            key=(o["device"],o["area"],o["address"],o["dataType"])
            points.setdefault(key,[]).append(dict(window=o["window"],page=o["page"],control=o["key"],writable=o["writable"]))
        result=dict(sourceSha256=v["sourceSha256"],devices=v["devices"],points=[
            dict(device=k[0],area=k[1],address=k[2],dataType=k[3],references=refs) for k,refs in points.items()],
            texts=[dict(window=o["window"],control=o["key"],text=o["text"]) for o in controls if o.get("text")],
            recipes=v["recipes"],alarms=v["alarms"],sampling=v["sampling"],macros=[])
        for m in v["macros"]:
            name=f"macro-{m['id']:03d}.txt"
            (out/name).write_text(m["body"],encoding="utf8")
            result["macros"].append(dict(id=m["id"],name=m["name"],file=name))
        (out/"records.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        out.rename(d)
    return dict(directory=str(d),records=str(d/"records.json"),macros=len(result["macros"]),boundAddresses=len(points),deviceActions=False)


def references(args):
    engine.keys(args,("project","device","area","address"),("index",))
    v=project_ops.read(args["project"],args.get("index"));device=args["device"];area=args["area"];address=args["address"]
    if not isinstance(device,str) or not isinstance(area,str) or type(address)!=int or address<0:raise ValueError("设备、寄存区或地址无效")
    def hit(o):return all(o.get(k)==args[k] for k in ("device","area","address"))
    items=[dict(section="control",window=o["window"],control=o["key"],kind=o["kind"]) for o in project_ops.flat(v) if hit(o)]
    items.extend(dict(section="alarm",number=r["number"],message=r["message"]) for r in v["alarms"] if hit(r))
    items.extend(dict(section="sampling",name=r["name"]) for r in v["sampling"] if hit(r))
    ref=re.compile(r'\b(GetData|SetData)\([^,]+,\s*"'+re.escape(device)+r'",\s*'+re.escape(area)+r',\s*'+str(address)+r'\s*,\s*1\s*\)')
    for m in v["macros"]:
        for i,line in enumerate(m["body"].splitlines(),1):
            if found:=ref.search(line):items.append(dict(section="macro",name=m["name"],line=i,operation=found[1]))
    return dict(sourceSha256=v["sourceSha256"],items=items,total=len(items),scope="Direct point bindings and literal one-value macro operands in generated profiles; not computed addresses.")
