# Source: pcyamzguy12138/weintek-hmi-mcp
"""Native macros for the pinned 6.09.01.617 factory, not customer projects.

All edit coordinates address the ORIGINAL native.decode payload. Merge them
with page/alarm edits before native.splice; do not apply them sequentially.

Factory evidence (template_1920x1080.cmtp):
* 3915026: 513 consecutive 13-byte manual-trigger records. Slot i is at
  3915026 + 13*i. All are 18 0A 0000000000 + native.string("0").
  The official 6.04 demo uses the same slot indexing: macro ID 6 has the
  startup flag 19 at slot 6. No startup/periodic binding is introduced here.
* 4117533: CTagObject introduction; count 28 at 4117531. The 27 later
  references are A5 84. Thus its MFC class index is 0x04A5, its class and
  28 instances consume 29 IDs, and the next free class index is 0x04C2.
* Last tag's empty string ends at 4120834, followed by its five-byte flags,
  empty data-log/event/macro U16 counts at 4120839/4120841/4120843, then
  settings version 3 at 4120845. Macro records belong BEFORE those settings.
* Official cmt_svr_demo_1024x748.cmtp has CMacroObject schema 1, a ten-byte
  header (<IHI>: 0, macro ID, 1), name and body CStrings. Later instances
  use a two-byte MFC class reference before that same header. No demo bytes
  or customer archive class IDs are copied into this writer.

Button offsets are relative to CString field 11's end, not absolute file
positions: action +0, macro ID +8, common object subtype +12. These are the
6.09+ function-key fields used by the existing native-control readers. The
6.04 demo's shorter action structure is deliberately NOT transplanted.
Structural checks do not establish compiler/runtime/device acceptance.
"""

import struct

if __package__:
    from . import native
else:
    import native


FACTORY_DATA_SHA256 = "0a4db76fe5c094ec322b5ecde30c8b270b30271d969ae3b5faf5e4d3c67971cb"
SLOT_OFFSET = 3915026
SLOT_COUNT = 513
SLOT_RECORD = b"\x18" + struct.pack("<IH", 10, 0) + native.string("0")
MACRO_COUNT_OFFSET = 4120843
MACRO_CLASS_BASE = 0x04C2
TAG_CLASS_INDEX = 0x04A5
TAG_COUNT = 28
TAG_OFFSET = 4117533
TAG = b"\xff\xff\x01\x00\x0a\x00CTagObject"
MACRO_TAG = b"\xff\xff\x01\x00\x0c\x00CMacroObject"
# Conservatively expose IDs 0..511; preserve the extra factory slot unchanged.
MAX_MACROS = 512
FACTORY_SLOT_RECORDS = tuple(
    (i, SLOT_OFFSET + i * len(SLOT_RECORD), SLOT_RECORD)
    for i in range(SLOT_COUNT)
)


def _count(value, name):
    if type(value) is not int or value < 0:
        raise ValueError(name + " must be a nonnegative integer")
    return value


def _macro_id(value):
    if type(value) is not int or not 0 <= value < MAX_MACROS:
        raise ValueError("macro ID must be an integer in 0..511")
    return value


def _factory(data):
    if native.digest(data) not in (FACTORY_DATA_SHA256,"5837a5bd136e4f3ec4bb840aff441874a771c37d0632e346e597976405bdefe2"):
        raise ValueError("macro writer requires the original 6.09.01.617 factory payload")
    if (data[SLOT_OFFSET:SLOT_OFFSET + SLOT_COUNT * len(SLOT_RECORD)] !=
            SLOT_RECORD * SLOT_COUNT or
            data[TAG_OFFSET - 2:TAG_OFFSET] != struct.pack("<H", TAG_COUNT) or
            not data.startswith(TAG, TAG_OFFSET) or
            data[4120834:4120845] != b"\x01" + bytes(10) or
            data[4120845:4120849] != struct.pack("<I", 3)):
        raise ValueError("factory macro slots, tag count or macro boundary changed")


