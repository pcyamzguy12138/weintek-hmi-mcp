# Source: pcyamzguy12138/weintek-hmi-mcp
"""Archive the checked heating demo and portable evidence, not workstation logs."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def package(delivery,offline,dest):
    example=Path(__file__).resolve().parents[1]/"examples/packs/heating-console"
    load=lambda path:json.loads(path.read_text("utf8"))
    result=load(delivery/"交付结果.json");receipt=load(offline/"accepted.json")
    src=delivery/"工程/Demo.cmtp";rt=delivery/"Demo.cxob"
    if not result["ok"] or result["target"]!="compile" or digest(src)!=receipt["sourceSha256"] or digest(rt)!=receipt["runtimeSha256"]:
        raise ValueError("Final source, runtime and offline acceptance do not match")
    if not all(receipt[k] for k in ("commandOnObserved","feedbackUnchanged","clickOnMonitorDidNotWrite","offRestored")):
        raise ValueError("Offline acceptance incomplete")
    if (example/"preview.html").read_text("utf8")!=(delivery/"预览.html").read_text("utf8"):
        raise ValueError("Delivered preview differs from example")
    files={"Demo.cmtp":src,"Demo.cxob":rt,"设备需求.xlsx":example/"设备需求.xlsx","预览.html":delivery/"预览.html",
           "input.json":example/"input.json","pack.json":example/"pack.json",
           "layout-index.json":delivery/"工程/layout-index.json","验收.json":offline/"accepted.json",
           "I-O监视.png":offline/"04-IO命令开启.png"}
    dest.parent.mkdir(parents=True,exist_ok=True)
    with ZipFile(dest,"x",compression=ZIP_DEFLATED) as out:
        for name,path in files.items():out.write(path,name)
        out.writestr("从这里开始.txt","先打开 预览.html 查看四页。Demo.cmtp 是可编辑工程，Demo.cxob 是同次编译并离线验收的运行包。设备需求.xlsx 与 input.json 等价，配合 pack.json 通过公共 MCP 重新生成。全部点位为本机演示点，不含 PLC 现场验收。\n")
        out.writestr("SHA256SUMS.txt","".join(f"{digest(path)}  {name}\n" for name,path in files.items()))
    with ZipFile(dest) as archive:
        if archive.testzip():raise ValueError("ZIP integrity failure")
    print(digest(dest),dest)

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("delivery","offline","dest"):cli.add_argument(name,type=Path)
    a=cli.parse_args();package(a.delivery,a.offline,a.dest)
