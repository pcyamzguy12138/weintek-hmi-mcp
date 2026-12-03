# Source: pcyamzguy12138/weintek-hmi-mcp
"""Offline-only acceptance for the public four-screen example; never connects to a PLC."""
import json
from pathlib import Path
import sys
import time
from PIL import Image,ImageChops
from portable_weintek import interaction,interaction_io,vendor,engine

def save(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),"utf8")

def run(root,folder):
    root=root.resolve();folder.mkdir(exist_ok=False)
    src=root/"工程/Demo.cmtp";runtime=root/"Demo.cxob"
    rec=engine.load(root/"官方编译/compile.json");pin=vendor.sha256(runtime)
    assert rec["ok"] and rec["sourceSha256"]==vendor.sha256(src) and rec["runtimeSha256"]==pin
    report=engine.load(root/"竣工/as-built.json")
    assert report["layoutAudit"]["ok"] and report["source"]["sourceSha256"]==rec["sourceSha256"]
    rows=[o for o in report["source"]["pages"][-1]["objects"] if o["key"].startswith("IO.") and "address" in o]
    assert len(rows)==18 and len({(o["area"],o["address"]) for o in rows})==18
    ws={w["id"]:w for w in interaction.decoded(runtime,pin)[0]}
    def one(window,**attrs):
        hits=[o for o in ws[window]["controls"] if all(o.get(k)==v for k,v in attrs.items())]
        assert len(hits)==1,(window,attrs,len(hits))
        return hits[0]
    for row in rows:
        obj=one(13,area=row["area"],address=row["address"])
        assert obj["decoded"] and not obj["writable"] and obj["kind"]==row["kind"] and obj["rect"]==row["rect"]
    assert not any(o.get("writable") for o in ws[13]["controls"])
    for i in range(1,9):
        entry=one(11,area="LW",address=300+i)
        assert entry["writable"] and not one(11,area="LW",address=400+i)["writable"]
    for w in range(10,14):
        assert {o["target"] for o in ws[w]["controls"] if o.get("kind")=="换页"}==set(range(10,14))-{w}
    frames={}
    cmd=one(13,area="LB",address=101);fb=one(13,area="LB",address=111)
    with interaction.Session(runtime,pin,folder,foreground=False) as sim:
        def tap(o):
            l,t,r,b=o["rect"];interaction_io.posted_tap(sim.owned,sim.main,((l+r)//2,(t+b)//2));time.sleep(.8)
        def go(w,t):tap(one(w,kind="换页",target=t))
        def snap(k):frames[k]=Path(sim.snap(k)["path"])
        snap("01-工艺总览")
        go(10,13);snap("02-IO初始")
        go(13,12);tap(one(12,area="LB",address=101));snap("03-传动巡检")
        go(12,13);snap("04-IO命令开启")
        tap(cmd);snap("05-点击只读命令")
        go(13,11);snap("06-温度参数")
        go(11,12);tap(one(12,area="LB",address=101))
        go(12,13);snap("07-命令复归")
    def changed(a,b,rect):
        with Image.open(frames[a]) as x,Image.open(frames[b]) as y:
            assert x.size==y.size==(1920,1080)
            return ImageChops.difference(x.convert("RGB").crop(rect),y.convert("RGB").crop(rect)).getbbox() is not None
    off,on="02-IO初始","04-IO命令开启"
    assert changed(off,on,cmd["rect"]) and not changed(off,on,fb["rect"])
    body=(0,74,1920,994)
    assert not changed(on,"05-点击只读命令",body) and not changed(off,"07-命令复归",body)
    assert all(changed(a,b,body) for a,b in [("01-工艺总览",off),(on,"03-传动巡检"),(on,"06-温度参数")])
    save(folder/"accepted.json",dict(runtimeSha256=pin,sourceSha256=vendor.sha256(src),checkedPairs=9,readonlySignals=18,
         errors=rec["errors"],warnings=rec["warnings"],oneViewer=True,frameSize=[1920,1080],
         commandOnObserved=True,feedbackUnchanged=True,clickOnMonitorDidNotWrite=True,offRestored=True,deviceActions=False,
         frames=[p.name for p in frames.values()]))
    print("4 windows, 12 directed navigation bindings, 18 read-only I/O signals, OFF/ON/OFF and read-only tap passed",flush=True)

if __name__=="__main__":run(Path(sys.argv[1]),Path(sys.argv[2]).resolve())
