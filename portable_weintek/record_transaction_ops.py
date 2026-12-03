# Source: pcyamzguy12138/weintek-hmi-mcp
"""Plan original-coordinate edits and independently read their joint result."""
import copy
from pathlib import Path
import re

if __package__:
    from . import engine,native,record_profile,typed_controls as typed
    from . import record_transaction_model as models
else:
    import engine,native,record_profile,typed_controls as typed
    import record_transaction_model as models


def select(row,selector):
    return all(row.get(k)==v for k,v in selector.items())


def value_text(value,role):
    if not isinstance(value,str) or len(value.encode("utf-16le"))//2>65535 or any(not (c.isprintable() or c in "\r\n\t") for c in value):
        raise ValueError("String must be printable UTF-16, at most 65535 code units")
    if role=="font" and not value.strip():raise ValueError("Font family cannot be empty")
    return value


def plan(model,operations,temp):
    if not isinstance(operations,list) or not 1<=len(operations)<=128:raise ValueError("Need 1..128 atomic operations")
    patches=[];checks=[];managed=[]
    for number,op in enumerate(operations):
        if not isinstance(op,dict):raise ValueError("Each operation must be an object")
        kind=op.get("op")
        if kind in ("control","texts","macro"):
            managed.append(op);continue
        before_count=len(patches)
        if kind=="address":
            engine.keys(op,("op","before","after","expected_count"),("selector","record_guards"))
            old,new=op["before"],op["after"]
            engine.keys(old,("device","area","address","dataType"));engine.keys(new,("address",))
            selector=op.get("selector",{});engine.keys(selector,(),("window","control"))
            if type(old["address"]) is not int or type(new["address"]) is not int or old==dict(old,address=new["address"]):
                raise ValueError("Address requires an exact integer old value and a different new value")
            hits=[r for r in model["records"] if "binding" in r and select(r,selector) and select(r["binding"],old)]
            count=op["expected_count"]
            if type(count) is not int or count<1 or len(hits)!=count:raise ValueError("Qualified address object count differs")
            if "record_guards" in op and op["record_guards"]!=[dict(window=r["window"],control=r["control"],recordSha256=r["recordSha256"]) for r in hits]:
                raise ValueError("Address object fingerprints differ")
            for row in hits:
                binding=row["binding"];address=new["address"];span=binding["span"]
                low=0 if binding["device"]=="Local HMI" else 1
                if not low<=address<=65536-span:raise ValueError("New address exceeds its actual binding span/area")
                fields=native.fields(row["raw"])
                for field in row["addressFields"]:
                    a,z,text=fields[field]
                    if text!=str(old["address"]):raise ValueError("Actual native address CString differs from old binding")
                    patches.append((row["offset"]+a,row["offset"]+z,native.string(str(address))))
                checks.append(dict(op="address",key=(row["window"],row["control"]),before=binding,after=dict(binding,address=address)))
        elif kind=="string":
            engine.keys(op,("op","before","after","expected_count"),("selector",))
            selector=op.get("selector",{});engine.keys(selector,(),("window","control","field","role"))
            if not isinstance(op["before"],str) or op["before"]==op["after"]:raise ValueError("String old/new values must differ")
            hits=[]
            for row in model["records"]:
                for field in row["strings"]:
                    item=dict(window=row["window"],control=row["control"],**field)
                    if field["text"]==op["before"] and select(item,selector):hits.append(item)
            if type(op["expected_count"]) is not int or op["expected_count"]<1 or len(hits)!=op["expected_count"]:
                raise ValueError("Qualified length-prefixed string count differs")
            for hit in hits:
                value_text(op["after"],hit["role"])
                patches.append((hit["offset"],hit["end"],native.string(op["after"])))
                checks.append(dict(op="string",key=(hit["window"],hit["control"]),field=hit["field"],before=op["before"],after=op["after"]))
        elif kind=="profile":
            engine.keys(op,("op","kind","guard","value"),("term",))
            if op["kind"] not in ("text","palette","navigation"):raise ValueError("Unsupported record profile")
            guard=op["guard"];engine.keys(guard,("count","index","recordSha256"))
            if (type(guard["count"]) is not int or guard["count"]<1 or type(guard["index"]) is not int or guard["index"]<0
                    or not isinstance(guard["recordSha256"],str) or not re.fullmatch(r"[a-f0-9]{64}",guard["recordSha256"])):
                raise ValueError("Profile guard requires exact integer count/index and record SHA256")
            arguments=dict(mode="patch",project=str(model["path"]),expected_sha256=model["pin"],kind=op["kind"],
                           guard=op["guard"],value=op["value"],dest=str(Path(temp)/f"profile-{number}"))
            if "term" in op:arguments["term"]=op["term"]
            if model["manifest"] is not None:arguments["index"]=str(model["index"])
            outcome=record_profile.run(arguments)
            _,changed=native.decode(Path(outcome["project"]).read_bytes())
            if len(changed)!=len(model["body"]):raise ValueError("Profile adapter unexpectedly changed record length")
            start=None
            for offset,(a,b) in enumerate(zip(model["body"],changed)):
                if a!=b and start is None:start=offset
                if a==b and start is not None:patches.append((start,offset,changed[start:offset]));start=None
            if start is not None:patches.append((start,len(changed),changed[start:]))
            checks.append(dict(op="profile",kind=op["kind"],term=op.get("term"),before=outcome["before"],after=outcome["after"]))
        else:raise ValueError("Unsupported atomic operation; arbitrary offsets/bytes are not accepted")
        if len(patches)==before_count:raise ValueError("Operation produced no actual change")
    patches.sort(key=lambda r:(r[0],r[1]))
    native.splice(model["body"],patches)
    return patches,checks,managed


