# Source: pcyamzguy12138/weintek-hmi-mcp
"""Verify a standalone demo file, or compare a compiled demo against a local unmarked baseline."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import time
from portable_weintek import engine,native,provenance,runtime_records,interaction,interaction_io,vendor

DEMOS={"six-zone":(11,"温区操作"),"heating-console":(13,"I/O 监视")}

def read_single(file,demo):
    wid,name=DEMOS[demo];label=provenance.window_name(name)
    if file.suffix.lower()==".cmtp":
        _,blob=native.decode(file.read_bytes());sig=native.string(label)+native.P(1920,1080)
    elif file.suffix.lower()==".cxob":
        blob,_=runtime_records.archive(file);sig=struct.pack("<H",wid)+label.encode().ljust(60,b"\0")
    else:raise ValueError("Expected a CMTP or CXOB")
    if blob.count(sig)!=1:raise ValueError(f"Expected one marked native window: {label}")
    return label

def navigation(rt,folder,first,target):
    from PIL import Image,ImageChops
    folder.mkdir(exist_ok=False)
    pin=vendor.sha256(rt);ws={w["id"]:w for w in interaction.decoded(rt,pin)[0]}
    with interaction.Session(rt,pin,folder,foreground=False) as sim:
        paths=[sim.snap("01-home")["path"]]
        for a,b in [(first,target),(target,first)]:
            hits=[o for o in ws[a]["controls"] if o.get("kind")=="换页" and o.get("target")==b]
            if len(hits)!=1:raise ValueError("Ambiguous navigation button")
            l,t,r,z=hits[0]["rect"];interaction_io.posted_tap(sim.owned,sim.main,((l+r)//2,(t+z)//2));time.sleep(1)
            paths.append(sim.snap(f"to-{b}")["path"])
    def crop(p):
        with Image.open(p) as im:
            if im.size!=(1920,1080):raise ValueError("Unexpected viewer dimensions")
            return im.convert("RGB").crop((0,994,1920,1080))
    a,b,c=map(crop,paths)
    if not ImageChops.difference(a,b).getbbox() or ImageChops.difference(a,c).getbbox():
        raise ValueError("Active navigation tab did not change and return")
    return [first,target,first]

def check(demo,delivery,baseline,folder):
    src=delivery/"工程/Demo.cmtp";rt=delivery/"Demo.cxob";wid,name=DEMOS[demo]
    rec=engine.load(delivery/"官方编译/compile.json");result=engine.load(delivery/"交付结果.json")
    if not result["ok"] or not rec["ok"] or rec["sourceSha256"]!=vendor.sha256(src) or rec["runtimeSha256"]!=vendor.sha256(rt):raise ValueError("Compile receipt mismatch")
    label=read_single(src,demo)
    if read_single(rt,demo)!=label:raise ValueError("Runtime origin mismatch")
    old=native.decode(baseline.read_bytes())[1];new=native.decode(src.read_bytes())[1]
    sig=native.string(name)+native.P(1920,1080)
    if old.count(sig)!=1 or old.replace(sig,native.string(label)+native.P(1920,1080),1)!=new:
        raise ValueError("Native records changed beyond the selected internal window name")
    def controls(file):
        body,_=runtime_records.archive(file);wins=interaction.decoded(file,vendor.sha256(file))[0]
        return {w["id"]:[hashlib.sha256(body[o["recordOffset"]:o["recordOffset"]+o["recordBytes"]]).digest() for o in w["controls"]] for w in wins}
    current=controls(rt)
    if current!=controls(baseline.with_suffix(".cxob")):raise ValueError("Compiled control records changed")
    if demo=="heating-console":
        from check_heating_offline import run
        run(delivery,folder);behavior="navigation, independent command/feedback, read-only tap and OFF restoration"
    else:
        navigation(rt,folder,10,wid);behavior="offline navigation 10 -> 11 -> 10 and active tab restoration"
    receipt=provenance.marked(dict(sourceSha256=vendor.sha256(src),runtimeSha256=vendor.sha256(rt),window=wid,
        nativeWindow=label,errors=rec["errors"],warnings=rec["warnings"],warningMessages=rec.get("warningMessages") or [],
        unchangedCompiledControls=sum(map(len,current.values())),sourceOnlyWindowNameChanged=True,offline=behavior,deviceActions=False))
    (folder/"origin-check.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),"utf8")
    print(demo,receipt["errors"],receipt["warnings"],receipt["unchangedCompiledControls"],behavior,flush=True)

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__);sub=cli.add_subparsers(dest="action",required=True)
    single=sub.add_parser("read");single.add_argument("demo",choices=DEMOS);single.add_argument("file",type=Path)
    test=sub.add_parser("compare");test.add_argument("demo",choices=DEMOS)
    for arg in ("delivery","baseline","folder"):test.add_argument(arg,type=Path)
    a=cli.parse_args()
    if a.action=="read":print(read_single(a.file,a.demo))
    else:check(a.demo,a.delivery.resolve(),a.baseline.resolve(),a.folder.resolve())
