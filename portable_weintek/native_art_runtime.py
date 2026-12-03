# Source: pcyamzguy12138/weintek-hmi-mcp
"""Read actual framed TS/BL bitmap references, not PNG containment, from CXOB.

run({runtime, runtime_sha256, targets:[{window, rect, state_sha256:[OFF,ON],
     device?, area?, address?, action?}]}). Read-only; no compiler/GUI actions.
Only the established pictured TS (101 bytes) / BL (71 bytes) profiles are decoded. Unknown
flags or transcoded images produce a mismatch/error, never a guessed match.
"""
import re
import struct

if __package__:
    from . import runtime_records as rr, native, art_library
else:
    import runtime_records as rr
    import native, art_library


def gallery(data):
    matches = []
    for m in re.finditer(rb"GL..BE",data,re.S):
        p = m.start();count = rr.number(data,p+2);p += 4;groups = []
        if not 1 <= count <= 4096:continue
        try:
            for _ in range(count):
                if rr.block(data,p,2) != b"BE":raise ValueError("missing BE group frame")
                n = rr.number(data,p+2);p += 4
                if not 1 <= n <= 1024:raise ValueError("invalid runtime picture state count")
                images = []
                for state in range(n):
                    header = rr.block(data,p,10);tag = header[:2]
                    if tag not in (b"PN",b"BP",b"VG"):raise ValueError("unsupported runtime image tag")
                    length = rr.number(data,p+6,"I");p += 10
                    if not 0 < length <= 32*1024**2:raise ValueError("invalid runtime image length")
                    blob = rr.block(data,p,length)
                    image = dict(state=state,sha256=native.digest(blob),codec=tag.decode("ascii"),
                                 offset=p,length=length)
                    if blob.startswith(art_library.PNG):
                        info = art_library._png(blob);image.update(width=info["width"],height=info["height"])
                    images.append(image);p += length
                groups.append(images)
            if rr.block(data,p,2) != b"sl":raise ValueError("GL end does not match next section")
            matches.append(groups)
        except (ValueError,struct.error):continue
    if len(matches) != 1:raise ValueError("complete runtime GL bitmap-group table absent or ambiguous")
    return matches[0]


def run(args):
    if not isinstance(args,dict) or set(args) != {"runtime","runtime_sha256","targets"}:
        raise ValueError("requires runtime, runtime_sha256, targets")
    data,receipt = rr.archive(args["runtime"])
    if receipt["runtimeSha256"] != args["runtime_sha256"]:raise ValueError("runtime SHA256 mismatch")
    targets = args["targets"]
    if not isinstance(targets,list) or not targets:raise ValueError("nonempty runtime targets required")
    seen = set()
    for t in targets:
        if (not isinstance(t,dict) or not {"window","rect","state_sha256"} <= set(t)
                or set(t)-{"window","rect","state_sha256","device","area","address","station","action"}):
            raise ValueError("invalid runtime target fields")
        if "station" in t and (type(t["station"])!=int or not 0<=t["station"]<=255):raise ValueError("invalid station")
        box = t["rect"]
        if (type(t["window"]) is not int or not isinstance(box,list) or len(box) != 4
                or any(type(v) is not int for v in box) or not (0 <= box[0] < box[2] <= 65535 and 0 <= box[1] < box[3] <= 65535)):
            raise ValueError("invalid runtime window or rectangle")
        if not isinstance(t["state_sha256"],list) or len(t["state_sha256"]) != 2 or any(
                not isinstance(s,str) or not re.fullmatch("[0-9a-f]{64}",s) for s in t["state_sha256"]):
            raise ValueError("exactly two ordered lowercase PNG SHA256 values required")
        key = (t["window"],tuple(box))
        if key in seen:raise ValueError("duplicate window/rectangle target")
        seen.add(key)
    groups = gallery(data);devs,_ = rr.devices(data)
    windows = rr.windows(data,devs,[],{t["window"] for t in targets});results = []
    for target in targets:
        wins = [w for w in windows if w["id"] == target["window"]]
        if len(wins) != 1 or wins[0]["issues"]:raise ValueError("target window absent or child framing invalid")
        candidates = []
        for c in wins[0]["controls"]:
            rec = rr.block(data,c["recordOffset"],c["recordBytes"])
            if rec[:2] in (b"TS",b"BL") and len(rec) >= 15 and list(struct.unpack_from("<4H",rec,7)) == target["rect"]:
                candidates.append((c,rec))
        if len(candidates) != 1:raise ValueError("pictured switch is absent or ambiguous at window/rectangle")
        c,r = candidates[0]
        if r[:2] == b"TS":
            if not rr.ts_picture(r):raise ValueError("unsupported/non-picture TS flags or length; will not interpret a dormant resource field")
            if r[79] not in rr.COILS:raise ValueError("unsupported TS action")
            read,write = rr.binding(r,15,devs,True),rr.binding(r,36,devs,True)
            if read != write:raise ValueError("TS read/write addresses differ")
            ref_at = 91;action = rr.COILS[r[79]];writable = True
        else:
            if not rr.bl_picture(r):raise ValueError("unsupported/non-picture BL flags or length; will not interpret a dormant resource field")
            read=write=rr.binding(r,15,devs,True);ref_at = 63;action = "指示灯";writable = False
        # Established native TS picture field: the referenced GL/BE group,
        # not HANDLE text resource and not a global PNG signature match.
        resource = rr.number(r,ref_at)
        if resource >= len(groups):raise ValueError("actual picture resource index outside GL table")
        states = groups[resource];actual = [s["sha256"] for s in states]
        semantic = dict(device=write["device"],area=write["area"],address=write["address"],station=write["station"],action=action)
        matches = actual == target["state_sha256"] and all(target[k] == semantic[k] for k in semantic if k in target)
        results.append(dict(window=target["window"],rect=target["rect"],recordOffset=c["recordOffset"],
            recordTag=r[:2].decode(),writable=writable,pictureReferenceOffset=c["recordOffset"]+ref_at,resourceIndex=resource,states=states,
            expectedStateSha256=target["state_sha256"],orderedStateHashesMatched=actual == target["state_sha256"],
            **semantic,readBinding=read,writeBinding=write if writable else None,matched=matches))
    return dict(schema="weintek-native-art-runtime/1",**receipt,allMatched=all(r["matched"] for r in results),
                controls=results,evidence="window-child TS/BL actual resource index -> GL/BE ordered image bytes",
                embeddedOnly=False,officialCompileReceiptVerified=False,screenVerified=False,fieldPlcVerified=False)
