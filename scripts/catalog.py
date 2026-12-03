# Source: pcyamzguy12138/weintek-hmi-mcp
"""Generate the public reference from the installed MCP server's discovery response."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "docs/tools.md"


def rpc(method, params=None):
    messages = [dict(jsonrpc="2.0", id=1, method="initialize",
                     params=dict(protocolVersion="2024-11-05", capabilities={}, clientInfo=dict(name="public-check", version="1"))),
                dict(jsonrpc="2.0", method="notifications/initialized"),
                dict(jsonrpc="2.0", id=2, method=method, params=params or {})]
    p = subprocess.run([sys.executable, "-I", "-X", "utf8", "-m", "portable_weintek.server", "stdio"],
                       input="".join(json.dumps(m) + "\n" for m in messages), capture_output=True, text=True,
                       encoding="utf8", check=True, timeout=90)
    init, reply = map(json.loads, p.stdout.splitlines())
    if init["id"] != 1 or reply["id"] != 2 or "error" in reply:
        raise ValueError("Unexpected MCP reply: " + str(reply)[:400])
    return init["result"]["serverInfo"], reply["result"]


def render():
    info, result = rpc("tools/list")
    tools = result["tools"]
    if len({t["name"] for t in tools}) != len(tools):
        raise ValueError("Duplicate tool name")
    lines = ["# MCP 工具参考", "<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->", "", f"公共版 {info['version']}，共 {len(tools)} 个可发现工具。由实际 stdio 服务生成。",
             "", "日常优先使用 `hmi_engineering_pipeline`，以下为完整列表。", "", "| 工具 | 用途 |", "|---|---|"]
    for t in sorted(tools, key=lambda t: t["name"]):
        desc = " ".join(t["description"].splitlines()).replace("|", "&#124;")
        lines.append(f"| `{t['name']}` | {desc} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    content = render()
    if args.write:
        CATALOG.write_text(content, encoding="utf8")
    elif CATALOG.read_text("utf8") != content:
        raise SystemExit("工具目录已变化，运行 scripts/catalog.py --write")
