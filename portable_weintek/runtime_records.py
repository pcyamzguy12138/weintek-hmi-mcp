# Source: pcyamzguy12138/weintek-hmi-mcp
"""Bounded, read-only decoders for the public compiled-project record profile.

All offsets in returned evidence refer to the actual archive project member.
No editor, source project, network, executable inspection or side database is
used. Unrecognized records are retained as unsupported, not guessed.
"""
import hashlib
import io
from ipaddress import IPv4Address
import math
from pathlib import Path
import re
import struct
import tarfile

MAX_PROJECT = 200 * 1024**2
MAX_ARCHIVE = 512 * 1024**2
TYPES = {3: "INT16", 4: "UINT16", 5: "INT32", 6: "UINT32", 9: "FLOAT32"}
AREAS = {0: "LB", 8: "LW", 1: "1x", 2: "0x", 9: "3x", 11: "4x"}
COILS = {0: "置位", 1: "复位", 2: "切换", 3: "点动"}
WORD_LAMP_HEADERS=(b"WL\x4d\0\0\x02\0",b"WL\x4d\0\x40\x02\0")


def block(data, at, size):
    if type(at) is not int or type(size) is not int or at < 0 or size < 0 or at + size > len(data):
        raise ValueError("truncated or out-of-range record")
    return data[at:at + size]


def number(data, at, fmt="H"):
    size = struct.calcsize("<" + fmt)
    return struct.unpack("<" + fmt, block(data, at, size))[0]


def text(data, at, empty=False):
    size = number(data, at)
    if not (0 if empty else 1) <= size <= 4096:
        raise ValueError("unsupported length-prefixed text")
    value = block(data, at + 2, size).decode("utf-8")
    if not value.isprintable() and value:
        raise ValueError("non-printable name")
    return value, at + 2 + size


def unique(data, marker):
    if data.count(marker) != 1:
        raise ValueError("marker is absent or ambiguous: " + repr(marker))
    return data.index(marker)


def archive(path):
    p = Path(path).resolve(strict=True)
    if p.suffix.lower() != ".cxob" or not 0 < p.stat().st_size <= MAX_ARCHIVE:
        raise ValueError("runtime must be a bounded CXOB file")
    with p.open("rb") as f:
        raw = f.read(MAX_ARCHIVE + 1)
    if len(raw) > MAX_ARCHIVE:
        raise ValueError("CXOB exceeds size limit")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as arc:
        found = [m for m in arc if m.name.removeprefix("./") in ("mt8000/project", "project")]
        if len(found) != 1 or not found[0].isfile() or not 0 < found[0].size <= MAX_PROJECT:
            raise ValueError("CXOB must have one bounded regular project member")
        with arc.extractfile(found[0]) as stream:
            data = stream.read(MAX_PROJECT + 1)
        if len(data) != found[0].size:
            raise ValueError("truncated project member")
    if not data.startswith(b"MT8000Series"):
        raise ValueError("unsupported compiled project family")
    return data, dict(runtimeSha256=hashlib.sha256(raw).hexdigest(),
                      projectSha256=hashlib.sha256(data).hexdigest(),
                      projectBytes=len(data), member=found[0].name.removeprefix("./"))


def devices(data):
    matches = []
    for m in re.finditer(re.escape(b"\0\x09\0Local HMI"), data):
        at = m.start()
        count = number(data, at - 4, "I") if at >= 4 else 0
        if not 1 <= count <= 128:
            continue
        rows, pos = [], at
        try:
            for index in range(count):
                if block(data, pos, 1)[0] != index:
                    raise ValueError("nonsequential device slots")
                name, end = text(data, pos + 1)
                rows.append(dict(slot=index, name=name, recordOffset=pos))
                pos = end
            if data[pos:pos + 2] in (b"RE",b"LF") and len({v["name"] for v in rows}) == count:
                matches.append((rows, pos))
        except (ValueError, UnicodeError):
            continue
    if len(matches) != 1:
        raise ValueError("device name directory is absent or ambiguous")
    rows, recipe_start = matches[0]
    if data[32:36] != b"DT" + struct.pack("<H", len(rows)):
        raise ValueError("driver and device-directory counts disagree")
    if data[36:38] != b"DE" or number(data, 38) != 255:
        raise ValueError("unsupported local driver record")
    rows[0].update(driver=number(data, 38), transport="local", endpointStatus="not-applicable")
    for row in rows[1:]:
        at = 238 + 94 * (row["slot"] - 1)
        if data[at:at + 4] != b"DE\x3a\0":
            row.update(endpointStatus="unsupported", reason="unrecognized driver record profile")
            continue
        r = block(data, at, 94)
        row.update(driver=58, transport="tcp", ip=str(IPv4Address(r[14:18])),
                   port=number(r, 12), station=number(r, 24), endpointOffset=at,
                   endpointStatus="decoded")
    return rows, recipe_start


