# Source: pcyamzguy12138/weintek-hmi-mcp
"""Qualified clean-factory window underlay and startup-trigger records.

Only Bottom (header +8, U16) and manual/startup-only (slot flag 18/19) are
written. No class introduction, object relocation or copied vendor macro body.
"""
import re
import struct
from pathlib import Path

if __package__:
    from . import native, source_view, macro_native
    from .alarm_native import _string
else:
    import native, source_view, macro_native
    from alarm_native import _string


FACTORY_SHA="4a6f1a02562144916216e4f88c594eff9619bce0f8b6ab021b096a86741896d7"
SAMPLE_SHA="13f7d81a2cd7f3777699c2ff4916f3a6eeed80b53868bb5655f4422668937085"
HEAD_SHA="c23f375f7c9576f3c107839ae5ca93f6f313408109015251248588a900f6cc4b"
CONTEXT_SHA="4f30323b47a30fc077a89cf973b3957856df6d5a4555df7f079358916c4ee2df"
SLOT_SUFFIX=macro_native.SLOT_RECORD[1:]
TRIGGERS={0x18:"manual",0x19:"startup_once"}
WINDOW_DOC="https://dl.weintek.com/public/EBPro/UserManual/eng/UserManual_separate_chapter/Chapter-06-Window-Operations-UserManual-eng.pdf"
MACRO_DOC="https://dl.weintek.com/public/EBPro/UserManual/eng/UserManual_separate_chapter/Chapter-18-Macro-Reference-UserManual-eng.pdf"


def read(path):
    p=Path(path).resolve(strict=True)
    if not p.is_file() or not 0<p.stat().st_size<=64*1024**2:raise ValueError("expected a bounded local CMTP")
    return p.read_bytes()


def unique(data,marker):
    if data.count(marker)!=1:raise ValueError("native marker absent or ambiguous")
    return data.index(marker)


def head(data,name,canvas):
    marker=native.string(name)+native.P(*canvas);at=unique(data,marker)+len(native.string(name))
    h=data[at:at+49]
    if len(h)!=49:raise ValueError("truncated native window header")
    return at,h


def mask(h):
    b=bytearray(h);b[:10]=bytes(10);b[24:40]=bytes(16)
    return bytes(b)


def qualify(factory_path,sample_path):
    factory,sample=read(factory_path),read(sample_path)
    if native.digest(factory)!=FACTORY_SHA or native.digest(sample)!=SAMPLE_SHA:
        raise ValueError("requires the exact official clean-lab factory and official cmt_svr_demo sample")
    _,f=native.decode(factory);_,d=native.decode(sample)
    a,base=head(f,"WINDOW_010",[1920,1080])
    if native.digest(mask(base))!=HEAD_SHA or base[8:10]!=bytes(2):raise ValueError("factory window header differs")
    witnesses=[]
    for name,value in (("Common Window",0),("Concept BG",60),("Project BG",0)):
        at,h=head(d,name,[1024,748])
        if struct.unpack_from("<H",h,8)[0]!=value or mask(h)!=mask(base):
            raise ValueError("official background exemplars do not share the qualified 49-byte header")
        witnesses.append(dict(window=name,headerOffset=at,bottom=value,normalizedHeaderSha256=native.digest(mask(h))))
    start=macro_native.SLOT_OFFSET
    if (f[start:start+513*13]!=macro_native.SLOT_RECORD*513
            or native.digest(f[start-64:start])!=CONTEXT_SHA):raise ValueError("factory trigger table differs")
    # Actual ID 6 in the pinned official demo, not a copied customer trigger.
    demo_start=11571886;slot=d[demo_start+6*13:demo_start+7*13]
    if slot!=b"\x19"+struct.pack("<IH",100,0)+native.string("0"):
        raise ValueError("official startup-only macro exemplar differs")
    p=unique(d,macro_native.MACRO_TAG);count=struct.unpack_from("<H",d,p-2)[0];p+=len(macro_native.MACRO_TAG);macros=[]
    for i in range(count):
        if i:p+=2
        zero,ident,version=struct.unpack_from("<IHI",d,p);p+=10
        if (zero,version)!=(0,1):raise ValueError("unrecognized official macro record")
        name,p=_string(d,p);body,p=_string(d,p)
        macros.append(dict(id=ident,name=name,bodySha256=native.digest(body.encode())))
    witness=[m for m in macros if m["id"]==6]
    if len(witness)!=1 or witness[0]["name"]!="Show Project Version & Get MAC2":raise ValueError("startup slot does not identify the expected official macro")
    return dict(factorySha256=FACTORY_SHA,sampleSha256=SAMPLE_SHA,windowWitnesses=witnesses,
        supportedWindowField="Bottom underlay U16 at 49-byte header +8 only",headerSha256=HEAD_SHA,
        startupWitness=dict(**witness[0],slotOffset=demo_start+6*13,slotHex=slot.hex()),
        supportedTrigger="manual 0x18 / startup-only 0x19; other trigger flags rejected",
        documents=[WINDOW_DOC,MACRO_DOC],qualification="exact official binaries + matching structures; official compile/runtime acceptance remains separate")


