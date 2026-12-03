# Source: pcyamzguy12138/weintek-hmi-mcp
"""Stored table summaries: CSV/TSV and OOXML without third-party dependencies.

Legacy OLE XLS is parsed only if optional xlrd is installed; otherwise the
result explicitly contains string candidates, not invented row/column counts.
Formulas are reported as formulas, never executed. No mojibake repair rewrites
the evidence. XLSX sparse cell references retain their real column positions.
"""
import csv
import importlib.util
import io
from pathlib import PurePosixPath
import posixpath
import re
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile

if __package__:
    from . import file_audit_core as core
else:
    import file_audit_core as core

Q = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
MAX_TABLE = 32 * 1024**2


def _shown(value):
    text = str(value) if value is not None else ""
    return text[:4096]


def _decode(data):
    if data.startswith((b"\xff\xfe\0\0", b"\0\0\xfe\xff")):
        return data.decode("utf-32"), "utf-32"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16"), "utf-16"
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding), encoding
        except UnicodeError:
            continue
    return data.decode("utf-8", errors="replace"), "utf-8-replacement"


def _csv(data, name, limit):
    text, encoding = _decode(data)
    if "\0" in text:
        raise ValueError("NUL bytes: not a supported decoded delimited-text file")
    if name.lower().endswith(".tsv"):
        dialect = csv.excel_tab
    else:
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
    old = csv.field_size_limit()
    csv.field_size_limit(1024**2)
    count, width, preview, header = 0, 0, [], []
    clipped = False
    try:
        for row in csv.reader(io.StringIO(text, newline=""), dialect):
            count += 1
            if count > 1000000 or len(row) > 16384:
                raise ValueError("table exceeds row/column audit bounds")
            width = max(width, len(row))
            if count == 1:
                header = [_shown(v) for v in row[:128]]
            if len(preview) < min(limit, 20):
                clipped |= any(len(v) > 4096 for v in row[:128]) or len(row) > 128
                preview.append([_shown(v) for v in row[:128]])
    finally:
        csv.field_size_limit(old)
    return [dict(path=name, kind="csv" if not name.lower().endswith(".tsv") else "tsv", status="decoded",
                 rows=count, columns=width, headers=header, preview=preview,
                 preview_truncated=count > len(preview) or clipped, encoding=encoding,
                 notes=["literal stored text; no formulas evaluated or heuristic text repair"])]


def _xml(raw):
    if len(raw) > 16 * 1024**2 or b"\0" in raw or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("unsafe, oversized or unsupported XML encoding")
    try:
        return ET.fromstring(raw.decode("utf-8-sig"))
    except (ET.ParseError, UnicodeError) as exc:
        raise ValueError("malformed OOXML part") from exc


def _string(node):
    pieces = []
    for part in node:
        if part.tag == Q + "t":
            pieces.append(part.text or "")
        elif part.tag == Q + "r":
            pieces.extend(t.text or "" for t in part.findall(Q + "t"))
    value = re.sub(r"_x([0-9a-fA-F]{4})_", lambda m: chr(int(m[1], 16)), "".join(pieces))
    return value.encode("utf-16le", "surrogatepass").decode("utf-16le")


def _target(base, value):
    if not isinstance(value, str):
        raise ValueError("missing workbook part target")
    value = unquote(value)
    uri = urlsplit(value)
    if uri.scheme or uri.netloc or uri.query or uri.fragment or "\\" in value:
        raise ValueError("external or unsafe workbook part target")
    target = posixpath.normpath(value.lstrip("/") if value.startswith("/") else posixpath.join(base, value))
    if target == ".." or target.startswith("../"):
        raise ValueError("workbook part escapes archive root")
    return target


