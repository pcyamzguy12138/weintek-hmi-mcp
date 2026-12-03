# Source: pcyamzguy12138/weintek-hmi-mcp
"""Lossless engineer CSV forms and optional dependency-free XLSX review export.

Public synchronous APIs: write_form(request, dest), read_form(directory),
write_review_xlsx(request, path). Only Python's standard library is required.
CSV values are literal text; the explicit type column controls conversion.
Edit CSV with a text editor or import every column as TEXT in spreadsheet apps
(double-clicking CSV in Excel can destroy leading zeros before import).
Paths are JSON arrays: string segments are object keys, integers are array indices.
Keep container rows; append children with unique paths and contiguous array indices.
This module preserves requirements; it does not certify native-engine support.
"""
import argparse
import csv
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED


FORMAT = "weintek-engineer-form/1"
MANIFEST = "表单目录.json"
HEADERS = ["对象", "层级路径", "字段", "类型", "值"]
META = {"schema", "母版", "项目名"}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("重复 JSON 键：" + key)
        result[key] = value
    return result


def _json(text):
    def invalid(value):
        raise ValueError("不允许非有限数：" + value)
    return json.loads(text, object_pairs_hook=_unique, parse_constant=invalid)


def _dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _check(request):
    if not isinstance(request, dict):
        raise ValueError("需求须为 JSON 对象")
    def walk(value):
        if isinstance(value, dict):
            if any(type(k) is not str for k in value):
                raise ValueError("JSON 对象键须为字符串")
            for v in value.values():walk(v)
        elif isinstance(value, list):
            for v in value:walk(v)
        elif type(value) not in (str, int, float, bool, type(None)):
            raise ValueError("不是公开 JSON 类型：" + type(value).__name__)
        elif type(value) is float and not math.isfinite(value):
            raise ValueError("不允许非有限数")
    walk(request)


def _nodes(value, path, label=""):
    kind = {dict:"object", list:"array", str:"string", int:"integer",
            float:"number", bool:"boolean", type(None):"null"}[type(value)]
    shown = "" if kind in ("object", "array") else value if kind == "string" else _dump(value)
    yield [label, _dump(path), str(path[-1]), kind, shown]
    if isinstance(value, (dict, list)):
        children = value.items() if isinstance(value, dict) else enumerate(value)
        for key, child in children:
            name = label
            if isinstance(child, dict):
                name = next((child[k] for k in ("名称", "窗口", "表名", "设备名", "标题")
                             if isinstance(child.get(k), str)), label)
            yield from _nodes(child, path + [key], name)


def _groups(request):
    metadata = [(k, v) for k, v in request.items() if k in META]
    if metadata:
        yield "项目", [r for k, v in metadata for r in _nodes(v, [k])]
    for key, value in request.items():
        if key not in META:
            yield key, list(_nodes(value, [key]))