def relocated(offset,patches):
    delta=0
    for a,z,blob in patches:
        if offset==a:return a+delta
        if a<offset<z:raise ValueError("Readback anchor is inside another replaced field")
        if z<=offset:delta+=len(blob)-(z-a)
    return offset+delta


def update_index(model,patches,result):
    manifest=copy.deepcopy(model["manifest"])
    if manifest is None:return None
    for row in model["records"]:
        a=row["offset"];z=a+row["length"]
        edits=[]
        for left,right,blob in patches:
            if left<z and right>a:
                if not a<=left<right<=z:raise ValueError("Edit crosses an indexed native object boundary")
                edits.append((left-a,right-a,blob))
        if not edits:continue
        rec=native.splice(row["raw"],edits)
        entry=manifest["pages"][row["window"]][row["control"]]
        if __package__:from . import source_view
        else:import source_view
        rect=source_view.control(rec)["rect"];marker=native.P(*rect)
        entry.update(length=len(rec),sha=native.digest(rec),start=rec[:8].hex(),rect=rect,
                     rectOffset=rec.find(marker) if rec.count(marker)==1 else -1)
    manifest["sourceSha256"]=native.digest(result)
    return manifest


def verify(original,final,patches,checks):
    bykey={(r["window"],r["control"]):r for r in final["records"]}
    results=[]
    for check in checks:
        if check["op"] in ("address","string"):
            row=bykey.get(check["key"])
            if row is None:raise ValueError("Changed native record disappeared in joint readback")
            if check["op"]=="address":
                if row.get("binding")!=check["after"]:raise ValueError("Joint typed address readback differs")
            elif native.fields(row["raw"])[check["field"]][2]!=check["after"]:
                raise ValueError("Joint length-prefixed string readback differs")
            results.append(dict(operation=check["op"],window=check["key"][0],control=check["key"][1],verified=True))
        else:
            kind=check["kind"];old=check["before"];term=check["term"]
            anchor={"text":"record_offset","palette":"object_record_offset","navigation":"record_offset"}[kind]
            at=relocated(old[anchor],patches)
            if kind=="text":
                for a,z,blob in patches:
                    if a==old["record_offset"]:
                        term=native.fields(blob)[0][2];break
            hits=record_profile.locate(final["body"],kind,term)
            hits=[h for h in hits if h[anchor]==at]
            if len(hits)!=1 or not hits[0]["recognized"]:raise ValueError("Joint profile record is absent or unsupported")
            keys={"palette":("palette_index",),"navigation":("target_window_id",),
                  "text":("left","top","right","bottom","font_size","alignment")}[kind]
            if any(hits[0][k]!=check["after"][k] for k in keys):raise ValueError("Joint profile value differs")
            results.append(dict(operation="profile",kind=kind,verified=True))
    return results