def _xlsx(data, name, limit, *, row_sink=None):
    with ZipFile(io.BytesIO(data)) as arc:
        parts, total = {}, 0
        for info in arc.infolist():
            key = info.filename
            if (key in parts or key.startswith("/") or "\\" in key or ".." in key.split("/")
                    or str(PurePosixPath(key)) != key.rstrip("/") or info.flag_bits & 1
                    or info.file_size > 16 * 1024**2):
                raise ValueError("unsafe, duplicate or oversized ZIP member")
            total += info.file_size
            if total > 64 * 1024**2 or len(parts) > 512:
                raise ValueError("workbook exceeds ZIP audit limits")
            if not info.is_dir():
                parts[key] = info
        def read(key):
            if key not in parts:
                raise ValueError("referenced OOXML part is missing")
            return _xml(arc.read(parts[key]))
        def rels(key, base):
            root = read(key)
            if root.tag != PKG + "Relationships":
                raise ValueError("invalid OOXML relationships")
            result, external = {}, 0
            for node in root:
                ident = node.get("Id")
                if not ident or ident in result:
                    raise ValueError("duplicate relationship ID")
                if node.get("TargetMode") == "External":
                    external += 1
                    continue
                result[ident] = (node.get("Type"), _target(base, node.get("Target")))
            return result, external
        root_rels, external = rels("_rels/.rels", "")
        books = [target for typ, target in root_rels.values() if typ == REL + "/officeDocument"]
        if len(books) != 1:
            raise ValueError("workbook part is absent or ambiguous")
        book = books[0]
        base = str(PurePosixPath(book).parent)
        relationships, count_external = rels(str(PurePosixPath(base) / "_rels" / (PurePosixPath(book).name + ".rels")), base)
        external += count_external
        shared_targets = [target for typ, target in relationships.values() if typ == REL + "/sharedStrings"]
        if len(shared_targets) > 1:
            raise ValueError("duplicate shared-string parts")
        shared = []
        if shared_targets:
            root = read(shared_targets[0])
            shared = [_string(v) for v in root.findall(Q + "si")]
        sheets = read(book).find(Q + "sheets")
        if sheets is None or len(sheets) > 128:
            raise ValueError("unsupported worksheet list")
        results, seen_names, seen_parts = [], set(), set()
        for sheet in sheets:
            sheet_name = sheet.get("name", "")
            relation = relationships.get(sheet.get("{" + REL + "}id"))
            if (not sheet_name or sheet_name.casefold() in seen_names or relation is None
                    or relation[0] != REL + "/worksheet" or relation[1] in seen_parts):
                raise ValueError("duplicate/unsupported workbook sheet")
            seen_names.add(sheet_name.casefold());seen_parts.add(relation[1])
            root = read(relation[1])
            body = root.find(Q + "sheetData")
            if root.tag != Q + "worksheet" or body is None:
                raise ValueError("invalid worksheet body")
            count, columns, extent, formulas, preview, header, seen_rows = 0, 0, 0, 0, [], [], set()
            clipped = False
            for row in body:
                number = row.get("r", "")
                if not re.fullmatch(r"[1-9][0-9]{0,6}", number) or int(number) > 1048576 or number in seen_rows:
                    raise ValueError("duplicate or invalid worksheet row")
                seen_rows.add(number);count += 1;extent = max(extent, int(number))
                values, refs = {}, set()
                for cell in row:
                    ref = cell.get("r", "")
                    match = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", ref)
                    if cell.tag != Q + "c" or not match or match[2] != number or ref in refs:
                        raise ValueError("duplicate or invalid worksheet cell")
                    refs.add(ref)
                    col = 0
                    for char in match[1]:col = col * 26 + ord(char) - 64
                    if col > 16384:
                        raise ValueError("worksheet column outside Excel bounds")
                    columns = max(columns, col)
                    f, v, inline = cell.find(Q + "f"), cell.find(Q + "v"), cell.find(Q + "is")
                    typ = cell.get("t", "n")
                    raw = v.text or "" if v is not None else ""
                    if f is not None:
                        formulas += 1
                        value = "=" + (f.text or "[shared/array formula reference]")
                    elif typ == "s":
                        if not raw.isdigit() or int(raw) >= len(shared):
                            raise ValueError("shared-string reference out of range")
                        value = shared[int(raw)]
                    elif typ == "inlineStr":
                        value = _string(inline) if inline is not None else ""
                    else:
                        value = raw
                    if row_sink is not None and col>128:
                        raise ValueError("工程核对表查询最多支持 128 列")
                    if col <= 128:
                        clipped |= len(value) > 4096
                        values[col] = value if row_sink is not None else _shown(value)
                cells = [values.get(i, "") for i in range(1, min(columns, 128) + 1)]
                if count == 1:
                    header = cells
                if row_sink is not None:
                    row_sink(sheet_name,int(number),header,cells,count==1)
                if len(preview) < min(limit, 20):
                    preview.append(cells)
            results.append(dict(path=name, kind="xlsx", sheet=sheet_name, state=sheet.get("state", "visible"), status="decoded",
                                rows=count, row_extent=extent, columns=columns, headers=header, preview=preview,
                                preview_truncated=count > len(preview) or columns > 128 or clipped,
                                formula_count=formulas, formula_evaluation=False, external_references_followed=False,
                                external_workbook_relationships=external,
                                notes=["stored cells only; formulas shown, not evaluated; row count excludes absent row elements",
                                       "raw cell values, not number-format/date rendering; no heuristic text repair"]))
        return results


