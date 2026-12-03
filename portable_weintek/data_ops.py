# Source: pcyamzguy12138/weintek-hmi-mcp
"""Public engineering-data operations. SCHEMA describes the actual dispatch API.

Only db-update writes a database (an exclusive new copy). tags-add writes an
official six-column import CSV, NOT a CMTP. No device or editor is opened.
"""
import csv
import hashlib
import io
import json
import struct
from pathlib import Path

CONTRACT = {
    "version": "weintek-data-ops/1",
    "common": {"mode": "required enum; see modes"},
    "modes": {
        "db-read": {"required": ["path"], "optional": ["table", "limit", "offset"]},
        "db-update": {"required": ["path", "dest", "table", "key_column", "key_value", "column", "expected_old", "value"], "optional": ["expected_count"]},
        "db-export": {"required": ["path", "dest", "table"], "optional": []},
        "db-compare": {"required": ["path", "other", "table", "key_columns"], "optional": ["limit"]},
        "tags-read": {"required": ["path"], "optional": ["query", "limit", "offset"]},
        "tags-export": {"required": ["path", "dest"], "optional": []},
        "tags-add": {"required": ["path", "dest", "tags"], "optional": []},
        "symbols": {"required": ["path"], "optional": ["other", "address", "expected_type", "type_name", "query", "limit", "offset"]},
        "templates": {"required": [], "optional": []},
        "project-read": {"required": ["path"], "optional": ["index", "section", "window", "query", "limit", "offset"]},
        "project-index": {"required": ["path"], "optional": ["limit", "offset"]},
        "project-create": {"required": ["request", "dest"], "optional": ["template_path"]},
    },
    "tag": {"required": ["name", "area", "address"], "optional": ["device","description"],
            "area": ["LB","LW","0x","1x","3x","4x"], "address": "Local: 0..7999. Declared standard Modbus TCP: 1..65535."},
    "sqlite_value": "null/string/integer/finite number or {base64: <canonical ASCII base64>}; no SQL expressions",
    "pagination": "limit 1..500 default 100; offset >=0; compare limit bounds output, not comparison",
    "dest": "explicit new file; no overwrite; project-create uses a new directory",
}

_SCALAR = {"oneOf": [{"type": ["null", "string", "integer", "number"]},
                     {"type": "object", "required": ["base64"], "additionalProperties": False,
                      "properties": {"base64": {"type": "string", "contentEncoding": "base64"}}}]}
_FIELDS = {k: {"type": "string", "minLength": 1} for k in
           ("path", "other", "dest", "table", "key_column", "column", "index", "section", "window", "address", "expected_type", "type_name", "template_path")}
_FIELDS.update(limit={"type": "integer", "minimum": 1, "maximum": 500, "default": 100},
               offset={"type": "integer", "minimum": 0, "maximum": 2**31-1, "default": 0},
               query={"type": "string", "maxLength": 512},
               expected_count={"type": "integer", "minimum": 1, "maximum": 10000, "default": 1},
               key_columns={"type": "array", "minItems": 1, "uniqueItems": True, "items": {"type": "string", "minLength": 1}},
               request={"type": "object", "description": "Public engine assembly request; further validated by engine.plan"},
               tags={"type": "array", "minItems": 1, "maxItems": 64, "items": {
                   "type": "object", "required": ["name", "area", "address"], "additionalProperties": False,
                   "properties": {"name": {"type": "string", "minLength": 1, "description": "<=40 UTF-8 bytes"},
                                  "device": {"type":"string","minLength":1},
                                  "area": {"enum": ["LB","LW","0x","1x","3x","4x"]},
                                  "address": {"type": "integer", "minimum": 0, "maximum": 65535},
                                  "description": {"type": "string", "description": "<=100 UTF-8 bytes"}}}})
_FIELDS.update({k: _SCALAR for k in ("key_value", "expected_old", "value")})
SCHEMA = {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": CONTRACT["version"], "oneOf": []}
for _mode, _spec in CONTRACT["modes"].items():
    _variant = {"type": "object", "required": ["mode", *_spec["required"]], "additionalProperties": False,
                "properties": {"mode": {"const": _mode}, **{k: _FIELDS[k] for k in [*_spec["required"], *_spec["optional"]]}}}
    if _mode == "symbols":
        _variant.update(dependentRequired={"expected_type": ["address"]},
                        **{"not": {"required": ["address", "type_name"]}})
        _variant["allOf"] = [{"if": {"required": ["address"]}, "then": {
            "not": {"anyOf": [{"required": [k]} for k in ("query", "limit", "offset")]}}}]
    SCHEMA["oneOf"].append(_variant)


def _module(name):
    import importlib
    return importlib.import_module((__package__ + "." if __package__ else "") + name)


def source(path):
    p = Path(path).resolve(strict=True)
    if not p.is_file() or p.stat().st_size > 128 * 1024**2:
        raise ValueError("Select a regular file <=128 MiB")
    return p


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, raw):
    p = Path(path).resolve()
    with p.open("xb") as f:
        f.write(raw)
    return str(p)


