# Source: pcyamzguy12138/weintek-hmi-mcp
"""Public clean-lab periodic UINT16 sampling and explicitly requested readouts.

Integration:
  configs = plan(request.get('趋势', []), named_normalized_points)
  spec = display_request(row, configs)
  A row {'采样读数': name} explicitly requests a native numeric display.
  A row {'趋势图': name} raises: the native chart binding is not qualified.
  edits(original_data, configs, preceding_page_map_growth) replaces only the
  sampling count word. Add class_count(configs) to alarm/macro preceding growth.
  control(original_data, spec, ident, rect) requires requestKind='采样读数'.
  Calling it with the bare plan config or requestKind='趋势图' raises too.
  verify(data, configs) checks the relocated sampling table; verify_control
  checks the display independently of original data offsets.

Scope: one directly addressed UINT16 per group, up to eight groups; local LW
or declared Modbus 3x/4x. Periods are the existing sampling.py qualified range
100..900 ms in 100-ms steps, 1..9 s in 1-s steps. 保存天数 must be 0, meaning
inherit the vendor storage/retention policy. Positive retention days are NOT
silently ignored. No vendor-only calibrated day-count field was available.

Provenance: the supplied vendor-only, official-editor-upgraded VendorDemo.cmtp
SHA256 3270dfe1c2b21167828b1236a33bcbd2cf6df8f40a3abc56101a29ad74f514a2,
envelope 6.10.02.300. Ordinary UINT16 sampling row 1 is used, not a customer's
sampling/chart record. Its newer channel descriptor block is retained whole.
Original installation demo is 6.04.01.124 and is not a compatibility oracle.
Internal sampling.py / sampling_transport.py supply address/period semantics;
no executable inspection, GUI, official compile, device or persistence test.

Class accounting: CDataLog class + N group objects + CDataFormat class + N
channel objects = 2*N+2 map entries. First classes are base and base+2.
The explicitly requested readout uses the factory type-30 donor (905 bytes).
It occupies the normal page object's single map entry, not a sampling entry.
trends_evidence.json records the examined public type-0x29 prototype and the
unresolved binding fields. Coordinates alone do not qualify a native chart.
"""
from decimal import Decimal, InvalidOperation
import re
import struct

if __package__:
    from . import native
else:
    import native


SAMPLING_OFFSET = 4120839
FIRST_CLASS = 0x84c2
FACTORY_SHA256 = {
    "0a4db76fe5c094ec322b5ecde30c8b270b30271d969ae3b5faf5e4d3c67971cb",
    "5837a5bd136e4f3ec4bb840aff441874a771c37d0632e346e597976405bdefe2",
}
AREAS = {"LW": 8, "3x": 9, "4x": 11}
U16 = struct.Struct("<H")
P = native.P


def _class(name):
    raw = name.encode("ascii")
    return b"\xff\xff\x01\0" + U16.pack(len(raw)) + raw


DATA = _class("CDataLog")
FORMAT = _class("CDataFormat")
TAG = _class("CTagObject")
# New saved row 1: disabled control address, Local HMI LW0, no tag/index,
# followed by the complete single-channel descriptor block (not old 6.04).
CONTROL_AND_CHANNEL = bytes.fromhex(
    "0009004c6f63616c20484d4908010030000000000002"
    "020020010000000100040000000000000000")
STORAGE = bytes.fromhex("0001000000d3040000020000")
NUMERIC_DONOR = (2797836, 905)


def _factory(data):
    if native.digest(data) not in FACTORY_SHA256:
        raise ValueError("sampling requires an approved original clean-lab payload")
    tail = (native.string("UAC password") + native.string("Local HMI")
            + bytes.fromhex("0198") + native.string("8962")
            + native.string("") + bytes.fromhex("0100000000"))
    if (data.count(TAG) != 1 or U16.unpack_from(data, data.index(TAG) - 2)[0] != 28
            or not data[:SAMPLING_OFFSET].endswith(tail)
            or data[SAMPLING_OFFSET:SAMPLING_OFFSET + 6] != bytes(6)
            or data[SAMPLING_OFFSET + 6:SAMPLING_OFFSET + 10] != P(3)):
        raise ValueError("clean-lab tag tail or empty sampling/alarm/macro boundary differs")


def _label(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 48
            or value != value.strip() or not value.isprintable()
            or value[0] in "=+-@"):
        raise ValueError("sampling names must be printable plain text, 1..48 characters")
    return value