def binding(record, at, devs, bit=False):
    header = block(record, at, 21)
    slot, mode, station, sentinel, code = header[:5]
    if slot >= len(devs) or mode != 4 or sentinel != 255 or code not in AREAS:
        raise ValueError("unsupported direct-address block")
    area = AREAS[code]
    if slot == 0 and area not in ("LB", "LW") or slot and area not in ("1x", "0x", "3x", "4x"):
        raise ValueError("device slot and area disagree")
    if bit != (area in ("LB", "1x", "0x")):
        raise ValueError("address area and numeric/bit mode disagree")
    offset = number(record, at + 17, "I")
    stride = 1 if bit else 2
    if offset % stride:
        raise ValueError("unaligned word address")
    value = offset // stride + bool(slot)
    if value > 65535:
        raise ValueError("address exceeds supported range")
    endpoint = devs[slot]
    if slot and endpoint.get("driver")!=58:
        raise ValueError("external device driver is not the supported Modbus TCP profile")
    if endpoint.get("station", 0) != station:
        raise ValueError("address station differs from decoded device endpoint")
    return dict(device=endpoint["name"], deviceSlot=slot, station=station, area=area,
                address=value, addressByteOffset=offset)


WINDOW_HEADER=re.compile(rb"WI.{18}WA\x26\x00",re.S)


def known_window_word(wid,word,ids):
    # Some editors put another listed window number here. Do not infer its role.
    return word in (0,60) or word!=wid and word in ids


def handle_boundary(data,headers=None):
    marker=b"HANDLE";first=data.find(marker)
    if first<0:raise ValueError("resource table marker is absent")
    if data.find(marker,first+len(marker))<0:return first
    if headers is None:headers=[(number(m[0],2),m.start()) for m in WINDOW_HEADER.finditer(data)]
    found=[];ids={w for w,_ in headers}
    for (wid,start),end in zip(headers,[a for _,a in headers[1:]]+[len(data)]):
        n=number(data,start+8);pos=start+20
        if not known_window_word(wid,number(data,start+10),ids) or not 1<=n<=4096:continue
        for _ in range(n):
            if pos+4>end:break
            size=number(data,pos+2)+2
            if size<4 or pos+size>end:break
            pos+=size
        else:
            if (pos+10<=end and data.startswith(marker,pos) and 1<=number(data,pos+6)<=30000
                and data.startswith(b"HA",pos+8)):found.append(pos)
    if len(found)!=1:raise ValueError("resource table boundary is absent or ambiguous after window records")
    return found[0]


def assets(data):
    at=handle_boundary(data)
    end=unique(data,b"EVENT_LOG") if b"EVENT_LOG" in data else unique(data,b"MACRO_ID")
    count = number(data, at + 6)
    if not 0 < count <= 30000 or end <= at + 8:
        raise ValueError("unsupported graphic-resource table")
    positions = [at + 8 + m.start() for m in re.finditer(b"HA", data[at + 8:end])]
    if b"EVENT_LOG" not in data and len(positions)>=count:
        # Event-free builds end the handle table before connection settings; "ENHANCED"
        # in that later section is not another HA resource.
        final=positions[count-1]
        if data[final:final+3]!=b"HA\x04" or not 1<=data[final+3]<=8:raise ValueError("unknown final event-free handle")
        cursor=final_text_end(data,final,end)
        boundary=b"\x06\0HMI Connection"
        if not (data.startswith(b"\0FONTNAME\0\0PLC_NAMX",cursor) or
                any(data.startswith(bytes(pad)+boundary,cursor) for pad in (38,39))):
            raise ValueError("event-free table end not recognized")
        if any(off<cursor for off in positions[count:]):raise ValueError("ambiguous final text handle")
        positions=positions[:count];end=cursor
    if len(positions) != count:
        raise ValueError("resource index ambiguous; unframed HA bytes prevent safe text lookup")
    return [data[a:z] for a, z in zip(positions, positions[1:] + [end])]


