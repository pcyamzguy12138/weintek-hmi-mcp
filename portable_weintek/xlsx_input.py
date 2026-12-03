# Source: pcyamzguy12138/weintek-hmi-mcp
"""Editable classified XLSX requirements, using only the Python standard library.

write(request, path) creates a new workbook and returns {excel, sheets, rows}.
read(path) reconstructs the complete JSON requirement from actual cell values.
Columns follow the CSV form: 对象, 层级路径, 字段, 类型, 值. Paths and explicit
JSON types control reconstruction; 对象 is a reading hint, 字段 must agree with
the path. No complete-request JSON attachment/cache is written or consulted.
The hidden registry contains only version, category membership and root order.
With word controls, v2 uses editable binding, ordered state and image sheets.

All exported cells are literal text. Actual cell formulas, active/external
relationships, macros, embedded binaries, duplicate paths/cells/sheets/parts,
orphan nodes, array gaps, unsafe XML and ambiguous values are rejected.
Literal string values such as == or =plain-text remain strings, not formulas.
Do not rename/delete registered sheets without updating the hidden registry.
Editing a scalar's 值 changes the reconstructed request. New children require
unique paths, an existing container, and contiguous zero-based array indices.
This is input transport, not native-engine or device acceptance validation.
"""
import json
import copy
import math
from pathlib import Path, PurePosixPath
import posixpath
import re
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile

if __package__:from . import engineering_tables as nt,word_state_sheets as ws
else:import engineering_tables as nt,word_state_sheets as ws

ft=nt.features()
SHEET_SPECS={**nt.SHEETS,**ft.SHEETS,**ws.SHEETS}

FORMAT = "weintek-editable-xlsx/1"
REGISTRY = "_工程表单"
HEADERS = ["对象", "层级路径", "字段", "类型", "值"]
META = {"schema", "母版", "项目名", "来源窗口"}
KINDS = {dict: "object", list: "array", str: "string", int: "integer",
         float: "number", bool: "boolean", type(None): "null"}
CHOICES = '"object,array,string,integer,number,boolean,null"'
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
Q = "{" + MAIN + "}"
MAX_FILE, MAX_PART, MAX_TOTAL = 32 * 1024**2, 16 * 1024**2, 64 * 1024**2
MAX_ROWS, MAX_DEPTH = 50000, 64
BAD_KEYS = {"__proto__", "prototype", "constructor"}
ESCAPE = re.compile(r"_x([0-9a-fA-F]{4})_")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("重复 JSON 键：" + key)
        result[key] = value
    return result


def _json(value):
    def invalid(token):
        raise ValueError("不允许非有限数：" + token)
    return json.loads(value, object_pairs_hook=_unique, parse_constant=invalid)


def _dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _safe_text(value):
    for char in value:
        code = ord(char)
        if (code < 32 and char not in "\t\n\r" or 0xd800 <= code <= 0xdfff
                or code & 0xffff in (0xfffe, 0xffff)):
            raise ValueError("单元格包含不安全或无效的 Unicode 字符")
    if len(value.encode("utf-16le")) // 2 > 32767:
        raise ValueError("单元格超过 Excel 的 32767 字符限制，不能截断需求")
    return value


def _key(value):
    if type(value) is not str or value in BAD_KEYS:
        raise ValueError("对象键不是安全字符串")
    _safe_text(value)
    return value


def _encode(value):
    _safe_text(value)
    return ESCAPE.sub(lambda m: "_x005F_" + m[0][1:], value).replace("\r", "_x000D_")


def _decode(value):
    value = ESCAPE.sub(lambda m: chr(int(m[1], 16)), value)
    try:
        value = value.encode("utf-16le", "surrogatepass").decode("utf-16le")
    except UnicodeError as exc:
        raise ValueError("无效的单元格 Unicode 转义") from exc
    return _safe_text(value)


