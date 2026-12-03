# Source: pcyamzguy12138/weintek-hmi-mcp
"""Qualified public factory picture bank and shared drawing-property records.

No customer donor or project is used. The format profile is bounded to the
official clean-lab factory image, qualified through its full SHA and exemplars.
Adding bitmap data/groups reuses existing class records, not guessed classes.
"""
import struct
import uuid

if __package__:
    from . import native, art_library
else:
    import native, art_library


FACTORY_SHA = "4a6f1a02562144916216e4f88c594eff9619bce0f8b6ab021b096a86741896d7"
PREFIX_SHA = "15ce5223aa94687f049f68294bff2d58db786c32f7408096457baccb52af80d5"
COUNT = 321
GROUP_CLASS = b"class PicGroup<class BitmapPicture>"
IMAGE_CLASS = b"class BitmapPicture"
GROUP_HEAD = bytes.fromhex("01040100")
STATE_HEAD = bytes.fromhex("020401000100")
META = bytes.fromhex("0000000000000000ffffff00")
FLBX_META = bytes.fromhex("000000000000ffffff00")
U16 = lambda v:struct.pack("<H",v)
U32 = lambda v:struct.pack("<I",v)


def banks(body):
    if native.digest(body[:COUNT]) != PREFIX_SHA:raise ValueError("unqualified factory picture-bank prefix")
    p = COUNT;size = len(body)
    def take(n):
        nonlocal p
        if n < 0 or n > size-p:raise ValueError("truncated native artwork record")
        b = body[p:p+n];p += n;return b
    def expect(value):
        if take(len(value)) != value:raise ValueError("unsupported native picture framing at " + str(p-len(value)))
    def uint(n):return int.from_bytes(take(n),"little")
    count = uint(4)
    if not 1 <= count <= 4096:raise ValueError("invalid native asset count")
    assets = {}
    for _ in range(count):
        start = p;expect(b"\xff");uid = take(16);length = uint(4)
        if uid in assets or not 0 < length <= 32*1024**2:raise ValueError("invalid/duplicate native asset")
        offset = p;blob = take(length)
        assets[uid] = dict(start=start,end=p,offset=offset,length=length,sha256=native.digest(blob),
                           codec="PNG" if blob.startswith(art_library.PNG) else "BMP" if blob.startswith(b"BM") else "JPEG" if blob.startswith(b"\xff\xd8") else "unknown")
    if list(assets) != sorted(assets):raise ValueError("native asset UUID map is not in canonical byte order")
    bank_end = p;expect(bytes.fromhex("040000000000"));group_count_at = p;n = uint(4)
    if not 1 <= n <= 1024:raise ValueError("invalid native group count")
    groups = [];first_state = True
    for index in range(n):
        start = p
        if index == 0:
            expect(bytes.fromhex("01000100")+U16(len(GROUP_CLASS))+GROUP_CLASS+b"\x01\x04")
        else:expect(GROUP_HEAD)
        length = uint(2)
        if length > 1024:raise ValueError("native group label too long")
        name = take(length).decode("utf8");states = uint(4)
        if not 1 <= states <= 1024:raise ValueError("invalid native state count")
        images = []
        for state in range(states):
            if first_state:
                expect(bytes.fromhex("01000100")+U16(len(IMAGE_CLASS))+IMAGE_CLASS+bytes.fromhex("02040100"));first_state = False
            else:expect(STATE_HEAD)
            ref_at = p;uid = take(16);metadata = take(12)
            # Existing state metadata is opaque and preserved, never translated.
            if uid not in assets:raise ValueError(f"unknown native bitmap reference: {index}:{state} {uid.hex()}")
            images.append(dict(asset=uid.hex(),referenceOffset=ref_at,metadata=metadata.hex(),**assets[uid]))
        guid = take(16)
        if any(g["guid"] == guid.hex() for g in groups):raise ValueError("duplicate native group GUID")
        groups.append(dict(index=index,name=name,guid=guid.hex(),start=start,end=p,states=images))
    if body[p:p+8] != bytes.fromhex("000003007f000000"):
        raise ValueError("native group table does not end at the qualified next-section boundary")
    return dict(assets=assets,bankEnd=bank_end,groups=groups,groupCountAt=group_count_at,groupsEnd=p)


def visible_toggle(source,action="切换"):
    """Build a state-following bit button with the same read and write endpoint."""
    s=native.fields(source);flags=s[6][1];own=s[11][1];common=s[13][0]-94
    if source[2]!=23 or common-own!=9 or s[7][0]-flags!=40:raise ValueError("Unrecognized factory lamp layout")
    code=native.typed_controls.BIT_ACTIONS[action]
    return native.splice(source,[(2,3,b"\x1b"),(flags+8,flags+10,b"\x01\x00"),(flags+14,flags+16,U16(code)),
        (*s[1][:2],native.string(s[2][2])),(*s[5][:2],native.string(s[4][2])),(s[4][0]-2,s[4][0]-1,source[s[4][0]-3:s[4][0]-2]),
        (own,common,struct.pack("<IH",2,0)),(common,common+1,b"\x1b")])


def drawing(record):
    if record[2] not in (23,25,27):raise ValueError("native artwork currently supports only qualified two-state bit buttons/lamps")
    fields = native.fields(record);last = 16 if record[2] == 23 else 15;end = fields[last][1]
    if len(record)-end != 449 or record[end+13:end+16] != b"\x01\x00\x00":
        raise ValueError("unsupported shared bit drawing-property boundary")
    at = end+16
    tail = record[at:]
    if len(tail) != 433 or tail[36:42] != bytes.fromhex("010100300000"):
        raise ValueError("unrecognized bit drawing-property suffix")
    mode = struct.unpack_from("<I",tail,20)[0]
    if mode not in (0,1):raise ValueError("unqualified picture/shape selector")
    return dict(referenceOffset=at,group=tail[:16].hex(),selectorOffset=at+20,selector=mode,tail=tail)


