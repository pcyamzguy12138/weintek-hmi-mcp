# Source: pcyamzguy12138/weintek-hmi-mcp
"""Minimal clean-lab CEventLog schema 51 writer; structural, not runtime proof.

The prototype is vendor-only VendorDemo.cmtp, upgraded and saved by the
official editor, envelope version 6.10.02.300, SHA256
3270dfe1c2b21167828b1236a33bcbd2cf6df8f40a3abc56101a29ad74f514a2.
This is a newer saved-record candidate for the 6.09 base, not proof of
compatibility with the 6.09 editor. Official open/compile remains required.
The empty template ends CTagObject at 4120839; the following UINT16 counts
are sampling, events (4120841), macros (4120843). The next class is 0x84c2.

Change order relative to the 6.04 vendor row 18 tail (old 192 bytes):
1. Old offset 32: replace one byte 06 with two bytes 00 09 (+1).
2. Old offset 64 / new offset 65: insert the 28-byte saved extension (+28).
3. Original nested class references move from offset 64 to 93 (+29 total).
Ordinary tail is 221 bytes; first-definition tail is 322 bytes. GUID moves
40 -> 41, event ID 56 -> 57. These offsets are verified against the supplied
saved row, without executable inspection. Address/condition/text prefixes
remain in their previous order; system-tag descriptions may be localized.
The extension is opaque: its embedded Local HMI/0 are preserved, not assigned
unproven notification/recovery semantics. UINT16 and condition encodings still
require the joint official compile/behavior acceptance; self-read is not proof.

Each event occupies one MFC object-map slot. The first also introduces six
classes: CEventLog and five mail/label classes. Mail actions remain empty.
No editor, compiler, device, history or LB-12400 behavior is validated here.
Names are caller identities, not native event fields; verify associates each
name by row and checks its deterministic GUID, rather than claiming to decode it.
"""
import re
import struct
import uuid

if __package__:
    from . import native
else:
    import native


EVENT_OFFSET = 4120841
MACRO_OFFSET = 4120843
EVENT_CLASS = 0x84c2
FACTORY_DATA_SHA256 = "0a4db76fe5c094ec322b5ecde30c8b270b30271d969ae3b5faf5e4d3c67971cb"
CONDITIONS = {"<": 0, ">": 1, "==": 2}
AREAS = {"LW": 8, "3x": 9, "4x": 11}
U16 = struct.Struct("<H")


def _class(name, schema=1):
    raw = name.encode("ascii")
    return b"\xff\xff" + struct.pack("<HH", schema, len(raw)) + raw


EVENT = _class("CEventLog")
MACRO = _class("CMacroObject")
NESTED = ((2, "CEBEventLogMailSetting", 1), (3, "CEBEventLogMail", 2),
          (4, "CEBMailReceivers", 1), (5, "CEBMailAttachs", 1),
          (6, "CEBLabelString", 1))
# Upgraded vendor row 18, including the full 29-byte net increase.
TAIL = bytes.fromhex(
    "00000a000000000b000000000000000000000000000000000000000001000000"
    "0009000000010000005234b5118c875c3d97cae8d0ea3f9a421200000000000000"
    "0000000000000009004c6f63616c20484d4900010030000000000002"
    "ad84ae84af84000000000000000000000000b084000000000100000002000000"
    "b1840000000000fffeff00b1840000000000fffeff00b1840000000000fffeff00"
    "ae84af84000000000000000000000000b084000000000100000002000000"
    "b1840000000000fffeff00b1840000000000fffeff00b1840000000000fffeff00")
LINKS = ((93, 2), (95, 3), (97, 4), (111, 5), (125, 6), (136, 6),
         (147, 6), (158, 3), (160, 4), (174, 5), (188, 6),
         (199, 6), (210, 6))


