# Source: pcyamzguy12138/weintek-hmi-mcp
"""Typed public bindings and native bit/numeric fields, without device I/O.

Numeric <HBB> = data format, integer digits, decimal digits, followed by
two constant-limit doubles. Codes 6/7/8/10 are used by existing internal
readers; 9 is the native signed-32 format in the same format enumeration.
The factory has code-10 displays with decimals 0/2/4 and code-6 inputs.
INT16 input interpolation uses the native input format measured in two
editor-saved reference objects: <HBB4d> with code 7|0x100, raw low/high then engineering
low/high. It occupies the existing numeric format area, not extra bytes.
Only engineering input ticks that map exactly to integer raw values are
accepted. This does not promise that an arbitrary off-grid PLC raw value
can be displayed without rounding. Scaled displays are deliberately refused.

Bit actions were measured from official cmt_svr_demo_1024x748.cmtp Set Bit
records 10949959/10950865/10952683/10951773 (On/Off/Toggle/Momentary):
source type 0x19, U16 at CString[6].end + 14 = 0/1/2/3. The demo also has
type-0x1B Toggle Switch records 10945650/10946560/10947472/10948380 with
the same four action values. These are NOT interchangeable with type 0x16.
The writer uses the actual 6.09 factory Set Bit at 3328277, length 990.
Its automatic-execution flags are reset to the measured manual form:
binding flags +8..13 = 00 00 01 00 00 00. No lamp/type conversion is used.
The former +13 writer/readback was wrong: the compiler ignored that byte
and all four operations became action 0. The action is at +14, not +13.
Compiler/runtime acceptance is separate from these structural checks.
"""
import math
import re
import struct
from fractions import Fraction


# code, occupied words, native integer digits, minimum, maximum
TYPES = {
    "UINT16": (6, 1, 5, 0, 65535),
    "INT16": (7, 1, 6, -32768, 32767),
    "UINT32": (8, 2, 10, 0, 4294967295),
    "INT32": (9, 2, 11, -2147483648, 2147483647),
    "FLOAT32": (10, 2, 10, -3.4028234663852886e38, 3.4028234663852886e38),
}
BIT_ACTIONS = {"置位": 0, "复位": 1, "切换": 2, "点动": 3}
AREAS = {"1x": 1, "0x": 2, "3x": 9, "4x": 11}


def _native():
    if __package__:
        from . import native
    else:
        import native
    return native


def numeric_format(data_type, decimals=0, engineering=None):
    if not isinstance(data_type, str) or data_type not in TYPES:
        raise ValueError("unsupported numeric type")
    if type(decimals) is not int or not 0 <= decimals <= 6:
        raise ValueError("decimal digits must be an integer in 0..6")
    code, _, digits, _, _ = TYPES[data_type]
    if engineering is not None:
        if data_type != "INT16":
            raise ValueError("interpolation is calibrated only for INT16 inputs")
        code |= 0x100
    return code, digits, decimals


def mask(data_type, decimals=0, engineering=None):
    _, digits, dp = numeric_format(data_type, decimals, engineering)
    return "#" * digits + ("." + "#" * dp if dp else "")


def _limits(data_type, values):
    if not isinstance(values, (list, tuple)) or len(values) != 2:
        raise ValueError("numeric input requires lower and upper constant limits")
    _, _, _, low, high = TYPES[data_type]
    lo, hi = values
    if (any(type(v) not in (int, float) or type(v) is float and not math.isfinite(v) for v in values) or
            not low <= lo < hi <= high or
            data_type != "FLOAT32" and any(type(v) is not int for v in values)):
        raise ValueError("numeric input limits do not fit the declared type")
    return [lo, hi]


def scaling(data_type, decimals, limits, engineering):
    """Prove that each engineering input tick maps to an exact raw integer.

    Bounds are decimal-user values, not binary-float arithmetic. Keep the
    six integer-digit mask used by this public INT16 writer. The finite
    engineering grid has at most 65536 points because INT16 spans 65535
    and each step consumes at least one raw count.
    """
    numeric_format(data_type, decimals, engineering)
    raw = _limits(data_type, limits)
    if (not isinstance(engineering, (list, tuple)) or len(engineering) != 2 or
            any(type(v) not in (int, float) or type(v) is float and not math.isfinite(v)
                for v in engineering)):
        raise ValueError("engineering range requires two finite numeric endpoints")
    if not -999999 <= engineering[0] < engineering[1] <= 999999:
        raise ValueError("engineering range must fit the six-integer-digit input mask")
    lo, hi = (Fraction(str(v)) for v in engineering)
    scale = 10 ** decimals
    if any((v * scale).denominator != 1 for v in (lo, hi)):
        raise ValueError("engineering endpoints are not representable at the declared decimals")
    raw_step = Fraction(raw[1] - raw[0], 1) / ((hi - lo) * scale)
    if raw_step.denominator != 1:
        raise ValueError("engineering input precision has no exact integer raw inverse")
    ticks = int((hi - lo) * scale)
    # Guard the actual double encoding too: decimal grids must remain distinct,
    # and affine conversion must not cross a raw rounding boundary.
    for tick in range(ticks + 1):
        value = float(lo + Fraction(tick, scale))
        restored = raw[0] + (value - float(lo)) * (raw[1] - raw[0]) / (float(hi) - float(lo))
        if abs(restored - (raw[0] + tick * raw_step.numerator)) > 1e-6:
            raise ValueError("engineering range loses reversible precision in native doubles")
    return dict(engineering=list(engineering), rawPerTick=raw_step.numerator,
                ticks=ticks)