def _period(seconds):
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float, str, Decimal)):
        raise ValueError("周期秒 must be numeric")
    try:
        value = Decimal(str(seconds)) * 1000
        if not value.is_finite() or value != value.to_integral_value():
            raise ValueError("周期秒 must resolve to whole milliseconds")
        ms = int(value)
    except (InvalidOperation, OverflowError) as exc:
        raise ValueError("invalid sampling period") from exc
    if ms not in {*range(100, 1000, 100), *range(1000, 10000, 1000)}:
        raise ValueError("qualified periods: 0.1..0.9 s by 0.1, or 1..9 s by 1")
    return ms


def plan(rows, points):
    """Return ordered native bindings; names resolve page rows via by_name."""
    if rows is None:
        rows = []
    if not isinstance(rows, list) or len(rows) > 8 or not isinstance(points, dict):
        raise ValueError("up to eight trend rows and a named normalized point map are required")
    configs, seen = [], set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != {"名称", "点位", "周期秒", "保存天数"}:
            raise ValueError("趋势 requires 名称, 点位, 周期秒, 保存天数")
        name = _label(row["名称"])
        point = _label(row["点位"])
        if name in seen:
            raise ValueError("duplicate sampling name: " + name)
        seen.add(name)
        p = points.get(point)
        if not isinstance(p, dict) or p.get("dataType") != "UINT16":
            raise ValueError("native sampling requires one declared UINT16 point: " + point)
        device, area, address = p.get("device"), p.get("area"), p.get("address")
        if isinstance(address, str) and re.fullmatch(r"0|[1-9][0-9]{0,4}", address):
            address = int(address)
        if (not isinstance(device, str) or type(address) is not int or not 0 <= address <= 65535
                or area not in (("LW",) if device == "Local HMI" else ("3x", "4x"))
                or device != "Local HMI" and (address == 0 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}", device))):
            raise ValueError("sampling supports direct Local HMI LW or declared Modbus 3x/4x")
        if type(row["保存天数"]) is not int or row["保存天数"] != 0:
            raise ValueError("保存天数 only supports 0 = inherit vendor policy; day-count writing is unqualified")
        configs.append(dict(name=name, point=point, device=device, area=area, address=address,
                            dataType="UINT16", periodMs=_period(row["周期秒"]), saveDays=0,
                            index=index + 1, historyFile=f"trend_{index + 1:02d}",
                            nativeChart=False, controlKind=None, readoutKind="采样读数",
                            retention="vendor-inherited"))
    return configs


def _configs(configs):
    if not isinstance(configs, list):
        raise ValueError("configs must be the list returned by plan")
    points, rows = {}, []
    for c in configs:
        if not isinstance(c, dict):
            raise ValueError("invalid sampling config")
        try:
            p = {k: c[k] for k in ("device", "area", "address", "dataType")}
            if c["point"] in points and points[c["point"]] != p:
                raise ValueError("conflicting sampling point bindings")
            points[c["point"]] = p
            rows.append({"名称": c["name"], "点位": c["point"],
                         "周期秒": Decimal(c["periodMs"]) / 1000, "保存天数": c["saveDays"]})
        except (KeyError, TypeError) as exc:
            raise ValueError("incomplete sampling config") from exc
    expected = plan(rows, points)
    if expected != configs:
        raise ValueError("sampling configs were not produced by the current plan")
    return configs


def class_count(configs):
    configs = _configs(configs)
    return 2 * len(configs) + 2 if configs else 0


def _group(c, index, base):
    s = native.string
    meta = bytes(11) + P(1000) + b"\x01" + P(c["periodMs"]) + STORAGE
    return ((DATA if not index else U16.pack(base)) + b"\0" + s(c["name"])
            + s(c["device"]) + s("Local HMI") + s("Local HMI") + bytes((AREAS[c["area"]],))
            + s(str(c["address"])) + bytes(12)
            + s("0") + bytes(12) + s("0") + bytes(12) + s("0") + meta
            + s(c["historyFile"]) + s(c["area"]) + s("") * 3
            + CONTROL_AND_CHANNEL + U16.pack(1)
            + (FORMAT if not index else U16.pack(base + 2))
            + b"\x02" + s(c["point"]) + bytes.fromhex("020100"))


def edits(data, configs, added):
    """Original-coordinate sampling-only patch; caller relocates later classes."""
    configs = _configs(configs)
    if not configs:
        return []
    _factory(data)
    if type(added) is not int or not 0 <= added < 0x7fff - (FIRST_CLASS & 0x7fff) - class_count(configs):
        raise ValueError("invalid preceding MFC map growth")
    body = b"".join(_group(c, i, FIRST_CLASS + added) for i, c in enumerate(configs))
    return [(SAMPLING_OFFSET, SAMPLING_OFFSET + 2, U16.pack(len(configs)) + body)]


def verify(data, configs):
    """Check sampling definitions at a relocated position, not runtime storage."""
    configs = _configs(configs)
    if not configs:
        if DATA in data:
            raise ValueError("unexpected sampling table")
        return []
    if data.count(DATA) != 1:
        raise ValueError("sampling table is not unique")
    pos = data.index(DATA)
    if pos < 2 or U16.unpack_from(data, pos - 2)[0] != len(configs):
        raise ValueError("sampling count differs")
    base = FIRST_CLASS
    if len(configs) > 1:
        edge = pos + len(_group(configs[0], 0, base))
        if edge + 2 > len(data):
            raise ValueError("truncated sampling table")
        base = U16.unpack_from(data, edge)[0]
        if not 0x8000 <= base < 0xffe0:
            raise ValueError("invalid sampling class index")
    results = []
    for index, c in enumerate(configs):
        expected = _group(c, index, base)
        if data[pos:pos + len(expected)] != expected:
            raise ValueError("native sampling fields or channel descriptor differ: " + c["name"])
        fields = native.fields(expected)
        ms = struct.unpack_from("<I", expected, fields[7][1] + 16)[0]
        results.append(dict(name=fields[0][2], device=fields[1][2], area=fields[9][2],
                            address=int(fields[4][2]), periodMs=ms, historyFile=fields[8][2],
                            channel=fields[13][2], dataType="UINT16", retention="vendor-inherited"))
        pos += len(expected)
    return results


def _rect(rect):
    if (not isinstance(rect, (list, tuple)) or len(rect) != 4
            or any(type(v) is not int for v in rect)
            or not 0 <= rect[0] < rect[2] <= 1920 or not 0 <= rect[1] < rect[3] <= 1920):
        raise ValueError("sampling readout requires positive bounded pixel coordinates")


def display_request(row, configs):
    """Resolve a display row without silently changing its requested kind."""
    configs = _configs(configs)
    if not isinstance(row, dict) or len(row) != 1 or next(iter(row)) not in ("趋势图", "采样读数"):
        raise ValueError("display row must explicitly request 趋势图 or 采样读数")
    kind, name = next(iter(row.items()))
    if not isinstance(name, str):
        raise ValueError("display row must reference a sampling name")
    found = [c for c in configs if c["name"] == name]
    if len(found) != 1:
        raise ValueError("unknown sampling name: " + name)
    if kind == "趋势图":
        raise ValueError("原生趋势图尚未可靠校准采样组绑定，拒绝生成；采样读数须作为不同请求显式指定")
    return dict(found[0], requestKind=kind)


def _readout_request(spec):
    if (not isinstance(spec, dict) or spec.get("requestKind") != "采样读数"
            or spec.get("nativeChart") is not False or spec.get("dataType") != "UINT16"):
        raise ValueError("仅显式 requestKind='采样读数' 可生成数显；趋势图及未声明请求禁止降级")


def control(data, spec, ident, rect):
    """Explicit native type-30 live readout, never an implicit chart fallback."""
    _readout_request(spec)
    _factory(data)
    if type(ident) is not int or not 0 <= ident <= 0x7fffffff:
        raise ValueError("invalid native control ID")
    _rect(rect)
    at, size = NUMERIC_DONOR
    source = data[at:at + size]
    if source[:3] != bytes.fromhex("01801e"):
        raise ValueError("factory numeric donor differs")
    record = native.control(source, ident, rect, "", address=spec["address"],
                            device=spec["device"], area=spec["area"])
    verify_control(record, spec, rect)
    return record


def verify_control(record, spec, rect):
    """Independently decode an explicitly requested readout's binding/frame."""
    _readout_request(spec)
    _rect(rect)
    try:
        f = native.fields(record)
        caption = f[23][0]
        area = {v: k for k, v in AREAS.items()}[record[f[4][0] - 3]]
        actual_rect = list(struct.unpack_from("<4i", record, caption - 63))
        if (record[:3] != bytes.fromhex("01801e") or actual_rect != list(rect)
                or f[2][2] != spec["device"] or area != spec["area"]
                or f[4][2] != str(spec["address"]) or record[f[7][1]] != 0
                or struct.unpack_from("<H", record, f[11][1])[0] != 6):
            raise ValueError("sampling readout fields, type or rectangle differ")
        return dict(kind="采样读数", nativeChart=False, device=f[2][2], area=area,
                    address=int(f[4][2]), dataType="UINT16", rect=actual_rect, writable=False)
    except (IndexError, KeyError, struct.error, UnicodeError) as exc:
        raise ValueError("unsupported or truncated sampling readout") from exc