def _normalized(alarms):
    if not isinstance(alarms, (list, tuple)) or len(alarms) > 8:
        raise ValueError("clean-lab supports at most eight native alarms")
    out, names, categories = [], set(), set()
    required = {"name", "message", "device", "area", "address", "condition", "threshold", "level"}
    for index, value in enumerate(alarms):
        if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - {"category"}:
            raise ValueError("invalid normalized alarm fields")
        row = dict(value, category=value.get("category", index))
        for key in ("name", "message", "device"):
            text = row[key]
            if (not isinstance(text, str) or not text or text != text.strip()
                    or not text.isprintable() or len(text.encode("utf-8")) > 240):
                raise ValueError("invalid alarm " + key)
        if "%" in row["message"]:
            raise ValueError("watch placeholders are outside this minimal alarm profile")
        address = row["address"]
        if isinstance(address, str) and re.fullmatch(r"0|[1-9][0-9]{0,4}", address):
            address = int(address)
        if type(address) is not int or not 0 <= address <= 65535:
            raise ValueError("alarm address is outside UINT16 range")
        row["address"] = address
        local = row["device"] == "Local HMI"
        if (row["area"] not in (("LW",) if local else ("3x", "4x"))
                or not local and (address == 0 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}", row["device"]))):
            raise ValueError("only Local HMI LW or normalized Modbus word areas are supported")
        if row["condition"] not in CONDITIONS:
            raise ValueError("supported UINT16 conditions are >, < and ==")
        if type(row["threshold"]) is not int or not 0 <= row["threshold"] <= 65535:
            raise ValueError("alarm threshold must be UINT16")
        if type(row["level"]) is not int or row["level"] not in range(4):
            raise ValueError("alarm level must be 0..3")
        if type(row["category"]) is not int or row["category"] not in range(8):
            raise ValueError("alarm category must be 0..7")
        if row["name"] in names or row["category"] in categories:
            raise ValueError("alarm names and categories must be independent")
        names.add(row["name"])
        categories.add(row["category"])
        out.append(row)
    return out


def class_count(alarms):
    """Additional MFC map entries, not just the number of introduced classes."""
    rows = _normalized(alarms)
    return len(rows) + 6 if rows else 0


def _tail(row, index, base, first):
    changes = [(41, 57, uuid.uuid5(uuid.NAMESPACE_URL, "clean-lab/alarm/" + row["name"]).bytes),
               (57, 61, struct.pack("<I", index))]
    introduced = set()
    classes = {delta: (name, schema) for delta, name, schema in NESTED}
    for at, delta in LINKS:
        if first and delta not in introduced:
            name, schema = classes[delta]
            value = _class(name, schema)
            introduced.add(delta)
        else:
            value = U16.pack(base + delta)
        changes.append((at, at + 2, value))
    return native.splice(TAIL, changes)


def _record(row, index, base):
    s = native.string
    header = b"\x33" + struct.pack("<IBB", row["category"], row["level"], 1) + b"\xff\xff" + bytes(6)
    binding = (s(row["device"]) + s("Local HMI") + bytes((2, AREAS[row["area"]]))
               + s(str(row["address"])) + b"\0" + s("") + bytes.fromhex("000000ff")
               + b"\0" + s("0") + b"\0" + s("") + bytes.fromhex("000000ff"))
    condition = bytes((0, 0, 1, CONDITIONS[row["condition"]])) + struct.pack("<3d", row["threshold"], 0, 0)
    text = s("Arial" if row["message"].isascii() else "黑体") + bytes.fromhex("0000000010") + s(row["message"]) + b"\0" + s("")
    return ((EVENT if not index else U16.pack(base)) + header + binding + condition + text
            + _tail(row, index, base, not index))


def edits(data, alarms, added):
    """Return original-data-coordinate patches; added is prior MFC map growth.

    Apply alongside page/device/macro patches, not to an already spliced payload.
    Macro's first class index becomes EVENT_CLASS + added + class_count(alarms).
    The macro count word is deliberately not consumed by this patch.
    """
    rows = _normalized(alarms)
    if not rows:
        return []
    if type(added) is not int or added < 0 or EVENT_CLASS + added + len(rows) + 6 >= 0xffff:
        raise ValueError("invalid preceding MFC allocation count")
    if (native.digest(data) not in (FACTORY_DATA_SHA256,"5837a5bd136e4f3ec4bb840aff441874a771c37d0632e346e597976405bdefe2")
            or data[EVENT_OFFSET - 2:MACRO_OFFSET + 2] != bytes(6)):
        raise ValueError("alarm insertion requires the unmodified clean-lab factory data")
    records = b"".join(_record(row, i, EVENT_CLASS + added) for i, row in enumerate(rows))
    return [(EVENT_OFFSET, EVENT_OFFSET + 2, U16.pack(len(rows)) + records)]


def _string(data, pos):
    if not data.startswith(native.MARK, pos) or pos + 4 > len(data):
        raise ValueError("native alarm string marker is missing")
    size, start = data[pos + 3], pos + 4
    if size == 255:
        if start + 2 > len(data):
            raise ValueError("truncated native alarm string length")
        size = U16.unpack_from(data, start)[0]
        start += 2
    end = start + size * 2
    if end > len(data):
        raise ValueError("truncated native alarm string")
    return data[start:end].decode("utf-16le"), end


def verify(data, alarms=None):
    """Decode and check this minimal profile at its relocated position.

    Returns normalized dictionaries. name is the caller's row identity; all
    other values are read from serialized bytes. Full canonical-record checks
    also cover GUIDs, nested class links, disabled actions and hidden fields.
    """
    generic = alarms is None
    if generic:
        if EVENT not in data:return []
        at=data.index(EVENT)
        count=U16.unpack_from(data,at-2)[0]
        if not 1<=count<=8:raise ValueError("unsupported event count")
        expected=[{"name":str(i+1)} for i in range(count)]
    else:expected = _normalized(alarms)
    if not expected:
        if EVENT in data:
            raise ValueError("unexpected native event table")
        return []
    if data.count(EVENT) != 1:
        raise ValueError("native event table is not unique")
    start = data.index(EVENT)
    if start < 2 or U16.unpack_from(data, start - 2)[0] != len(expected):
        raise ValueError("native alarm count differs")
    pos, base, decoded = start, None, []
    try:
        for index, wanted in enumerate(expected):
            record_start = pos
            if not index:
                pos += len(EVENT)
            else:
                if U16.unpack_from(data, pos)[0] != base:
                    raise ValueError("native event class reference differs")
                pos += 2
            if data[pos] != 0x33 or data[pos + 6] != 1:
                raise ValueError("native alarm schema or word mode differs")
            category, level = struct.unpack_from("<IB", data, pos + 1)
            pos += 15
            device, pos = _string(data, pos)
            _, pos = _string(data, pos)
            area = {v: k for k, v in AREAS.items()}[data[pos + 1]]
            pos += 2
            address, pos = _string(data, pos)
            pos += 1
            _, pos = _string(data, pos)
            pos += 5
            _, pos = _string(data, pos)
            pos += 1
            _, pos = _string(data, pos)
            pos += 4
            if data[pos:pos + 3] != bytes((0, 0, 1)):
                raise ValueError("native UINT16 format or notification flags differ")
            condition = {v: k for k, v in CONDITIONS.items()}[data[pos + 3]]
            threshold = struct.unpack_from("<d", data, pos + 4)[0]
            if not threshold.is_integer() or not 0 <= threshold <= 65535:
                raise ValueError("invalid native UINT16 threshold")
            pos += 28
            _, pos = _string(data, pos)
            pos += 5
            message, pos = _string(data, pos)
            pos += 1
            _, pos = _string(data, pos)
            pos += 322 if not index else 221
            if not index:
                base = U16.unpack_from(data, pos - 11)[0] - 6
                if not 0x8000 <= base < 0xfff0:
                    raise ValueError("invalid native event class index")
            actual = dict(name=wanted["name"], message=message, device=device, area=area,
                          address=int(address), condition=condition, threshold=int(threshold),
                          level=level, category=category)
            if not generic and (actual != wanted or data[record_start:pos] != _record(actual, index, base)):
                raise ValueError("native alarm fields or nested structure differ: " + wanted["name"])
            if generic:
                del actual["name"]
                actual["number"]=index+1
            decoded.append(actual)
        count = U16.unpack_from(data, pos)[0]
        if count and not data.startswith(MACRO, pos + 2):
            raise ValueError("native macro table does not immediately follow alarms")
    except (IndexError, KeyError, struct.error, UnicodeError) as exc:
        raise ValueError("truncated or unsupported native alarm structure") from exc
    return decoded