def _xls(data, name, limit):
    try:
        import xlrd
    except ImportError:
        values, count, cap = core.string_candidates(data, min(limit, 20), True)
        return [dict(path=name, kind="xls-binary", status="limited", rows=None, columns=None,
                     headers=[], preview=[[v["text"]] for v in values], candidate_count=count,
                     count_lower_bound=cap, dependency="optional xlrd unavailable",
                     notes=["string candidates only; this is not decoded XLS cell data"])]
    book = xlrd.open_workbook(file_contents=data, on_demand=True)
    try:
        if book.nsheets > 128:
            raise ValueError("workbook has too many sheets")
        result = []
        for sheet in book.sheets():
            preview = [[_shown(v) for v in sheet.row_values(i)[:128]] for i in range(min(sheet.nrows, limit, 20))]
            result.append(dict(path=name, kind="xls", sheet=sheet.name, status="decoded", rows=sheet.nrows,
                               columns=sheet.ncols, headers=[_shown(v) for v in sheet.row_values(0)[:128]] if sheet.nrows else [],
                               preview=preview, preview_truncated=sheet.nrows > len(preview) or sheet.ncols > 128,
                               dependency="xlrd", formula_evaluation=False, formula_inspection="not_provided_by_xlrd",
                               notes=["stored/cached cell values; date values remain serials; no heuristic text repair"]))
        return result
    finally:
        book.release_resources()


def tables(path, limit):
    paths, issues = core.inventory_files(path)
    selected = [p for p in paths if p.suffix.lower() in (".csv", ".tsv", ".xlsx", ".xls")]
    if path.is_file() and not selected:
        issues.append(dict(path=path.name, reason="unsupported table extension; expected CSV/TSV/XLSX/XLS"))
    rows = []
    for file in selected:
        name = core.relative(file, path)
        try:
            data = core.read_bytes(file, MAX_TABLE)
            if data.startswith(b"PK\x03\x04") or file.suffix.lower() == ".xlsx":
                values = _xlsx(data, name, limit)
            elif file.suffix.lower() in (".csv", ".tsv"):
                values = _csv(data, name, limit)
            else:
                values = _xls(data, name, limit)
            rows.extend(values)
            if any(v["status"] != "decoded" for v in values):
                issues.append(dict(path=name, reason="legacy XLS has candidate-only coverage"))
        except (OSError, ValueError, UnicodeError, BadZipFile, RuntimeError, csv.Error) as exc:
            rows.append(dict(path=name, kind="unknown", status="unsupported", rows=None, columns=None, headers=[], preview=[], reason=str(exc)))
            issues.append(dict(path=name, reason=str(exc)))
        except Exception as exc:
            # Optional parsers have version-specific exception classes. Never
            # claim a decoded sheet when the installed parser rejects it.
            if type(exc).__module__.startswith("xlrd"):
                rows.append(dict(path=name, kind="xls", status="unsupported", reason=str(exc)))
                issues.append(dict(path=name, reason=str(exc)))
            else:
                raise
    return dict(ok=not issues, status="partial" if issues else "complete", files_found=len(selected),
                table_count=len(rows), tables=rows[:limit], tables_returned=len(rows[:limit]), truncated=len(rows) > limit,
                preview_row_limit=min(limit, 20), issues=issues,
                dependencies=dict(required=[], xlsx="stdlib OOXML reader", xls="optional xlrd",
                                  xlrd_available=importlib.util.find_spec("xlrd") is not None))