def write_form(request: dict, dest) -> dict:
    """Create a new editable CSV directory; never overwrite an existing directory."""
    _check(request)
    out = Path(dest).resolve()
    if out.exists():raise ValueError("请使用新的表单目录")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp)/"form";folder.mkdir()
        manifest = dict(schema=FORMAT, files=[], keyOrder=list(request))
        for i, (category, rows) in enumerate(_groups(request), 1):
            safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", category)[:40].rstrip(" .") or "分类"
            name = f"{i:02d}-{safe}.csv"
            with (folder/name).open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f);writer.writerow(HEADERS);writer.writerows(rows)
            manifest["files"].append(dict(category=category, file=name))
        (folder/MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf8")
        (folder/"填写说明.txt").write_text(
            "按分类编辑 CSV；请用文本编辑器，或在 Excel 导入时把所有列指定为文本。\n"
            "直接双击 CSV 可能使 0017、长地址或日期样字符串被 Excel 改写。\n"
            "对象、字段是阅读提示；层级路径和类型是还原依据。路径为 JSON 数组，数字表示数组序号。\n"
            "string 值直接填写，不加 JSON 引号；integer/number/boolean/null 使用 JSON 写法。\n"
            "object/array 是容器，值必须留空；删除容器时同时删除其所有子行。\n"
            "新增行须填写唯一的层级路径；数组序号从 0 连续编号。嵌套排版、样式、趋势均可填写。\n"
            "表单目录.json 登记全部分类文件；新增分类文件须登记，未登记 CSV 会报错而非静默丢弃。\n"
            "导入仅重建需求，不代表编译、离线仿真或现场验收通过。XLSX 只在主动请求时生成。\n",
            encoding="utf-8-sig")
        folder.rename(out)
    return {"formDir": str(out)}


def _value(kind, text):
    if kind in ("object", "array"):
        if text:raise ValueError("容器的值必须留空")
        return {} if kind == "object" else []
    if kind == "string":return text
    if kind not in ("integer", "number", "boolean", "null"):
        raise ValueError("未知 JSON 类型：" + kind)
    value = _json(text)
    expected = {"integer":int, "number":float, "boolean":bool, "null":type(None)}[kind]
    if kind == "number" and type(value) is int:
        value = float(value)
    if type(value) is not expected or type(value) is float and not math.isfinite(value):
        raise ValueError("值与类型不符：" + kind)
    return value


def read_form(directory) -> dict:
    """Reconstruct complete JSON, rejecting missing files, duplicates and orphan nodes."""
    root = Path(directory).resolve(strict=True)
    manifest = _json((root/MANIFEST).read_text("utf-8-sig"))
    if manifest.get("schema") != FORMAT or not isinstance(manifest.get("files"), list):
        raise ValueError("未知表单目录格式")
    nodes = {};registered = set()
    csv.field_size_limit(16*1024*1024)
    for entry in manifest["files"]:
        name = entry["file"]
        if not isinstance(name, str) or Path(name).name != name or "/" in name or "\\" in name or not name.endswith(".csv"):
            raise ValueError("分类文件名必须为目录内 CSV")
        file = (root/name).resolve(strict=True)
        if file.parent != root or name.casefold() in registered:
            raise ValueError("分类文件越界或重复")
        registered.add(name.casefold())
        with file.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != HEADERS:raise ValueError("分类表头不符：" + name)
            for line, row in enumerate(reader, 2):
                try:
                    if None in row or any(v is None for v in row.values()):raise ValueError("列数不符")
                    path = _json(row["层级路径"])
                    if (not isinstance(path, list) or not path or type(path[0]) is not str or
                        any(type(p) not in (str, int) or type(p) is int and p < 0 for p in path)):
                        raise ValueError("层级路径须为非空键/序号数组")
                    key = tuple(path)
                    if key in nodes:raise ValueError("层级路径重复")
                    nodes[key] = _value(row["类型"], row["值"])
                except (ValueError, TypeError, OverflowError) as exc:
                    raise ValueError(f"{name}:{line}：{exc}") from exc
    if {p.name.casefold() for p in root.glob("*.csv")} != registered:
        raise ValueError("存在未登记分类 CSV")
    result = {}
    # Attach parents before children; rows can be sorted freely by engineers.
    for key in sorted(nodes, key=lambda k:(len(k), tuple((0, p) if type(p) is int else (1, p) for p in k))):
        value = nodes[key];parent = result if len(key) == 1 else nodes.get(key[:-1])
        leaf = key[-1]
        if isinstance(parent, dict) and type(leaf) is str:
            parent[leaf] = value
        elif isinstance(parent, list) and type(leaf) is int and leaf == len(parent):
            parent.append(value)
        else:raise ValueError("缺少父容器、键类型不符或数组序号不连续：" + _dump(list(key)))
    order = manifest.get("keyOrder", [])
    if not isinstance(order, list) or any(type(k) is not str for k in order):raise ValueError("项目字段顺序无效")
    return {k:result[k] for k in dict.fromkeys([*order, *result]) if k in result}


def write_review_xlsx(request: dict, path, *, tables=None, attachment="requirements.json") -> dict:
    """Explicit-only readable OOXML review export; inline text prevents formula execution."""
    _check(request)
    out = Path(path).resolve()
    if out.exists() or out.suffix.lower() != ".xlsx":raise ValueError("请指定新的 XLSX 文件")
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package = "http://schemas.openxmlformats.org/package/2006/relationships"
    content = "http://schemas.openxmlformats.org/package/2006/content-types"
    def xml(node):return ET.tostring(node, encoding="utf-8", xml_declaration=True)
    workbook = ET.Element("workbook", xmlns=main, attrib={"xmlns:r":rel})
    sheets = ET.SubElement(workbook, "sheets")
    relationships = ET.Element("Relationships", xmlns=package)
    types = ET.Element("Types", xmlns=content)
    ET.SubElement(types, "Default", Extension="rels", ContentType="application/vnd.openxmlformats-package.relationships+xml")
    ET.SubElement(types, "Default", Extension="xml", ContentType="application/xml")
    ET.SubElement(types, "Override", PartName="/xl/workbook.xml", ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    ET.SubElement(types, "Override", PartName="/xl/styles.xml", ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml")
    entries = {};used = set()
    groups = (list(_groups(request)) or [("项目", [])]) if tables is None else [(k,v[1]) for k,v in tables.items()]
    for i, (category, rows) in enumerate(groups, 1):
        name = re.sub(r"[\[\]:*?/\\\x00-\x1f]", "_", category).strip("'")[:26] or "分类"
        base = name;serial = 1
        while name.casefold() in used:
            name = f"{base[:24]}-{serial}";serial += 1
        used.add(name.casefold())
        ET.SubElement(sheets, "sheet", name=name, sheetId=str(i), attrib={"r:id":f"rId{i}"})
        ET.SubElement(relationships, "Relationship", Id=f"rId{i}", Type=rel+"/worksheet", Target=f"worksheets/sheet{i}.xml")
        ET.SubElement(types, "Override", PartName=f"/xl/worksheets/sheet{i}.xml", ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        sheet = ET.Element("worksheet", xmlns=main)
        view = ET.SubElement(ET.SubElement(sheet, "sheetViews"), "sheetView", workbookViewId="0")
        ET.SubElement(view, "pane", ySplit="1", topLeftCell="A2", activePane="bottomLeft", state="frozen")
        cols = ET.SubElement(sheet, "cols")
        heads=HEADERS if tables is None else tables[category][0]
        widths=(22,65,24,13,70) if tables is None else tables[category][2]
        if not 1<=len(heads)==len(widths)<=26:raise ValueError("表格列数不符")
        for c, width in enumerate(widths, 1):
            ET.SubElement(cols, "col", min=str(c), max=str(c), width=str(width), customWidth="1")
        data = ET.SubElement(sheet, "sheetData");count = 0
        for values in [heads, *rows]:
            # Split oversized cells into continuation rows instead of truncating JSON.
            values = [re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", lambda m:f"\\u{ord(m[0]):04x}", str(v)) for v in values]
            parts = max(1, max((len(v)+179)//180 for v in values))
            for part in range(parts):
                count += 1
                if count > 1048576:raise ValueError("分类超过 XLSX 单表行数限制")
                chunks = [v[part*180:(part+1)*180] for v in values]
                lines = max(sum(max(1, (sum(2 if ord(c) > 127 else 1 for c in line)+width-1)//width)
                                for line in text.split("\n")) for text, width in zip(chunks, widths))
                height = min(409, max(30, lines*16+8)) if count > 1 else 26
                row = ET.SubElement(data, "row", r=str(count), ht=str(height), customHeight="1")
                for c, value in enumerate(values):
                    cell = ET.SubElement(row, "c", r=f"{chr(65+c)}{count}", t="inlineStr", s="1" if count == 1 else "0")
                    text = ET.SubElement(ET.SubElement(cell, "is"), "t", attrib={"{http://www.w3.org/XML/1998/namespace}space":"preserve"})
                    text.text = chunks[c]
        ET.SubElement(sheet, "autoFilter", ref=f"A1:{chr(64+len(heads))}{count}")
        entries[f"xl/worksheets/sheet{i}.xml"] = xml(sheet)
    ET.SubElement(relationships, "Relationship", Id="styles", Type=rel+"/styles", Target="styles.xml")
    styles = ('<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="'+main+'">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
        '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF245C57"/><bgColor indexed="64"/></patternFill></fill></fills>'
        '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
        '<cellXfs count="2"><xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
        '<xf numFmtId="49" fontId="1" fillId="2" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    rootrels = ET.Element("Relationships", xmlns=package)
    ET.SubElement(rootrels, "Relationship", Id="rId1", Type=rel+"/officeDocument", Target="xl/workbook.xml")
    if __package__:from . import provenance
    else:import provenance
    provenance.workbook(entries,types,rootrels)
    entries.update({"[Content_Types].xml":xml(types), "_rels/.rels":xml(rootrels),
                    "xl/workbook.xml":xml(workbook), "xl/_rels/workbook.xml.rels":xml(relationships), "xl/styles.xml":styles.encode()})
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        temp = Path(tmp)/"review.xlsx"
        with ZipFile(temp, "w", ZIP_DEFLATED) as z:
            for name, payload in entries.items():z.writestr(name, payload)
            # Exact machine-readable JSON supplements the readable category worksheets.
            z.writestr(attachment, _dump(request).encode("utf8"))
        temp.rename(out)
    return {"excel":str(out)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write-form", "read-form", "xlsx"))
    parser.add_argument("--request", type=Path)
    parser.add_argument("--dest", type=Path)
    parser.add_argument("--directory", type=Path)
    args = parser.parse_args()
    if args.mode == "read-form":
        if not args.directory:parser.error("read-form 需要 --directory")
        result = read_form(args.directory)
        if args.dest:
            with args.dest.open("x", encoding="utf8") as f:f.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    else:
        if not args.request or not args.dest:parser.error("需要 --request 和 --dest")
        request = _json(args.request.read_text("utf-8-sig"))
        result = (write_form if args.mode == "write-form" else write_review_xlsx)(request, args.dest)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":main()