def inspect(project,index=None):
    view,spans,raw,idx=source_view.records(project,index)
    if view["template"]!="clean-lab":raise ValueError("native shared writer is qualified only for clean-lab")
    header,body=native.decode(raw);windows=[]
    for page in view["pages"]:
        at,h=head(body,page["title"],view["canvas"])
        if native.digest(mask(h))!=HEAD_SHA:raise ValueError("window header differs outside qualified Bottom/canvas/GUID fields")
        windows.append(dict(id=page["id"],name=page["title"],headerOffset=at,bottom=struct.unpack_from("<H",h,8)[0],headerSha256=native.digest(h)))
    pattern=b"(?:[\x18\x19]"+re.escape(SLOT_SUFFIX)+b"){513}"
    candidates=[m.start() for m in re.finditer(pattern,body) if native.digest(body[max(0,m.start()-64):m.start()])==CONTEXT_SHA]
    if len(candidates)!=1:raise ValueError("complete qualified 513-slot macro table absent or ambiguous; periodic/conditional/unknown layouts are unsupported")
    slots=candidates[0]
    if body[slots+512*13]!=0x18:raise ValueError("reserved extra trigger slot must remain manual")
    macros=[]
    for m in view["macros"]:
        ident=m["id"]
        if not 0<=ident<512:raise ValueError("macro ID outside supported slots")
        at=slots+13*ident
        macros.append(dict(id=ident,name=m["name"],bodySha256=native.digest(m["body"].encode()),
                           trigger=TRIGGERS[body[at]],slotOffset=at,slotHex=body[at:at+13].hex()))
    return dict(view=view,spans=spans,raw=raw,index=idx,header=header,body=body,windows=windows,macros=macros,slotTableOffset=slots)


def graph(windows):
    edges={w["id"]:w["bottom"] for w in windows}
    for start in edges:
        seen=set();node=start
        while node:
            if node not in edges:raise ValueError("Bottom references an unmanaged window; closed public graph required")
            if node in seen:raise ValueError("underlay cycle/self-reference is not allowed")
            seen.add(node);node=edges[node]
    if any(target and edges[target] for target in edges.values()):raise ValueError("nested underlay inheritance is not qualified; use one common Bottom source")


def changes(data,underlays,startup):
    if not isinstance(underlays,list) or not isinstance(startup,list) or not underlays and not startup:
        raise ValueError("nonempty underlays and/or startup changes required")
    windows=[dict(w) for w in data["windows"]];by_name={w["name"]:w for w in windows};macros={m["name"]:m for m in data["macros"]}
    edits=[];seen=set();events=[]
    for item in underlays:
        if not isinstance(item,dict) or set(item)!={"window","before","after"}:raise ValueError("underlay requires window, before ID, after window name or null")
        name=item["window"]
        if name not in by_name or ("window",name) in seen:raise ValueError("unknown or duplicate target window")
        seen.add(("window",name));w=by_name[name]
        if type(item["before"]) is not int or w["bottom"]!=item["before"]:raise ValueError("Bottom before guard mismatch")
        if item["after"] is not None and item["after"] not in by_name:raise ValueError("underlay must select a managed window name or null")
        after=0 if item["after"] is None else by_name[item["after"]]["id"]
        if after==w["bottom"]:raise ValueError("Bottom change is a no-op")
        at=w["headerOffset"]+8;edits.append((at,at+2,struct.pack("<H",after)));w["bottom"]=after
        events.append(dict(kind="bottom-underlay",window=name,before=item["before"],after=after,offset=at))
    graph(windows)
    for item in startup:
        if not isinstance(item,dict) or set(item)!={"macro","body_sha256","before","after"}:
            raise ValueError("startup requires macro, body_sha256, before, after")
        name=item["macro"]
        if name not in macros or ("macro",name) in seen:raise ValueError("unknown or duplicate target macro")
        seen.add(("macro",name));m=macros[name]
        if item["body_sha256"]!=m["bodySha256"] or item["before"]!=m["trigger"]:raise ValueError("macro body/trigger before guard mismatch")
        if item["after"] not in TRIGGERS.values() or item["after"]==m["trigger"]:raise ValueError("after must change manual/startup_once")
        flag=next(k for k,v in TRIGGERS.items() if v==item["after"]);at=m["slotOffset"]
        edits.append((at,at+1,bytes([flag])))
        events.append(dict(kind="macro-trigger",macro=name,id=m["id"],before=m["trigger"],after=item["after"],offset=at))
    result=native.splice(data["body"],edits)
    allowed={i for a,z,_ in edits for i in range(a,z)}
    if len(result)!=len(data["body"]) or any(a!=b and i not in allowed for i,(a,b) in enumerate(zip(data["body"],result))):
        raise ValueError("native change escaped the requested fixed-width fields")
    return result,events
