# Source: pcyamzguy12138/weintek-hmi-mcp
"""Short CLI for the same prepare/confirm/deliver pipeline used by the MCP."""
import argparse
import sys
from pathlib import Path

from portable_weintek.engineering_flow import run
from portable_weintek import engine, xlsx_input

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="工程师 Excel → 核对预览 → 可编辑工程")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="从精简起步模板新建工程师 Excel")
    init.add_argument("--workbook", type=Path, required=True)
    review = sub.add_parser("review", help="从工程师 Excel 或统一 JSON 生成核对稿，不启动 EBPro")
    source = review.add_mutually_exclusive_group()
    source.add_argument("--workbook", type=Path)
    source.add_argument("--request", type=Path)
    review.add_argument("--pack", type=Path, help="本次显式采用的 JSON 工程包")
    review.add_argument("--excel", action="store_true", help="同时导出工程师核对 Excel")
    review.add_argument("--out", required=True, type=Path)
    build = sub.add_parser("build", help="生成已确认版本的工程副本，不下载到设备")
    build.add_argument("--review", required=True, type=Path)
    build.add_argument("--confirm", required=True, help="已核对的 SHA-256")
    build.add_argument("--out", required=True, type=Path)
    build.add_argument("--factory", type=Path, help="本机匹配的 1920x1080 厂家底板")
    args = parser.parse_args()
    try:
        if args.command == "init":
            args.workbook.parent.mkdir(parents=True, exist_ok=True)
            xlsx_input.write(engine.load(ROOT / "examples/starter/request.json"), args.workbook, engineering_tables=True, feature_tables=True)
            print(args.workbook.resolve())
            return 0
        if args.command == "review":
            if args.pack and not (args.request or args.workbook):
                parser.error("--pack 需要同时指定 --request 或 --workbook")
            source = dict(request_path=str(args.request)) if args.request else dict(workbook=str(args.workbook or ROOT / "examples/six-zone/工程师需求.xlsx"))
            result = run(dict(mode="prepare", dest=str(args.out), excel=args.excel, **source,
                              **({"pack_path":str(args.pack)} if args.pack else {})))
            if result["ok"]:
                print(Path(result["reviewDir"]) / "预览.html")
                print("SHA-256:", result["reviewSha256"])
                return 0
        else:
            options = dict(template_path=str(args.factory)) if args.factory else {}
            result = run(dict(mode="deliver", target="source", review_dir=str(args.review),
                              confirmed_sha256=args.confirm, dest=str(args.out), **options))
            if result["ok"]:
                print(result["project"])
                return 0
        print(result.get("error") or result.get("feasibility", {}).get("blockers") or result["stage"], file=sys.stderr)
    except (ValueError, OSError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
