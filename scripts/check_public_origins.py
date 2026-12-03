# Source: pcyamzguy12138/weintek-hmi-mcp
"""Read attribution from published files themselves, independently of the surrounding package."""
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from portable_weintek import engine,provenance,xlsx_input

def check(root):
    files=[p for folder in ("examples","portable_weintek") for p in (root/folder).rglob("*") if p.is_file()]
    for p in files:
        if p.suffix==".xlsx":
            with ZipFile(p) as z:
                props=ET.fromstring(z.read("docProps/custom.xml"))
                marks=[v for v in props if v.get("name")=="Generator"]
                assert len(marks)==1 and marks[0][0].text==provenance.SOURCE,p
                rel=ET.fromstring(z.read("_rels/.rels"))
                assert sum(r.get("Type")==provenance.REL and r.get("Target")=="docProps/custom.xml" for r in rel)==1,p
            inp=p.parent/("input.json" if (p.parent/"input.json").exists() else "request.json")
            assert xlsx_input.read(p)==engine.load(inp),p
        elif p.suffix==".html":
            assert p.read_text("utf8").count(f'<meta name="generator" content="{provenance.SOURCE}">')==1,p
        elif p.suffix==".json":
            doc=json.loads(p.read_text("utf8"))
            assert doc[provenance.KEY]==provenance.SOURCE and provenance.payload(doc)==engine.load(p),p
    print("通过：发布示例 JSON、HTML、Excel 可单文件读回来源；来源元数据不改变点表。")