def qualify(factory):
    if native.digest(factory) != FACTORY_SHA:raise ValueError("requires the exact public clean-lab official factory")
    _,body = native.decode(factory);bank = banks(body)
    # Both are actual objects in the official image. Their entire shared tail
    # differs only in the existing group reference and the picture/shape selector.
    pictured = body[3534226:3534226+885]
    plain_lamp = body[3317426:3317426+993]
    plain_bit = body[3328277:3328277+990]
    a,b,c = map(drawing,(pictured,plain_lamp,plain_bit))
    expected = [g for g in bank["groups"] if g["name"] == "Check"]
    if (len(expected) != 1 or any(s["metadata"] != META.hex() for s in expected[0]["states"])
            or a["group"] != expected[0]["guid"] or a["selector"] != 0
            or b["group"] != "00"*16 or b["selector"] != 1 or b["tail"] != c["tail"]):
        raise ValueError("factory picture/plain-bit exemplars do not establish the shared drawing layout")
    masked = bytearray(a["tail"]);masked[:16] = bytes(16);struct.pack_into("<I",masked,20,1)
    if bytes(masked) != b["tail"]:raise ValueError("factory drawing tails differ outside the two qualified fields")
    return dict(factorySha256=FACTORY_SHA,plainTailSha256=native.digest(b["tail"]),
                commonDrawingLayoutVerified=True,exampleGroup=expected[0]["guid"],
                pictureFields=["group GUID at font-tail+16","factory picture/shape selector at reference+20"])


def bind_record(record, group, qualification):
    info = drawing(record);tail = bytearray(info["tail"])
    masked = bytearray(tail);masked[:16] = bytes(16);struct.pack_into("<I",masked,20,1)
    if native.digest(masked) != qualification["plainTailSha256"]:
        raise ValueError("target drawing properties differ from the qualified factory bit layout")
    at = info["referenceOffset"]
    out = native.splice(record,[(at,at+16,bytes.fromhex(group)),
                              (info["selectorOffset"],info["selectorOffset"]+4,U32(0))])
    changed = [i for i,(a,b) in enumerate(zip(record,out)) if a != b]
    if any(i not in range(at,at+16) and i not in range(at+20,at+24) for i in changed):
        raise ValueError("write escaped native picture reference fields")
    actual = drawing(out)
    if actual["group"] != group or actual["selector"] != 0:raise ValueError("native picture reference did not read back")
    return out


def add_group(body, parsed, pngs, name):
    if (not isinstance(name,str) or not name.isascii() or not name.isprintable() or not 1 <= len(name) <= 48
            or any(g["name"] == name for g in parsed["groups"])):
        raise ValueError("new native group needs a unique 1..48 printable ASCII label")
    if len(pngs) != 2:raise ValueError("native import requires exactly two single PNG states")
    infos = [art_library._png(p) for p in pngs]
    if len({(p["width"],p["height"]) for p in infos}) != 1:raise ValueError("two imported states must have the same pixel size")
    assets = {uid:body[v["start"]:v["end"]] for uid,v in parsed["assets"].items()}
    refs = []
    for png,info in zip(pngs,infos):
        uid = uuid.uuid5(uuid.NAMESPACE_URL,"weintek-public-native-art/png/"+info["sha256"]).bytes
        record = b"\xff"+uid+U32(len(png))+png
        if uid in assets and assets[uid] != record:raise ValueError("native asset UUID collision")
        assets[uid] = record;refs.append(uid)
    identity = native.digest(b"".join(refs)+name.encode("ascii"))
    guid = uuid.uuid5(uuid.NAMESPACE_URL,"weintek-public-native-art/group/"+identity).bytes
    if any(g["guid"] == guid.hex() for g in parsed["groups"]):raise ValueError("native group GUID already exists")
    entry = GROUP_HEAD+U16(len(name))+name.encode("ascii")+U32(2)
    entry += b"".join(STATE_HEAD+uid+META for uid in refs)+guid
    # No new class is introduced: these are the already qualified class-1/2
    # reference records, with the same two-state structure as the factory Check.
    edits = [(COUNT,parsed["bankEnd"],U32(len(assets))+b"".join(assets[uid] for uid in sorted(assets))),
             (parsed["groupCountAt"],parsed["groupCountAt"]+4,U32(len(parsed["groups"])+1)),
             (parsed["groupsEnd"],parsed["groupsEnd"],entry)]
    return edits,guid.hex(),infos


def project_group(parsed, group, indices, name):
    """Copy two actual BitmapPicture records, preserving asset GUID/opaque metadata."""
    if (not isinstance(name,str) or not name.isascii() or not name.isprintable() or not 1 <= len(name) <= 48
            or any(g["name"] == name for g in parsed["groups"])):
        raise ValueError("projected native group needs a unique 1..48 printable ASCII label")
    selected = [group["states"][i] for i in indices]
    states = b"".join(STATE_HEAD+bytes.fromhex(s["asset"])+bytes.fromhex(s["metadata"]) for s in selected)
    guid = uuid.uuid5(uuid.NAMESPACE_URL,"weintek-public-native-art/project/"+native.digest(name.encode()+states)).bytes
    if any(g["guid"] == guid.hex() for g in parsed["groups"]):raise ValueError("native group GUID already exists")
    entry = GROUP_HEAD+U16(len(name))+name.encode()+U32(2)+states+guid
    return [(parsed["groupCountAt"],parsed["groupCountAt"]+4,U32(len(parsed["groups"])+1)),
            (parsed["groupsEnd"],parsed["groupsEnd"],entry)],guid.hex()