def captions(resources, index):
    if not 0 <= index < len(resources):
        raise ValueError("graphic-resource reference is out of range")
    r = resources[index]
    if len(r) < 4 or not r.startswith(b"HA\x04") or not 1 <= r[3] <= 8:
        raise ValueError("resource is not a supported text-state record")
    return _caption_rows(r)[0]


def _caption_rows(r):
    pos, values = 4, []
    for _ in range(r[3]):
        h = block(r, pos, 22)
        size = number(h, 15)
        if size > 4096:
            raise ValueError("text state is oversized")
        raw = block(r, pos + 22, size)
        if block(r, pos + 22 + size, 1) != b"\0":
            raise ValueError("text state terminator missing")
        value = raw.decode("utf-8")
        values.append(dict(text=value, fontId=h[13], fontSize=h[14],
                           color="#" + h[9:12].hex().upper()))
        pos += 22 + size
    return values,pos


def final_text_end(data,start,end):
    if data[start:start+3]!=b"HA\x04" or not 1<=data[start+3]<=8:raise ValueError("unknown final text resource")
    # The repeated-state stride is 22 + UTF-8 length, with one final terminator.
    _,used=_caption_rows(data[start:end])
    return start+used+1


def word_caption_slots(resource, count):
    # The paired vendor label bank confirms twelve consecutive language blocks,
    # each containing the object's states (not the bank's full row count).
    if (len(resource)<5 or resource[:3]!=b"HA\x14" or count<1 or resource[3]!=12*count
            or resource[4]!=0):
        raise ValueError("unsupported word-label slot layout")
    rows,end=_caption_rows(resource)
    if resource[end:]!=b"\0":raise ValueError("word-label resource framing differs")
    return [rows[i:i+count] for i in range(0,len(rows),count)]