def point(row, net):
    """Parse legacy Local HMI shorthand or a typed Local HMI/Modbus row.

    Return the existing binding dictionary plus span and decimals. Numeric
    bounds are device/raw values, NOT engineering-unit scaling. Local
    integer shorthand keeps its full-type default limits; external writes
    and FLOAT32 writes require explicit bounds. Safety roles, passwords,
    arbitrary scaling, separate write addresses and word-order options are not
    inferred. Explicit engineering ranges support only INT16 input interpolation.
    """
    required = {"名称", "设备", "地址"}
    optional = {"寄存区", "类型", "权限", "下限", "上限", "小数位", "工程范围", "占用字数"}
    if not isinstance(row, dict) or not required <= set(row) <= required | optional:
        raise ValueError("point fields invalid; scaling/security options are not calibrated")
    device = row["设备"]
    if not isinstance(device, str) or (device != "Local HMI" and device not in net):
        raise ValueError("point must reference Local HMI or a declared device")
    local = device == "Local HMI"
    if not local and not {"寄存区", "类型", "权限"} <= set(row):
        raise ValueError("external points require area, type and access")
    data_type = row.get("类型", "BOOL" if row.get("寄存区") == "LB" else "UINT16")
    if not isinstance(data_type, str) or data_type not in {"BOOL","STRING", *TYPES}:
        raise ValueError("unsupported point data type")
    area = row.get("寄存区", "LB" if data_type == "BOOL" else "LW")
    access = row.get("权限", "读写")
    if not isinstance(area, str) or access not in ("只读", "读写"):
        raise ValueError("unsupported point area or access")
    bit = data_type == "BOOL"
    if (local and area != ("LB" if bit else "LW") or
            not local and area not in (("0x", "1x") if bit else ("3x", "4x")) or
            not local and access == "读写" and area not in ("0x", "4x")):
        raise ValueError("BOOL uses LB/0x/1x, numbers use LW/3x/4x; 1x/3x are read-only")
    address = row["地址"]
    pattern = r"[0-9]{1,4}" if local else r"[1-9][0-9]{0,4}"
    if data_type=="STRING":
        span=row.get("占用字数")
        if not local or area!="LW" or type(span)!=int or not 1<=span<=32 or {"下限","上限","小数位","工程范围"}&row.keys():
            raise ValueError("STRING 仅支持本机 LW、占用字数 1~32，不使用数值格式或限值")
    else:
        if "占用字数" in row:raise ValueError("只有 STRING 点位可指定占用字数")
        span = 1 if bit else TYPES[data_type][1]
    low, high = ((100, 7999) if area == "LW" else (0, 7999)) if local else (1, 65535)
    if (not isinstance(address, str) or not re.fullmatch(pattern, address) or
            not low <= int(address) or int(address) + span - 1 > high):
        raise ValueError("point address or occupied word span is outside the supported range")
    if data_type=="STRING":
        return dict(device=device,area=area,address=int(address),dataType=data_type,access=access,span=span)
    dp = row.get("小数位", 0)
    if bit:
        if "小数位" in row or {"下限", "上限"} & set(row):
            raise ValueError("BOOL has no decimal digits or numeric limits")
    else:
        numeric_format(data_type, dp)
    binding = dict(device=device, area=area, address=int(address), dataType=data_type,
                   access=access, span=span, decimals=dp)
    bounds = {"下限", "上限"} & set(row)
    if not bit and access == "读写":
        if not bounds and local and data_type != "FLOAT32":
            binding["limits"] = list(TYPES[data_type][3:])
        elif bounds == {"下限", "上限"}:
            binding["limits"] = _limits(data_type, [row["下限"], row["上限"]])
        else:
            raise ValueError("numeric writes require both lower and upper limits")
    elif bounds:
        raise ValueError("read-only points cannot declare input limits")
    if "工程范围" in row:
        if (data_type != "INT16" or access != "读写" or
                not {"类型", "权限", "下限", "上限", "小数位"} <= set(row)):
            raise ValueError("engineering input requires explicit INT16, read/write, decimals and raw limits")
        proof = scaling(data_type, dp, binding["limits"], row["工程范围"])
        binding["engineering"] = proof["engineering"]
    return binding