def page(rows, args):
    q = args.get("query", "")
    if not isinstance(q, str) or len(q) > 512:
        raise ValueError("Invalid query")
    rows = [r for r in rows if q.casefold() in json.dumps(r, ensure_ascii=False).casefold()]
    start, n = args.get("offset", 0), args.get("limit", 100)
    return dict(total=len(rows), items=rows[start:start+n], nextOffset=start+n if start+n < len(rows) else None)


TAG = b"\xff\xff\x01\x00\x0a\x00CTagObject"
NEXT = (b"\xff\xff\x01\x00\x09\x00CEventLog", b"\xff\xff\x01\x00\x08\x00CDataLog")
CODES = {"0099": "PLW_Bit", "0198": "PLW", "0108": "LW", "0000": "LB"}
MODBUS_TAG_TYPES={"0x":"0002","1x":"0001","3x":"0109","4x":"010b"}
MODBUS_CODES={v:k for k,v in MODBUS_TAG_TYPES.items()}


def managed_tag_devices(data):
    try:rows=_module("source_view").devices(data)
    except (ValueError,UnicodeError,IndexError,struct.error):return {}
    if len({r["name"] for r in rows})!=len(rows):return {}
    return {r["name"]:r for r in rows if r["driver"]==58}


def tags(path,*,include_devices=False):
    p = source(path)
    raw = p.read_bytes()
    if p.suffix.lower() != ".cmtp":
        raise ValueError("tags requires actual CMTP input")
    native = _module("native")
    _, data = native.decode(raw)
    result=tag_table(data)
    if include_devices:result["managedDevices"]=managed_tag_devices(data)
    if p.read_bytes()!=raw:
        raise ValueError("Source changed during tag read")
    return dict(sourceSha256=sha(raw), evidence="decoded CTagObject records", **result,
                accessRightsVerified=False, writtenToCMTP=False)


def tag_table(data):
    native = _module("native")
    at = data.find(TAG)
    if at < 2 or data.count(TAG) != 1:
        raise ValueError("Unsupported/nonunique CTagObject table")
    count = int.from_bytes(data[at-2:at], "little")
    start = at + len(TAG)
    if not 1 <= count <= 32767:
        raise ValueError("Unsupported tag boundary/count")
    pos = start
    def string():
        nonlocal pos
        a = pos
        if data[pos:pos+3] != native.MARK or pos+4 > len(data):
            raise ValueError("Missing native tag CString")
        n = data[pos+3]
        pos += 4
        if n == 255:
            if pos+2 > len(data):
                raise ValueError("Truncated tag string size")
            n = int.from_bytes(data[pos:pos+2],"little")
            pos += 2
        if pos+2*n > len(data) or pos+2*n-start > 16*1024**2:
            raise ValueError("Tag string boundary exceeded")
        text = data[pos:pos+2*n].decode("utf-16le")
        pos += 2*n
        if data[a:pos] != native.string(text):
            raise ValueError("Noncanonical native tag string")
        return text
    rows = []
    ref = None
    for i in range(count):
        if i:
            current = data[pos:pos+2]
            if len(current)!=2 or current[1]<128 or ref is not None and current!=ref:
                raise ValueError("Tag class reference mismatch")
            ref = current
            pos += 2
        if data[pos:pos+2]!=bytes(2):
            raise ValueError("Unsupported tag object prefix")
        pos += 2
        offset = pos
        name,device = string(),string()
        code = data[pos:pos+2]
        pos += 2
        addr,desc = string(),string()
        tail = data[pos:pos+5]
        pos += 5
        if not all((name,device,addr)) or len(tail)!=5 or tail[0] not in (0,1) or tail[1:]!=bytes(4):
            raise ValueError("Unsupported tag fields/tail")
        rows.append(dict(name=name, device=device, address=addr, description=desc,
                         area=CODES.get(code.hex()) if device == "Local HMI" else None,
                         rawType=code.hex(), rawMode=tail[0], offset=offset))
    if pos+2>len(data):
        raise ValueError("Missing container following tags")
    if any(r["device"]!="Local HMI" for r in rows):
        devices=managed_tag_devices(data)
        for r in rows:
            if r["device"] in devices:r["area"]=MODBUS_CODES.get(r["rawType"])
    return dict(rows=rows,tableOffset=at-2,tableEnd=pos)