def _nodes(value, path, label="", ancestors=()):
    if len(path) > MAX_DEPTH or type(value) not in KINDS:
        raise ValueError("需求嵌套过深或包含非 JSON 类型")
    kind = KINDS[type(value)]
    if isinstance(value, (dict, list)):
        if id(value) in ancestors:
            raise ValueError("需求包含循环引用")
        ancestors = (*ancestors, id(value))
        shown = ""
    else:
        if type(value) is float and not math.isfinite(value):
            raise ValueError("不允许非有限数")
        shown = value if kind == "string" else _dump(value)
    yield [label, _dump(path), str(path[-1]), kind, shown]
    if isinstance(value, (dict, list)):
        children = value.items() if isinstance(value, dict) else enumerate(value)
        for key, child in children:
            if isinstance(value, dict):
                _key(key)
            name = label
            if isinstance(child, dict):
                name = next((child[k] for k in ("名称", "窗口", "表名", "设备名", "标题")
                             if isinstance(child.get(k), str)), label)
            yield from _nodes(child, [*path, key], name, ancestors)


def _groups(request):
    if type(request) is not dict:
        raise ValueError("需求须为 JSON 对象")
    for key in request:
        _key(key)
    metadata = [k for k in request if k in META]
    groups = []
    if metadata:
        groups.append(("项目", metadata))
    groups.extend((k, [k]) for k in request if k not in META)
    return groups or [("项目", [])]


def _xml(node):
    return ET.tostring(node, encoding="utf-8", xml_declaration=True)