def evidence(data, added=0, alarm_mfc_count=0):
    """Return original-payload slot coordinates and the MFC calculation proof."""
    _factory(data)
    added = _count(added, "added")
    alarms = _count(alarm_mfc_count, "alarm_mfc_count")
    index = TAG_CLASS_INDEX + 1 + TAG_COUNT + added + alarms
    if index >= 0x7FFF:
        raise ValueError("macro class index exceeds the short MFC reference range")
    return dict(
        factoryDataSha256=FACTORY_DATA_SHA256,
        macroCountOffset=MACRO_COUNT_OFFSET,
        macroClassIndex=index,
        macroClassReference=0x8000 | index,
        calculation=dict(tagClassIndex=TAG_CLASS_INDEX, classSlots=1,
                         tagInstances=TAG_COUNT, base=MACRO_CLASS_BASE,
                         added=added, alarmMfcCount=alarms),
        slots=[dict(id=i, offset=at, recordHex=raw.hex(), trigger="manual")
               for i, at, raw in FACTORY_SLOT_RECORDS],
    )


def edits(data, macros, added, alarm_mfc_count):
    """Replace the empty factory macro table; leave its manual slots untouched.

    Returns [(start, end, replacement_bytes)] against the original data.
    Page writers own existing class-link adjustments. This newly introduced
    class needs only the preceding page/alarm MFC consumption, not adjustments
    to any existing class reference (the macro table follows those objects).
    Names/bodies are serialized verbatim; macro-language policy belongs to the
    caller. IDs must be ordered from zero, as supplied by the public generator.
    """
    proof = evidence(data, added, alarm_mfc_count)
    if not isinstance(macros, (list, tuple)) or len(macros) > MAX_MACROS:
        raise ValueError("macros must be a sequence of at most 512 records")
    names = set()
    parts = [struct.pack("<H", len(macros))]
    for i, row in enumerate(macros):
        if not isinstance(row, dict) or set(row) != {"name", "body", "id"}:
            raise ValueError("each macro must contain name, body and id")
        name, body, ident = row["name"], row["body"], row["id"]
        if _macro_id(ident) != i:
            raise ValueError("macro IDs must be ordered consecutively from zero")
        if (not isinstance(name, str) or not name or "\0" in name or
                name.casefold() in names or not isinstance(body, str) or not body or "\0" in body):
            raise ValueError("macro names must be unique and text must be nonempty/NUL-free")
        names.add(name.casefold())
        parts.extend((MACRO_TAG if i == 0 else
                      struct.pack("<H", proof["macroClassReference"]),
                      struct.pack("<IHI", 0, ident, 1),
                      native.string(name), native.string(body)))
    if not macros:
        return []
    return [(MACRO_COUNT_OFFSET, MACRO_COUNT_OFFSET + 2, b"".join(parts))]


def _button(record):
    if not isinstance(record, (bytes, bytearray)) or len(record) < 3 or record[2] != 33:
        raise ValueError("expected a native function-key record")
    try:
        fields = native.fields(record)
        at = fields[11][1]
        caption = fields[12][0]
    except (ValueError, IndexError, struct.error) as exc:
        raise ValueError("invalid function-key string boundaries") from exc
    # The entire 106-byte action/style region precedes the first caption.
    # Its common subtype and identity remain intact when changing the action.
    if caption - at != 106 or record[at + 12] != 33:
        raise ValueError("unsupported function-key action layout (not the 6.09 factory format)")
    return at


def set_button(record, macro_id):
    """Convert a native.control navigation key (target 0/10) to run a macro."""
    macro_id = _macro_id(macro_id)
    at = _button(record)
    if record[at] not in (0, 7):
        raise ValueError("only navigation or existing macro keys can be rebound")
    if record[at] == 0 and struct.unpack_from("<H", record, at + 2)[0] not in (0, 10):
        raise ValueError("expected a prepared navigation key with target 0 or 10")
    out = native.splice(record, [(at, at + 1, b"\x07"),
                                 (at + 8, at + 12, struct.pack("<I", macro_id))])
    if read_button(out) != macro_id:
        raise ValueError("macro button failed structural readback")
    return out


def read_button(record):
    """Return the integer macro ID; reject keys not configured to run a macro."""
    at = _button(record)
    if record[at] != 7:
        raise ValueError("function key does not run a macro")
    return _macro_id(struct.unpack_from("<I", record, at + 8)[0])