def validate_kind(binding, kind):
    """Reject unsupported widgets or a type/access mismatch; no mutation."""
    if binding["dataType"]=="STRING" or kind in ("字符显示","字符输入"):
        if binding["dataType"]!="STRING" or kind not in ("字符显示","字符输入") or kind=="字符输入" and binding["access"]!="读写":
            raise ValueError("字符控件需要 STRING 点位，字符输入需要读写权限")
        return
    if not isinstance(kind, str) or kind not in {"数显", "数值输入", "指示灯", *BIT_ACTIONS}:
        raise ValueError("unsupported point control kind")
    if "engineering" in binding and kind != "数值输入":
        raise ValueError("scaled displays are not calibrated; engineering points require numeric input")
    bit = binding["dataType"] == "BOOL"
    if ((kind in {"指示灯", *BIT_ACTIONS}) != bit or
            kind in {"数值输入", *BIT_ACTIONS} and binding["access"] != "读写"):
        raise ValueError("point type/access does not allow this control kind")


def bit_source(source, kind):
    """Prepare a real factory Set Bit for manual action, not automatic writes."""
    n = _native()
    if kind not in BIT_ACTIONS or source[2] != 25:
        raise ValueError("bit actions require the factory Set Bit donor (type 25)")
    s = n.fields(source)
    flags = s[6][1]
    own = s[11][1]
    subtype = s[12][0] - 94
    if (s[7][0] - flags != 40 or source[subtype] != 25 or
            subtype - own != 6):
        raise ValueError("factory Set Bit binding or state layout changed")
    return n.splice(source, [
        (flags + 8, flags + 14, bytes.fromhex("000001000000")),
        (flags + 14, flags + 16, struct.pack("<H", BIT_ACTIONS[kind])),
    ])


def read_binding(record, spec):
    """Read binding/format/action fields independently of the construction edits."""
    n = _native()
    s = n.fields(record)
    typ = record[2]
    kinds = {"数值输入": 29, "数显": 30, "指示灯": 23,
             **{kind: 25 for kind in BIT_ACTIONS}}
    if kinds.get(spec["kind"]) != typ:
        raise ValueError("native point control type differs from the requested kind")
    device = s[2][2]
    area_map = {0: "LB", 8: "LW"} if device == "Local HMI" else {v: k for k, v in AREAS.items()}
    area = area_map.get(record[s[4][0] - 3])
    if typ in (23, 25):
        dtype, dp, span = "BOOL", 0, 1
    else:
        fmt = struct.unpack_from("<HBB", record, s[11][1])
        dtype = next((key for key, val in TYPES.items() if val[0] == (fmt[0] & 0xFF)), None)
        engineering = spec.get("engineering")
        if engineering is not None and typ != 29:
            raise ValueError("scaled display records are not supported")
        expected=numeric_format(spec["dataType"],spec.get("decimals",0),engineering)
        if "displayDigits" in spec:expected=(expected[0],spec["displayDigits"],expected[2])
        if dtype is None or fmt != expected:
            raise ValueError("native numeric format/digits differ from the binding")
        dp, span = fmt[2], TYPES[dtype][1]
        if s[23][2] != ("#"*spec["displayDigits"] if "displayDigits" in spec else mask(dtype,dp,engineering)):
            raise ValueError("native numeric label mask differs from the format")
    if ((device, area, s[4][2], dtype) !=
            (spec["device"], spec["area"], str(spec["address"]), spec["dataType"]) or
            record[s[7][1]] != 0 or span != spec.get("span", span)):
        raise ValueError("native point device/address/type/span or tag binding differs")
    result = dict(device=device, area=area, address=int(s[4][2]), dataType=dtype,
                  writable=typ in (29, 25), span=span, decimals=dp)
    if typ == 29:
        bounds = list(struct.unpack_from("<2d", record, s[11][1] + 4))
        if bounds != spec["limits"]:
            raise ValueError("native numeric input constant limits differ")
        result["limits"] = bounds
        if "engineering" in spec:
            proof = scaling(dtype, dp, spec["limits"], spec["engineering"])
            engineering = list(struct.unpack_from("<2d", record, s[11][1] + 20))
            if engineering != spec["engineering"]:
                raise ValueError("native engineering constant limits differ")
            result.update(engineering=engineering, rawPerTick=proof["rawPerTick"])
    if typ == 25:
        flags = s[6][1]
        action = struct.unpack_from("<H", record, flags + 14)[0]
        if (record[flags + 8:flags + 14] != bytes.fromhex("000001000000") or
                action != BIT_ACTIONS[spec["kind"]] or s[1][2] != device or
                s[5][2] != s[4][2] or record[s[4][0] - 2] != record[s[4][0] - 3]):
            raise ValueError("native bit write device/address or action differs")
        result["action"] = spec["kind"]
    return result