def state_word_binding(record, at, devs):
    h=block(record,at,21)
    if h[4]==0x98:
        if (h[:5]!=bytes.fromhex("00 04 00 ff 98") or h[5:11]!=bytes(6) or h[11] not in (4,132) or
                h[12:17]!=bytes(5) or not devs or devs[0].get("name")!="Local HMI" or devs[0].get("driver")!=255):
            raise ValueError("unqualified viewer-local word binding")
        off=number(h,17,"I")
        if off%2 or off//2>65535:raise ValueError("invalid PLW word offset")
        return dict(device="Local HMI",deviceSlot=0,station=0,area="PLW",address=off//2,addressByteOffset=off)
    point=binding(record,at,devs)
    if point["deviceSlot"]!=0 or point["area"]!="LW":raise ValueError("expected direct LW or PLW readback")
    return point


def _control(r, offset, devs, resources):
    tag = r[:2]
    result = dict(recordTag=tag.decode("ascii", errors="replace"), recordOffset=offset,
                  recordBytes=len(r), decoded=True, evidence="cxob-bytes")
    if tag == b"WA" and r[:4] == b"WA\x26\0" and len(r) == 40:
        return dict(result, kind="window-background")
    if len(r) < 15:
        raise ValueError("control is too short for a rectangle")
    result["rect"] = list(struct.unpack_from("<4H", r, 7))
    if (r[:7]==b"DW\x39\0\0\0\0" and len(r)==59 and r[15] in (0,1) and r[16] in (0,255)
        and r[17]==0 and r[18]<=8 and not any(r[j] for j in (22,26,30)) and
        r[31:]==bytes.fromhex("ffff0200000010000400")+bytes(18)):
        x,y,u,v=result["rect"];line=r[15]==0
        if not line and (x>u or y>v) or line and (r[16]!=255 or not r[18]):raise ValueError("unsupported DW geometry")
        result.update(kind="直线" if line else "矩形",rect=[min(x,u),min(y,v),max(x,u)+1,max(y,v)+1],
                      drawing=dict(width=r[18],fill="#"+r[19:22].hex() if r[16]==0 else None,
                                   stroke="#"+r[27:30].hex() if r[18] else None,up=line and (x-u)*(y-v)<0))
        return result
    if (len(r)==79 and r[:7] in WORD_LAMP_HEADERS or
            len(r)==147 and r[:7] in (b"MS\x91\0\0\0\0",b"MS\x91\0\x40\x01\0")):
        switch=tag==b"MS";point=state_word_binding(r,15,devs)
        count=number(r,85 if switch else 61);index=number(r,95 if switch else 71)
        if not 1<=count<=256:raise ValueError("unsupported word-state count")
        result.update(point,kind="多态开关" if switch else "字状态指示灯",stateCount=count,writable=switch,
                      readBinding=point,captionResourceIndex=index,partialFields=["value-to-state map"]+(["switch policy"] if switch else []),
                      decodeScope="native state count and addresses; no value map or trigger inference")
        if switch:
            write=state_word_binding(r,36,devs)
            result["writeBinding"]=write
        if index==0xffff:result["captionStatus"]="no-resource"
        elif not resources:result["captionStatus"]="resources-not-loaded"
        else:
            if index>=len(resources):raise ValueError("word-state caption reference outside resource table")
            if resources[index].startswith(b"HA\x14"):
                try:slots=word_caption_slots(resources[index],count)
                except ValueError:result["captionStatus"]="unsupported-resource-format"
                else:result.update(captionStatus="select-language-slot",languageSlotCount=len(slots))
                return result
            resource=resources[index]
            try:
                if count<=8:states=captions(resources,index)
                else:
                    # A word lamp can have a larger ordinary caption list than a button.
                    if len(resource)<5 or resource[:3]!=b"HA\x04" or resource[3]!=count:
                        raise ValueError("unsupported word caption count")
                    states,end=_caption_rows(resource)
                    if resource[end:]!=b"\0":raise ValueError("word caption framing differs")
            except (ValueError,UnicodeError):result["captionStatus"]="unsupported-resource-format"
            else:
                if len(states)==count:result.update(textStates=states,captionStatus="decoded")
                else:result["captionStatus"]="resource-count-differs"
        return result
    if r[:7] in (b"AE\x85\0\x40\0\0",b"AE\x85\0\x40\0\x01",b"AE\x85\0\x40\x02\0",
                 b"AE\x86\0\0\0\0",b"AE\x86\0\0\x02\0",b"AE\x86\0\0\x03\0",b"AE\x87\0\x40\x02\x01") and len(r)==number(r,2)+2:
        point=state_word_binding(r,19,devs)
        writable=len(r)==136
        if (point["area"]=="LW" and (r[:7],len(r)) in ((b"AE\x85\0\x40\0\0",135),(b"AE\x86\0\0\x02\0",136))
            and 1<=r[125]<=32 and r[126:]==bytes([11,0,128+int(writable),8])+bytes(5+int(writable))):
            return dict(result,**point,kind="字符输入" if writable else "字符显示",readBinding=point,
                        dataType="STRING",span=r[125],writable=writable,termination="first-nul")
        return dict(result,**point,kind="字符对象",readBinding=point,partialFields=["input permission","length","encoding","byte order"],
                    decodeScope="read address and rectangle; input permission, length, encoding and byte order not inferred")
    if tag == b"TX" and len(r) == 17 and r[:7] == b"TX\x0f\0\x40\x02\0":
        index = number(r, 15)
        return dict(result, kind="文本", resourceIndex=index, textStates=captions(resources, index),
                    rectMeaning="compiled-text-draw-bounds-not-source-frame", anchor=result["rect"][:2])
    if tag == b"NE" and len(r) in (267, 268):
        writable = len(r) == 268
        if r[:7] != (b"NE\x0a\x01\0\0\0" if writable else b"NE\x09\x01\x40\0\0"):
            raise ValueError("unsupported numeric flags")
        point = binding(r, 19, devs)
        code = r[30]
        if code not in TYPES:
            raise ValueError("unsupported numeric format code")
        result.update(point, kind="数值输入" if writable else "数显", dataType=TYPES[code],
                      dataTypeCode=code, span=2 if code in (5, 6, 9) else 1,
                      decimals=r[126], writable=writable, engineeringEnabled=bool(r[124] & 16))
        if writable:
            result["limits"] = list(struct.unpack_from("<2d", r, 136))
            if not all(math.isfinite(v) for v in result["limits"]) or result["limits"][0] > result["limits"][1]:
                raise ValueError("non-finite numeric limits")
        if result["engineeringEnabled"]:
            result["engineering"] = list(struct.unpack_from("<2d", r, 152))
            if not all(math.isfinite(v) for v in result["engineering"]):
                raise ValueError("non-finite engineering bounds")
        return result
    if tag == b"BL" and r[:7] in (b"BLE\0\0\x02\0", b"BLE\0\x40\x02\0") and len(r) == 71:
        if bl_picture(r):result.update(pictureResourceIndex=number(r,63),pictureReferenceOffset=offset+63)
        return dict(result, **binding(r, 15, devs, True), kind="指示灯", dataType="BOOL", writable=False)
    if tag == b"TS" and len(r)==101 and (r[:7] in (b"TSc\0\0\0\0", b"TSc\0\0\x02\0", b"TSc\0\x40\x02\0") or _gated_ts(r)):
        if r[79] not in COILS:
            raise ValueError("unsupported coil action")
        read, write = binding(r, 15, devs, True), binding(r, 36, devs, True)
        if _gated_ts(r):
            gate=binding(r,57,devs,True)
            if gate["deviceSlot"]!=0 or gate["area"]!="LB" or r[79]!=2:raise ValueError("unsupported toggle condition")
            result["condition"]={k:gate[k] for k in ("area","address","device")}
            result["condition"].update(enableOn=not bool(r[5]&8),hide=bool(r[5]&2))
        if ts_picture(r):
            result.update(pictureResourceIndex=number(r,91),pictureReferenceOffset=offset+91)
        return dict(result, **write, kind=COILS[r[79]], actionCode=r[79], dataType="BOOL",
                    writable=True, readBinding=read, writeBinding=write)
    if tag == b"FK" and r[:7] == b"FKO\0\x40\0\0" and len(r) == 81:
        result.update(actionCode=r[59], resourceIndex=number(r, 71))
        result["textStates"] = captions(resources, result["resourceIndex"])
        if r[59] == 0:
            return dict(result, kind="换页", target=number(r, 60))
        if r[59] == 7 and number(r, 62) >= 0x8000:
            ident = number(r, 62) - 0x8000
            if number(r, 77) != ident:
                raise ValueError("macro-key ID mirror differs")
            return dict(result, kind="执行宏", macro=ident)
        raise ValueError("unsupported function-key action")
    if tag == b"SG" and r[:7] == b"SG\xe1\0\x40\0\0" and len(r) == 227:
        return dict(result, kind="趋势图", sampleIndex=r[83],
                    unsupportedFields=["scale", "channel styling", "live plot behavior"])
    if tag == b"ED" and r[:7] == b"ED\xfe\x01\0\0\0" and len(r) == 512:
        return dict(result, kind="事件列表", unsupportedFields=["column/filter configuration"])
    raise ValueError("unsupported control tag/flags/length")


def windows(data, devs, resources, selected=None):
    headers = [(number(m[0], 2), m.start()) for m in WINDOW_HEADER.finditer(data)]
    ids={wid for wid,_ in headers}
    if not headers or len(ids) != len(headers):
        raise ValueError("window headers missing or duplicated")
    resource_start = handle_boundary(data,headers)
    rows = [];groups=None
    for (wid, start), end in zip(headers, [p for _, p in headers[1:]] + [resource_start]):
        row = dict(id=wid, canvas=[number(data, start + 4), number(data, start + 6)],
                   recordOffset=start, recordBytes=end - start, declaredRecords=number(data, start + 8),
                   headerWord10=number(data,start+10),
                   controls=[], issues=[])
        if selected is not None and wid not in selected:
            row["status"] = "not-selected"
            rows.append(row)
            continue
        pos = start + 20
        if not known_window_word(wid,row["headerWord10"],ids) or not 1 <= row["declaredRecords"] <= 4096 or end <= pos:
            raise ValueError("invalid window record count or extent")
        for child_index in range(row["declaredRecords"]):
            if pos + 4 > end:
                row["issues"].append(dict(offset=pos, reason="truncated window child header"))
                break
            size = number(data, pos + 2) + 2
            if size < 4 or pos + size > end:
                row["issues"].append(dict(offset=pos, reason="window child record extent differs"))
                break
            r = block(data, pos, size)
            background = child_index == 0 and r[:4] == b"WA\x26\0" and size == 40
            try:
                if (r[:2] == b"WA") != background:
                    raise ValueError("background record is missing, misplaced or malformed")
                obj = _control(r, pos, devs, resources)
                if "pictureResourceIndex" in obj:
                    if groups is None:
                        if __package__:from .native_art_runtime import gallery
                        else:from native_art_runtime import gallery
                        groups=gallery(data)
                    obj.update(pictureStates=groups[obj["pictureResourceIndex"]],
                               pictureEvidence=f"{obj['recordTag']} +{obj['pictureReferenceOffset']-pos} -> GL/BE ordered states")
            except (ValueError, UnicodeError, IndexError) as exc:
                obj = dict(kind="unsupported", recordTag=r[:2].decode("ascii", errors="replace"),
                           recordOffset=pos, recordBytes=size, decoded=False, reason=str(exc))
                if len(r)==79 and r[:7] in WORD_LAMP_HEADERS:
                    rect=list(struct.unpack_from("<4H",r,7));n=number(r,61)
                    if rect[0]<rect[2] and rect[1]<rect[3] and 1<=n<=256:
                        obj["wordLampEnvelope"]=dict(rect=rect,declaredStateCount=n,
                            scope="framed WL dimensions and count only; no address, mode or state map")
            if not background:
                row["controls"].append(obj)
            pos += size
        if pos != end:
            row["issues"].append(dict(offset=pos, reason="window child stream does not end at next window"))
        if row["headerWord10"] and row["issues"]:row["controls"]=[]
        row["status"] = "decoded" if not row["issues"] and all(o["decoded"] and not o.get("partialFields") for o in row["controls"]) else "partial"
        rows.append(row)
    return rows


def macros(data):
    pos = unique(data, b"MACRO_ID") + 8
    count = number(data, pos)
    if count > 1024:
        raise ValueError("oversized macro directory")
    pos, rows = pos + 2, []
    for index in range(count):
        h = block(data, pos, 69)
        name_bytes, sep, padding = h[:60].partition(b"\0")
        length = number(h, 65, "I")
        if not sep or not 0 < length <= 1024**2:
            raise ValueError("unsupported macro name/source framing")
        name = name_bytes.decode("utf-8")
        raw = block(data, pos + 69, length)
        source = raw.decode("utf-8")
        lines = [s.strip() for s in source.splitlines() if s.strip() and not s.lstrip().startswith("//")]
        if (not name.isprintable() or not name or not lines
                or not any(re.fullmatch(r"macro_command\s+main\s*\(\s*\)", line, re.I) for line in lines)
                or not re.fullmatch(r"end\s+macro_command", lines[-1], re.I)):
            raise ValueError("macro source delimiter/encoding not confirmed")
        rows.append(dict(id=index, name=name, sourceText=source, sourceOffset=pos + 69,
                         sourceBytes=length, sourceSha256=hashlib.sha256(raw).hexdigest(),
                         evidence="embedded-runtime-source-not-bytecode-execution-proof"))
        pos += 69 + length
    if len({v["name"] for v in rows}) != count:
        raise ValueError("duplicate macro names")
    return rows


def recipes(data, recipe_start):
    if recipe_start is None:raise ValueError("device directory not located")
    if data[recipe_start:recipe_start+2]==b"LF":return []
    if block(data, recipe_start, 4) != b"RE\x01\0":
        raise ValueError("unsupported recipe directory")
    count = number(data, recipe_start + 4, "I")
    if count > 128:
        raise ValueError("oversized recipe directory")
    candidates = {}
    marker = b"\x06\x02\0\x09\0Selection"
    for m in re.finditer(re.escape(marker), data):
        name_end = m.start() - 8
        for size in range(1, 65):
            at = name_end - 2 - size
            if at < 4 or number(data, at) != size:
                continue
            raw_name = block(data, at + 2, size)
            if (re.fullmatch(rb"[A-Za-z_][A-Za-z0-9_]{0,63}", raw_name)
                    and data[at - 4:at - 2] in (b"\x01\0", b"\x02\0")
                    and 1 <= number(data, at - 2) <= 4096
                    and 5 <= number(data, name_end, "I") <= 1024):
                candidates.setdefault(raw_name.decode("ascii"), []).append(at)
    if len(candidates) != count:
        raise ValueError("recipe directory count and recognizable mirrored tables disagree")
    output = []
    for name, positions in candidates.items():
        positions = sorted(set(positions))
        if len(positions) != 2:
            raise ValueError("recipe table does not have exactly two recognized copies")
        a, b = positions
        slots = number(data, a - 2)
        if number(data, b - 2) != slots:
            raise ValueError("recipe slot counts differ")
        pos, mirror = a + 2 + len(name), b + 2 + len(name)
        fields_count = number(data, pos, "I")
        if fields_count * slots > 250000 or number(data, mirror, "I") != fields_count:
            raise ValueError("recipe field counts differ or exceed limit")
        pos, mirror = pos + 4, mirror + 4
        fields, rows = [], [dict() for _ in range(slots)]
        for _ in range(fields_count):
            h = pos + 4
            code, width = data[h], number(data, h + 1)
            field, fmt = text(data, h + 3)
            if code != 6 or width != 2 or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", field):
                raise ValueError("only mirrored UINT16 recipe columns are qualified")
            if field in [f["name"] for f in fields] or number(data, fmt + 3, "I") != slots:
                raise ValueError("recipe field names/counts differ")
            header = block(data, h, fmt + 7 - h)
            found = data.find(header, mirror, mirror + 4096 + len(header))
            if found < 0:
                raise ValueError("recipe mirror field missing")
            pos, mirror = fmt + 7, found + len(header)
            values = block(data, pos, 6 * slots)
            if block(data, mirror, 6 * slots) != values:
                raise ValueError("recipe mirror cell bytes differ")
            for i in range(slots):
                if number(values, i * 6, "I") != 2:
                    raise ValueError("recipe cell width differs")
                rows[i][field] = number(values, i * 6 + 4)
            fields.append(dict(name=field, dataType="UINT16", width=2))
            pos, mirror = pos + 6 * slots, mirror + 6 * slots
        output.append(dict(name=name, fields=fields, rows=rows, slots=slots,
                           mirrorVerified=True, recordOffsets=positions, evidence="two-runtime-copies"))
    return output


def alarms(data, devs, resources):
    marker = b"EVENT_LOG\0\x01"
    count = number(data, unique(data, marker) + len(marker))
    if count > 1024:
        raise ValueError("oversized alarm table")
    positions = [m.start() for m in re.finditer(re.escape(b"EL\xd5\0\0\0\0"), data)]
    if len(positions) != count:
        raise ValueError("alarm count and recognized EL record count differ")
    rows = []
    for index, at in enumerate(positions):
        r = block(data, at, 215)
        point = binding(r, 7, devs)
        code = r[79]
        if r[72] != 1 or r[71] > 3 or code not in (0, 1, 2):
            raise ValueError("unsupported word alarm mode/priority/condition")
        threshold = number(r, 80, "d")
        if not math.isfinite(threshold):
            raise ValueError("non-finite alarm threshold")
        asset = number(r, 113)
        states = captions(resources, asset)
        rows.append(dict(index=index, **point, category=r[70], level=r[71],
                         condition={0: "<", 1: ">", 2: "=="}[code], threshold=threshold,
                         message=states[0]["text"], resourceIndex=asset, recordOffset=at,
                         unsupportedFields=["acknowledgement/history policy", "physical trigger behavior"]))
    return rows
def _gated_ts(r):
    return len(r)==101 and r[:4]==b"TSc\0" and r[4] in (0,64) and r[5] in (1,3,9,11) and r[6]==0


def ts_picture(record):
    if _gated_ts(record):
        record=record[:5]+b"\x02"+record[6:]
    # The textless compiler profile uses the same header for pictured and plain TS.
    # Qualified visible toggle compiled without captions: no shape/caption resource,
    # separate render flags, with a populated GL index in the pictured counterpart.
    if (len(record)==101 and record[:7]==b"TSc\0\0\x02\0"
            and record[77:79]==bytes.fromhex("00 01") and record[79] in COILS
            and record[80:83]==bytes.fromhex("00 00 ff") and record[83]==(1 if record[79]==2 else 2)
            and record[84:89]==bytes.fromhex("80 00 00 00 00")
            and number(record,89)==0xffff and number(record,93)==0xffff
            and record[95:]==bytes.fromhex("02 00 00 00 00 00")):
        return number(record,91)!=0xffff
    return (len(record) == 101 and record[:7] in (b"TSc\0\x40\x02\0", b"TSc\0\0\0\0")
            and number(record, 91) != 0xffff and
            (record[4] == 0x40 or number(record, 89) == 0xffff))


def bl_picture(record):
    # +61 is the unused shape, +63 the picture, +65 may also reference a
    # caption. Official paired plain/pictured lamps keep that caption unchanged.
    return (len(record) == 71 and record[:7] in (b"BLE\0\x40\x02\0", b"BLE\0\0\x02\0")
            and number(record,63) != 0xffff
            and (record[4] == 0x40 or number(record,61) == 0xffff and
                 (number(record,65) == 0xffff or record[67:71] == b"\x01\0\0\0")))


