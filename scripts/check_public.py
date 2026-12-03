# Source: pcyamzguy12138/weintek-hmi-mcp
"""Smoke check against the installed wheel. No vendor GUI or devices are used."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from catalog import ROOT, CATALOG, render, rpc
import check_windows
import check_design_packs
from portable_weintek import xlsx_input,engine

SAMPLE = ROOT / "examples/six-zone"


def cli(*args):
    return subprocess.run([sys.executable, "-I", "-X", "utf8", str(ROOT / "quickstart.py"), *map(str, args)],
                          capture_output=True, text=True, encoding="utf8", timeout=120)


def expect(condition, message):
    if not condition:
        raise ValueError(message)


def check(folder, native, factory):
    expect(render() == CATALOG.read_text("utf8"), "工具列表与文档不一致")
    _, listing = rpc("tools/list")
    names = {t["name"] for t in listing["tools"]}
    expect(len(names) == 60 and "hmi_engineering_pipeline" in names, "未发现本版的 60 个工具")
    q = xlsx_input.read(SAMPLE / "工程师需求.xlsx")
    expect(q == engine.load(SAMPLE / "request.json"), "Excel 和 JSON 不一致")
    args = dict(mode="prepare", workbook=str(SAMPLE / "工程师需求.xlsx"), dest=str(folder / "baseline"))
    _, reply = rpc("tools/call", dict(name="hmi_engineering_pipeline", arguments=args))
    base = json.loads(reply["content"][0]["text"])
    expect(not reply.get("isError") and base["ok"], str(base)[:300])
    expect((folder / "baseline/预览.html").read_text("utf8") == (SAMPLE / "preview.html").read_text("utf8"), "演示与工作簿重新生成的预览不同")
    q["配方"][0]["记录"][1]["Z1"] = 161
    edited = folder / "edited.xlsx"
    xlsx_input.write(q, edited, engineering_tables=True, feature_tables=True)
    review = folder / "review"
    p = cli("review", "--workbook", edited, "--out", review)
    expect(p.returncode == 0, p.stderr)
    design = json.loads((review / "布局.json").read_text("utf8"))
    expect(len(design["pages"]) == 6 and len(q["点位"]) == 44, "页面或点位数量不同")
    expect(design["sixPageLocalDemo"]["配方"][0]["记录"][1]["Z1"] == 161, "改值未进入预览")
    pin = json.loads((review / "核对版本.json").read_text("utf8"))["sha256"]
    expect(pin != base["reviewSha256"], "变更没有产生新指纹")
    print("通过：stdio 60 工具、MCP 实调、原始 Excel/JSON/预览一致、变更后六页核对稿。")
    if native:
        options = ["--factory", str(factory)] if factory else []
        old = cli("build", "--review", review, "--confirm", base["reviewSha256"], "--out", folder / "stale", *options)
        expect(old.returncode != 0 and not list((folder / "stale").rglob("*.cmtp")), "旧指纹不应生成工程")
        out = folder / "delivered"
        result = cli("build", "--review", review, "--confirm", pin, "--out", out, *options)
        expect(result.returncode == 0, result.stderr)
        report = json.loads((out / "竣工/as-built.json").read_text("utf8"))
        expect(report["source"]["recipes"][0]["records"][1]["Z1"] == 161 and report["layoutAudit"]["ok"], "实际工程中的配方值或布局不符")
        print("通过：旧指纹被拒绝；新 CMTP 读回记录 2 / Z1 = 161，六页布局一致。")
    check_windows.check(ROOT, folder, cli, native, factory)
    check_design_packs.check(folder, native, factory)
    import check_console_pack
    check_console_pack.check()
    import check_public_origins
    check_public_origins.check(ROOT)
    import check_local_controls
    check_local_controls.check(folder/'local-assets')
    import check_engineer_workflow
    check_engineer_workflow.check(folder,native,factory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--native", action="store_true", help="还需匹配的厂家底板，验证实际 CMTP")
    parser.add_argument("--factory", type=Path)
    parser.add_argument("--out", type=Path, help="保留产物；必须是新目录")
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        check(args.out.resolve(), args.native, args.factory)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            check(Path(tmp), args.native, args.factory)