def _worksheet(rows, registry=False, custom=None):
    sheet = ET.Element("worksheet", xmlns=MAIN)
    view = ET.SubElement(ET.SubElement(sheet, "sheetViews"), "sheetView", workbookViewId="0")
    ET.SubElement(view, "pane", ySplit="1", topLeftCell="A2", activePane="bottomLeft", state="frozen")
    cols = ET.SubElement(sheet, "cols")
    widths = SHEET_SPECS[custom][1] if custom else (24, 66, 24, 14, 72) if not registry else (28, 45, 60, 12)
    if custom==nt.ROWS and rows[0]==nt.FULL_PAGE_SHEETS[nt.ROWS][0]:widths=nt.FULL_PAGE_SHEETS[nt.ROWS][1]
    if custom==nt.POINTS:widths=nt.point_columns("占用字数" in rows[0])[1]
    for i, width in enumerate(widths, 1):
        col=ET.SubElement(cols, "col", min=str(i), max=str(i), width=str(width), customWidth="1")
        if custom==nt.POINTS and rows[0][i-1]=="地址":col.set("style","0")
    data = ET.SubElement(sheet, "sheetData")
    for index, values in enumerate(rows, 1):
        if index > MAX_ROWS:
            raise ValueError("分类表超过受支持行数")
        strings = [str(v) for v in values]
        lines = max((max(1, len(t) // max(1, int(widths[i] * .65)) + t.count("\n") + 1)
                     for i, t in enumerate(strings)), default=1)
        height=26 if index==1 else 32 if custom==ws.ART else min(240,max(30,lines*16+8))
        row = ET.SubElement(data, "row", r=str(index), ht=str(height), customHeight="1")
        for col, value in enumerate(strings):
            style = "1" if index == 1 else "0" if registry or custom or col in (1, 3, 4) else "2"
            cell = ET.SubElement(row, "c", r=f"{chr(65 + col)}{index}", t="inlineStr", s=style)
            t = ET.SubElement(ET.SubElement(cell, "is"), "t", attrib={"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
            t.text = _encode(value)
    if not registry:
        ET.SubElement(sheet, "autoFilter", ref=f"A1:{chr(64+len(widths))}{len(rows)}")
    if not registry and not custom:
        validations = ET.SubElement(sheet, "dataValidations", count="1")
        validation = ET.SubElement(validations, "dataValidation", type="list", allowBlank="0",
                                   showErrorMessage="1", sqref="D2:D1048576", errorStyle="stop")
        ET.SubElement(validation, "formula1").text = CHOICES
    return _xml(sheet)


def write(request, path, *, word_state_tables=False, engineering_tables=False, feature_tables=False):
    """Create an editable workbook, refusing overwrite and unsafe JSON values."""
    out = Path(path).resolve()
    if out.suffix.lower() != ".xlsx" or out.exists():
        raise ValueError("请指定新的 XLSX 文件")
    projected,special=ws.project(request,force=word_state_tables)
    if special:
        check={k:[(i,list(map(str,r))) for i,r in enumerate(v,2)] for k,v in special.items()}
        if ws.restore(copy.deepcopy(projected),check)!=request:raise ValueError("多态工作簿不能无损表达该需求")
    text_words=any("占用字数" in r for r in projected.get("点位",[]))
    if engineering_tables or feature_tables:
        before=projected;projected,native=nt.split(before,extended=feature_tables,text_words=text_words)
        check={k:[(i,list(map(str,r))) for i,r in enumerate(v,2)] for k,v in native.items()}
        if nt.restore(projected,check,extended=feature_tables,text_words=text_words)!=before:raise ValueError("工程工作簿不能无损表达该需求")
        special={**native,**(special or {})}
    if feature_tables:
        before=projected;projected,business=ft.split(before)
        check={k:[(i,list(map(str,r))) for i,r in enumerate(v,2)] for k,v in business.items()}
        if ft.restore(projected,check)!=before:raise ValueError("业务表不能无损表达该需求")
        special={**special,**business}
    groups = _groups(projected)
    if len(groups)+(len(special) if special else 0) > 64:
        raise ValueError("分类超过 64 个")
    version=nt.FULL_XLSX if feature_tables else nt.XLSX if engineering_tables else ws.FORMAT if special else FORMAT
    tables, registry, row_count = [], [["格式",version], ["字段顺序", _dump(list(projected))], ["分类", "工作表", "根字段"]], 0
    total_budget = 0
    for index, (category, roots) in enumerate(groups, 1):
        safe = re.sub(r"[\[\]:*?/\\\x00-\x1f]", "_", category).strip("'")[:24] or "分类"
        name = f"{index:02d}-{safe}"
        rows, sheet_budget = [HEADERS], 1024
        for root in roots:
            for node in _nodes(projected[root], [root]):
                row_count += 1
                if row_count > MAX_ROWS - 64:
                    raise ValueError("需求节点超过受支持数量")
                for value in node:
                    _safe_text(value)
                budget = 512 + sum(len(_encode(value).encode("utf-8")) * 5 for value in node)
                sheet_budget += budget
                total_budget += budget
                if sheet_budget > MAX_PART or total_budget > MAX_TOTAL:
                    raise ValueError("需求表格超过安全大小限制")
                rows.append(node)
        registry.append([category, name, _dump(roots)])
        tables.append((name, rows))
    if special:
        specs={**SHEET_SPECS,**nt.FULL_PAGE_SHEETS} if feature_tables else SHEET_SPECS
        specs={**specs,nt.POINTS:nt.point_columns(text_words)}
        for name,rows in special.items():
            registry.append([name,name,"[]"])
            tables.append((name,[specs[name][0],*rows]))
            row_count+=len(rows)
        if row_count>MAX_ROWS:raise ValueError("需求工作表超过受支持行数")
        first=(*nt.SHEETS,*ft.SHEETS,ws.CONTROLS,ws.STATES)
        tables=[t for t in tables if t[0] in first]+[t for t in tables if t[0] not in first]
    workbook = ET.Element("workbook", xmlns=MAIN, attrib={"xmlns:r": REL})
    ET.SubElement(ET.SubElement(workbook, "bookViews"), "workbookView", activeTab="1", firstSheet="1")
    sheets = ET.SubElement(workbook, "sheets")
    relationships = ET.Element("Relationships", xmlns=PKG)
    types = ET.Element("Types", xmlns=CT)
    ET.SubElement(types, "Default", Extension="rels", ContentType="application/vnd.openxmlformats-package.relationships+xml")
    ET.SubElement(types, "Default", Extension="xml", ContentType="application/xml")
    ET.SubElement(types, "Override", PartName="/xl/workbook.xml", ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    ET.SubElement(types, "Override", PartName="/xl/styles.xml", ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml")
    entries = {}
    for index, (name, rows) in enumerate([(REGISTRY, registry), *tables], 1):
        attrs = dict(name=name, sheetId=str(index), attrib={"r:id": f"rId{index}"})
        if index == 1:
            attrs["state"] = "hidden"
        ET.SubElement(sheets, "sheet", **attrs)
        target = f"worksheets/sheet{index}.xml"
        ET.SubElement(relationships, "Relationship", Id=f"rId{index}", Type=REL + "/worksheet", Target=target)
        ET.SubElement(types, "Override", PartName="/xl/" + target, ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        entries["xl/" + target] = _worksheet(rows,index==1,name if special and name in special else None)
    ET.SubElement(relationships, "Relationship", Id="styles", Type=REL + "/styles", Target="styles.xml")
    root_rels = ET.Element("Relationships", xmlns=PKG)
    ET.SubElement(root_rels, "Relationship", Id="rId1", Type=REL + "/officeDocument", Target="xl/workbook.xml")
    styles = ('<styleSheet xmlns="' + MAIN + '"><fonts count="3">'
              '<font><sz val="11"/><color rgb="FF164F88"/><name val="Calibri"/></font>'
              '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
              '<font><sz val="11"/><color rgb="FF616B75"/><name val="Calibri"/></font></fonts>'
              '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FF245C57"/><bgColor indexed="64"/></patternFill></fill></fills>'
              '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="3">'
              + ''.join(f'<xf numFmtId="49" fontId="{i}" fillId="{2 if i == 1 else 0}" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>' for i in range(3))
              + '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    if __package__:from . import provenance
    else:import provenance
    provenance.workbook(entries,types,root_rels)
    entries.update({"[Content_Types].xml": _xml(types), "_rels/.rels": _xml(root_rels),
                    "xl/workbook.xml": _xml(workbook), "xl/_rels/workbook.xml.rels": _xml(relationships),
                    "xl/styles.xml": styles.encode("utf-8")})
    if any(len(v) > MAX_PART for v in entries.values()) or sum(map(len, entries.values())) > MAX_TOTAL:
        raise ValueError("生成的表格超过安全大小限制")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temp:
        file = Path(temp) / "form.xlsx"
        with ZipFile(file, "w", ZIP_DEFLATED) as arc:
            for name, payload in entries.items():
                arc.writestr(name, payload)
        if file.stat().st_size > MAX_FILE:
            raise ValueError("生成的 XLSX 超过安全大小限制")
        # Exclusive destination creation prevents accidental or racing overwrites.
        with out.open("xb") as destination, file.open("rb") as source:
            try:
                while chunk := source.read(1024**2):
                    destination.write(chunk)
            except BaseException:
                destination.close()
                out.unlink(missing_ok=True)
                raise
    return dict(excel=str(out), sheets=len(tables), rows=row_count)


def _parse_xml(raw):
    if (len(raw) > MAX_PART or b"\0" in raw or b"<!DOCTYPE" in raw.upper()
            or b"<!ENTITY" in raw.upper()):
        raise ValueError("不允许不安全或非 UTF-8 的 XML")
    try:
        return ET.fromstring(raw.decode("utf-8-sig"))
    except (ET.ParseError, UnicodeError) as exc:
        raise ValueError("XLSX XML 无效") from exc


def _static_range(value):
    if not value or any(char in value for char in "()[]=\r\n"):
        return False
    sheet = r"(?:'(?:[^']|'')+'|[A-Za-z_\u0080-\uffff][A-Za-z0-9_ .\u0080-\uffff-]*)!"
    cell = r"\$?[A-Z]{1,3}\$?[1-9][0-9]*"
    area = rf"(?:{cell}(?::{cell})?|\$?[1-9][0-9]*:\$?[1-9][0-9]*|\$?[A-Z]{{1,3}}:\$?[A-Z]{{1,3}})"
    return bool(re.fullmatch(rf"{sheet}{area}(?:,{sheet}{area})*", value))


def _target(base, target):
    if not isinstance(target, str):
        raise ValueError("关系目标缺失")
    target = unquote(target)
    uri = urlsplit(target)
    if uri.scheme or uri.netloc or uri.query or uri.fragment or "\\" in target or "\0" in target:
        raise ValueError("不允许外部或不安全关系目标")
    resolved = posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(base, target))
    if resolved == ".." or resolved.startswith("../"):
        raise ValueError("关系目标越界")
    return resolved


def _string(node):
    values = []
    for child in node:
        if child.tag == Q + "t":
            values.append(child.text or "")
        elif child.tag == Q + "r":
            texts = child.findall(Q + "t")
            if len(texts) != 1 or any(v.tag not in (Q + "rPr", Q + "t") for v in child):
                raise ValueError("不支持的富文本单元格")
            values.append(texts[0].text or "")
        else:
            raise ValueError("不支持的字符串内容")
    return _decode("".join(values))


def _cells(sheet, shared, columns, literal_columns=()):
    if sheet.tag != Q + "worksheet" or len(sheet.findall(Q + "sheetData")) != 1:
        raise ValueError("不是支持的工作表")
    forbidden = {"f", "formula", "formula2", "hyperlink", "oleObject", "control", "legacyDrawing", "extLst"}
    for node in sheet.iter():
        local = node.tag.rsplit("}", 1)[-1]
        if local in forbidden:
            raise ValueError("不允许公式、链接或活动内容")
        if local == "formula1" and node.text != CHOICES:
            raise ValueError("不允许非静态类型选项公式")
    rows, seen, count = {}, set(), 0
    for row in sheet.find(Q + "sheetData"):
        if row.tag != Q + "row" or not re.fullmatch(r"[1-9][0-9]{0,6}", row.get("r", "")):
            raise ValueError("工作表行号无效")
        index = int(row.get("r"))
        if index > 1048576 or index in rows:
            raise ValueError("行号重复或越界")
        values = [""] * columns
        rows[index] = values
        for cell in row:
            ref = cell.get("r", "")
            match = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", ref)
            if cell.tag != Q + "c" or not match or int(match[2]) != index or ref in seen:
                raise ValueError("单元格地址无效或重复")
            seen.add(ref)
            count += 1
            if count > MAX_ROWS * columns:
                raise ValueError("单元格过多")
            kind = cell.get("t", "n")
            vs, inline = cell.findall(Q + "v"), cell.findall(Q + "is")
            if len(vs) > 1 or len(inline) > 1:
                raise ValueError("单元格存在重复值")
            raw = vs[0].text or "" if vs else ""
            if kind == "inlineStr" and len(inline) == 1 and not vs:
                value = _string(inline[0])
            elif kind == "s" and len(vs) == 1 and not inline:
                if not re.fullmatch(r"0|[1-9][0-9]*", raw) or int(raw) >= len(shared):
                    raise ValueError("共享字符串索引无效")
                value = shared[int(raw)]
            elif kind == "b" and not inline and raw in ("0", "1"):
                value = "true" if raw == "1" else "false"
            elif kind in ("n", "str") and not inline:
                value = _decode(raw)
                if kind == "n" and raw and (type(_json(raw)) not in (int, float)):
                    raise ValueError("数值单元格内容无效")
            elif not vs and not inline and kind in ("n", "inlineStr"):
                value = ""
            else:
                raise ValueError("不支持的单元格类型或日期/错误值")
            col = 0
            for char in match[1]:
                col = col * 26 + ord(char) - 64
            if col > columns:
                if value:
                    raise ValueError("表格存在额外数据列")
                continue
            if value and col in literal_columns and kind not in ("inlineStr","s","str"):
                raise ValueError(f"{ref} 地址必须填文字；数字格式不能保留前导零")
            values[col - 1] = value
        if len(rows) > MAX_ROWS:
            raise ValueError("工作表行数过多")
    return [(index, rows[index]) for index in sorted(rows) if any(rows[index])]


def _value(kind, value):
    if kind in ("object", "array"):
        if value:
            raise ValueError("容器的值必须留空")
        return {} if kind == "object" else []
    if kind == "string":
        return value
    if kind not in ("integer", "number", "boolean", "null"):
        raise ValueError("未知 JSON 类型：" + kind)
    parsed = _json(value)
    if kind == "number" and type(parsed) is int:
        parsed = float(parsed)
    expected = {"integer": int, "number": float, "boolean": bool, "null": type(None)}[kind]
    if type(parsed) is not expected or type(parsed) is float and not math.isfinite(parsed):
        raise ValueError("单元格值与类型不符：" + kind)
    return parsed


def read(path, *, with_format=False, source_rows=None):
    """Read actual worksheet cells; reject unsupported/ambiguous active content."""
    p = Path(path).resolve(strict=True)
    if p.suffix.lower() != ".xlsx" or not 0 < p.stat().st_size <= MAX_FILE:
        raise ValueError("需要受支持大小的 XLSX 文件")
    try:
        with ZipFile(p) as arc:
            files, total, part_names = {}, 0, set()
            for entry in arc.infolist():
                name = entry.filename
                if (name.startswith("/") or "\\" in name or any(v in (".", "..") for v in name.split("/"))
                        or not name or name.casefold() in part_names or entry.flag_bits & 1
                        or name != entry.orig_filename or ":" in name
                        or str(PurePosixPath(name)) != name.rstrip("/")
                        or entry.compress_type not in (0, ZIP_DEFLATED)
                        or entry.external_attr >> 16 & 0o170000 == 0o120000 or entry.file_size > MAX_PART):
                    raise ValueError("XLSX 文件项重复、越界、加密或过大")
                part_names.add(name.casefold())
                total += entry.file_size
                if total > MAX_TOTAL or len(files) >= 512:
                    raise ValueError("XLSX 解压大小或文件数超限")
                if entry.is_dir():
                    continue
                if not name.endswith((".xml", ".rels")):
                    raise ValueError("不允许二进制嵌入、宏或旧 JSON 附件")
                files[name.casefold()] = (name, arc.read(entry))
            parsed = {name: _parse_xml(raw) for name, raw in files.values()}
    except (BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise ValueError("XLSX 压缩包无效或不受支持") from exc
    rels = {}
    allowed = {REL + "/officeDocument", REL + "/worksheet", REL + "/styles", REL + "/sharedStrings",
               REL + "/theme", PKG + "/metadata/core-properties", REL + "/extended-properties", REL + "/custom-properties"}
    for name, root in parsed.items():
        if not name.endswith(".rels"):
            continue
        if root.tag != "{" + PKG + "}Relationships":
            raise ValueError("关系文件格式不符")
        base = "" if name == "_rels/.rels" else str(PurePosixPath(name).parent.parent)
        mapping = {}
        for rel in root:
            ident, typ = rel.get("Id"), rel.get("Type")
            target = _target(base, rel.get("Target"))
            if (rel.tag != "{" + PKG + "}Relationship" or not ident or ident in mapping
                    or typ not in allowed or rel.get("TargetMode", "Internal") != "Internal" or target not in parsed):
                raise ValueError("关系重复、外部链接或活动部件不受支持")
            mapping[ident] = (typ, target)
        rels[name] = mapping
    roots = [target for typ, target in rels.get("_rels/.rels", {}).values() if typ == REL + "/officeDocument"]
    if len(roots) != 1:
        raise ValueError("工作簿关系不唯一")
    book_path = roots[0]
    book = parsed[book_path]
    if book.tag != Q + "workbook" or book.find(Q + "externalReferences") is not None:
        raise ValueError("不是受支持的无外部引用工作簿")
    for node in book.iter():
        local = node.tag.rsplit("}", 1)[-1]
        if local == "definedName":
            if (node.get("name") not in ("_xlnm._FilterDatabase", "_xlnm.Print_Area", "_xlnm.Print_Titles")
                    or not _static_range(node.text)):
                raise ValueError("不允许自定义名称、活动公式或非静态范围")
    content_types = parsed.get("[Content_Types].xml")
    if content_types is None or content_types.tag != "{" + CT + "}Types":
        raise ValueError("缺少有效的 XLSX 内容类型目录")
    for node in content_types.iter():
        content = node.get("ContentType", "").lower()
        if any(v in content for v in ("macroenabled", "vba", "oleobject", "activex", "externallink")):
            raise ValueError("不允许宏或活动内容类型")
    book_rels = str(PurePosixPath(book_path).parent / "_rels" / (PurePosixPath(book_path).name + ".rels"))
    relationships = rels.get(book_rels, {})
    shared_parts = [target for typ, target in relationships.values() if typ == REL + "/sharedStrings"]
    if len(shared_parts) > 1:
        raise ValueError("共享字符串部件重复")
    shared = []
    if shared_parts:
        sst = parsed[shared_parts[0]]
        if sst.tag != Q + "sst" or any(n.tag != Q + "si" for n in sst):
            raise ValueError("共享字符串表无效")
        shared = [_string(n) for n in sst]
    sheets_node = book.find(Q + "sheets")
    if sheets_node is None or not 2 <= len(sheets_node) <= 65:
        raise ValueError("工作表数量无效")
    sheets, names, ids, targets = {}, set(), set(), set()
    for sheet in sheets_node:
        name, ident = sheet.get("name", ""), sheet.get("sheetId")
        relation = relationships.get(sheet.get("{" + REL + "}id"))
        if (sheet.tag != Q + "sheet" or not name or name.casefold() in names or not ident or ident in ids
                or relation is None or relation[0] != REL + "/worksheet" or relation[1] in targets):
            raise ValueError("工作表名称、ID 或部件重复/无效")
        names.add(name.casefold());ids.add(ident);targets.add(relation[1])
        sheets[name] = parsed[relation[1]]
    if REGISTRY not in sheets:
        raise ValueError("缺少编辑表单登记页，不能退回读取旧 JSON")
    meta = [row for _, row in _cells(sheets.pop(REGISTRY), shared, 3)]
    if (len(meta) < 4 or meta[0] not in (["格式", FORMAT, ""],["格式",ws.FORMAT,""],["格式",nt.XLSX,""],["格式",nt.FULL_XLSX,""]) or meta[1][0] != "字段顺序"
            or meta[1][2] or meta[2] != ["分类", "工作表", "根字段"]):
        raise ValueError("编辑表单登记格式不符")
    order = _json(meta[1][1])
    if not isinstance(order, list) or any(type(k) is not str for k in order) or len(set(order)) != len(order):
        raise ValueError("根字段顺序重复或无效")
    registered, roots, nodes, node_count = set(), set(), {}, 0
    version=meta[0][1];special={} if version!=FORMAT else None;text_words=False
    specs={**SHEET_SPECS,**nt.FULL_PAGE_SHEETS} if version==nt.FULL_XLSX else {**nt.SHEETS,**ws.SHEETS} if version==nt.XLSX else ws.SHEETS
    for category, name, root_json in meta[3:]:
        root_keys = _json(root_json)
        if (not category or name not in sheets or name in registered or not isinstance(root_keys, list)
                or any(type(k) is not str for k in root_keys) or len(set(root_keys)) != len(root_keys)):
            raise ValueError("分类登记缺失、重复或无效")
        for key in root_keys:
            _key(key)
            if key in roots:
                raise ValueError("根字段在多个分类中重复")
            roots.add(key)
        registered.add(name)
        if special is not None and name in specs:
            headers=specs[name][0]
            if name==nt.POINTS:
                rows=_cells(sheets[name],shared,len(headers)+1,(headers.index("地址")+1,))
                text_words=bool(rows and rows[0][1]==nt.point_columns(True)[0])
                if text_words:headers=nt.point_columns(True)[0]
                else:
                    if any(row[-1] for _,row in rows):raise ValueError("工程点表有未定义的列")
                    rows=[(i,row[:-1]) for i,row in rows]
            else:
                rows=_cells(sheets[name],shared,len(headers))
                if name==nt.PAGES and rows and rows[0][1]==headers[:-1]+[""]:
                    if any(r[-1] for _,r in rows[1:]):raise ValueError("页面定义的工段列缺少表头")
                    rows[0]=(1,headers)
            if category!=name or root_keys or not rows or rows[0]!=(1,headers):raise ValueError("分类表头或登记不符："+name)
            if source_rows is not None:source_rows[name]=[(n,dict(zip(headers,r))) for n,r in rows[1:]]
            special[name]=rows[1:];node_count+=len(rows)-1
            if node_count>MAX_ROWS:raise ValueError("需求节点过多")
            continue
        rows = _cells(sheets[name], shared, 5)
        if not rows or rows[0][0] != 1 or rows[0][1] != HEADERS:
            raise ValueError("分类表头不符：" + name)
        for line, row in rows[1:]:
            try:
                path = _json(row[1])
                if (not isinstance(path, list) or not 1 <= len(path) <= MAX_DEPTH or type(path[0]) is not str
                        or path[0] not in root_keys or any(type(v) not in (str, int) or type(v) is int and v < 0 for v in path)):
                    raise ValueError("层级路径无效或超出所属分类")
                for value in path:
                    if type(value) is str:
                        _key(value)
                if row[2] != str(path[-1]):
                    raise ValueError("字段提示与层级路径不一致，请同时修改路径")
                key = tuple(path)
                if source_rows is not None:source_rows.setdefault("_paths",{})[key]=(name,line)
                if key in nodes:
                    raise ValueError("层级路径重复")
                nodes[key] = _value(row[3], row[4])
                node_count += 1
                if node_count > MAX_ROWS:
                    raise ValueError("需求节点过多")
            except (ValueError, TypeError, OverflowError) as exc:
                raise ValueError(f"{name}:{line}：{exc}") from exc
    if registered != set(sheets) or set(order) != roots:
        raise ValueError("存在未登记工作表或根字段登记不一致")
    result = {}
    # v4 preserves adjacent object fields in their emitted worksheet order. This matters
    # for embedded artwork in the signed HTML. Array children still follow numeric indices.
    def node_order(path):
        return len(path),tuple((0,v) if type(v) is int else (1,"" if version==nt.FULL_XLSX else v) for v in path)
    for path in sorted(nodes,key=node_order):
        parent = result if len(path) == 1 else nodes.get(path[:-1])
        value, key = nodes[path], path[-1]
        if type(parent) is dict and type(key) is str:
            parent[key] = value
        elif type(parent) is list and type(key) is int and key == len(parent):
            parent.append(value)
        else:
            raise ValueError("缺少父容器、键类型错误或数组序号不连续：" + _dump(list(path)))
    if set(result) != roots:
        raise ValueError("分类的根容器行缺失")
    result={k:result[k] for k in order}
    if version==nt.FULL_XLSX:
        result=ft.restore(result,{k:special.pop(k) for k in ft.SHEETS if k in special})
    if version in (nt.XLSX,nt.FULL_XLSX):
        result=nt.restore(result,{k:v for k,v in special.items() if k in nt.SHEETS},extended=version==nt.FULL_XLSX,text_words=text_words)
        special={k:v for k,v in special.items() if k in ws.SHEETS} or None
        if special is None and any(ws.LINK in r for p in result["页面"] for r in p["行"]):
            raise ValueError("页面引用了缺失的多态分类表")
    request=ws.restore(result,special) if special is not None else result
    return (request,version) if with_format else request