def csv_tag_mode(r):
    if r["device"]=="Local HMI":
        if r["rawMode"]==1 and r["rawType"] in CODES and r["area"]==CODES[r["rawType"]]:return "不指定"
    elif r["rawMode"]==0 and r["rawType"] in MODBUS_CODES and r["area"]==MODBUS_CODES[r["rawType"]]:return "不指定"
    return None


def tag_csv(args, addition=False):
    result = tags(args["path"],include_devices=True) if addition else tags(args["path"])
    rows = result["rows"]
    if any(csv_tag_mode(r) is None for r in rows):
        raise ValueError("CSV mode/type mapping unconfirmed for one or more source rows")
    values = [[r["name"], r["device"], r["area"], r["address"], r["description"], "不指定"] for r in rows]
    if addition:
        values = []
        names = {r["name"].casefold() for r in rows}
        incoming = args["tags"]
        if not isinstance(incoming, list) or not 1 <= len(incoming) <= 64:
            raise ValueError("tags must contain 1..64 additions")
        for r in incoming:
            if not isinstance(r, dict) or not {"name", "area", "address"} <= r.keys() <= {"name","device", "area", "address", "description"}:
                raise ValueError("Invalid tag schema")
            name, desc = r["name"], r.get("description", "")
            for text, bound in ((name,40), (desc,100)):
                if not isinstance(text,str) or text != text.strip() or len(text.encode("utf-8")) > bound:
                    raise ValueError("Invalid tag text/length")
            if not name or name.casefold() in names:
                raise ValueError("Duplicate/empty tag name")
            normalized=_module("tag_native").plan([{"名称":name,"设备":r.get("device","Local HMI"),"区域":r["area"],
                "地址":r["address"],"说明":desc}],result["managedDevices"])[0]
            names.add(name.casefold())
            values.append([name,normalized["device"],r["area"],normalized["address"],desc,"不指定"])
    for row in values:
        for cell in row:
            if cell and (not cell.isprintable() or cell[0] in "=+@-" or any(c in cell for c in ',"')):
                raise ValueError("Unsafe/unconfirmed CSV cell")
    buf = io.StringIO(newline="")
    csv.writer(buf,lineterminator="\r\n").writerows(values)
    dest = save(args["dest"], buf.getvalue().encode("utf-8-sig"))
    return dict(path=dest, rows=len(values), sourceSha256=result["sourceSha256"], writtenToCMTP=False,
                artifact="official headerless six-column address-tag import CSV",
                columns=["name","device","addressType","address","description","mode"],
                officialImportVerified=False, note="Import in the vendor editor; source CMTP unchanged")


def run(args):
    if not isinstance(args, dict) or args.get("mode") not in CONTRACT["modes"]:
        raise ValueError("Unknown mode; see data_ops.SCHEMA")
    mode = args["mode"]
    spec = CONTRACT["modes"][mode]
    if not set(spec["required"]) <= args.keys() <= {"mode", *spec["required"], *spec["optional"]}:
        raise ValueError("Invalid keys for " + mode)
    for k in set(args) & _FIELDS.keys():
        if k in ("limit", "offset", "expected_count", "tags", "request", "key_columns", "key_value", "expected_old", "value"):
            continue
        if not isinstance(args[k],str) or (k != "query" and not args[k]):
            raise ValueError("Invalid string field: "+k)
    if len(args.get("query",""))>512:
        raise ValueError("Query exceeds 512 characters")
    for k, default, lower, upper in (("limit",100,1,500),("offset",0,0,2**31-1)):
        v = args.get(k, default)
        if type(v) is not int or not lower <= v <= upper:
            raise ValueError("Invalid " + k)
    if mode.startswith("db-"):
        return _module("data_ops_sqlite").run(args)
    if mode == "tags-read":
        r = tags(args["path"])
        return dict({k:v for k,v in r.items() if k != "rows"}, **page(r["rows"],args))
    if mode in ("tags-add", "tags-export"):
        return tag_csv(args, mode == "tags-add")
    if mode == "symbols":
        return _module("data_ops_symbols").run(args)
    if mode == "templates":
        return dict(items=_module("engine").catalog(), evidence="public template profiles; base hashes not rechecked here")
    if mode == "project-read":
        return _module("project_ops").inspect({("project" if k == "path" else k):v for k,v in args.items() if k != "mode"})
    if mode == "project-index":
        return _module("project_files").read(dict(mode="inventory",**{k:v for k,v in args.items() if k != "mode"}))
    q = args["request"]
    if not isinstance(q, dict):
        raise ValueError("request must be a project assembly object")
    result = _module("engine").build({k:v for k,v in args.items() if k != "mode"})
    return dict(result, writtenToCMTP=True, officialCompileVerified=False)
