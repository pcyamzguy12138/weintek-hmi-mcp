# Source: pcyamzguy12138/weintek-hmi-mcp
"""Package one public editable example from an accepted local build; never archive a directory."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZIP_DEFLATED
from portable_weintek import engine,source_view,provenance,xlsx_input

ROOT=Path(__file__).resolve().parents[1]
def sha(data):return hashlib.sha256(data).hexdigest()
def package(demo,delivery,receipt,destination):
    example=ROOT/"examples"/("six-zone" if demo=="six-zone" else "packs/heating-console")
    inp=example/("request.json" if demo=="six-zone" else "input.json")
    proof=engine.load(receipt);result=engine.load(delivery/"交付结果.json");src=delivery/"工程/Demo.cmtp"
    if not result["ok"] or not proof["sourceOnlyWindowNameChanged"] or not proof.get("offline") or sha(src.read_bytes())!=proof["sourceSha256"]:
        raise ValueError("Build and offline receipt do not match")
    if proof["runtimeSha256"]!=sha((delivery/"Demo.cxob").read_bytes()):raise ValueError("Paired runtime differs")
    workbook=next(example.glob("*.xlsx"))
    if xlsx_input.read(workbook)!=engine.load(inp) or (example/"preview.html").read_text("utf8")!=(delivery/"预览.html").read_text("utf8"):
        raise ValueError("Engineer inputs or generated preview differ")
    files={"Demo.cmtp":src.read_bytes(),"preview.html":(example/"preview.html").read_bytes(),"工程师需求.xlsx":workbook.read_bytes(),
           inp.name:inp.read_bytes(),"acceptance.json":receipt.read_bytes()}
    if (example/"pack.json").exists():files["pack.json"]=(example/"pack.json").read_bytes()
    idx=provenance.marked(engine.load(delivery/"工程/layout-index.json"))
    if proof["nativeWindow"] not in idx["nativeTitles"].values():raise ValueError("Missing matching window alias")
    files["layout-index.json"]=json.dumps(idx,ensure_ascii=False,indent=2).encode()
    files["README.md"]=("# 打开示例\n<!-- Source: "+provenance.SOURCE+" -->\n\n用 EasyBuilder Pro 打开 Demo.cmtp，或直接打开 preview.html。工程师需求.xlsx 与同包 JSON 等价。layout-index.json 供 MCP 查找窗口和控件。仅使用本机演示点；CXOB 由本机 EBPro 编译，不随包分发。\n").encode()
    files["SHA256SUMS.txt"]=("".join(f"{sha(data)}  {name}\n" for name,data in files.items())).encode()
    destination.parent.mkdir(exist_ok=True,parents=True)
    with ZipFile(destination,"x",compression=ZIP_DEFLATED) as out:
        for name,data in files.items():out.writestr(name,data)
    with ZipFile(destination) as arc,TemporaryDirectory() as tmp:
        if arc.testzip() or set(arc.namelist())!=set(files):raise ValueError("Archive inventory differs")
        for n in ("Demo.cmtp","layout-index.json"):(Path(tmp)/n).write_bytes(arc.read(n))
        view=source_view.inspect(Path(tmp)/"Demo.cmtp")
        if len(view["pages"])!=(6 if demo=="six-zone" else 4):raise ValueError("Reopened archive differs")
    print(sha(destination.read_bytes()),destination.name,flush=True)

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("demo",choices=("six-zone","heating-console"))
    for name in ("delivery","receipt","destination"):cli.add_argument(name,type=Path)
    a=cli.parse_args();package(a.demo,a.delivery,a.receipt,a.destination)
