# Source: pcyamzguy12138/weintek-hmi-mcp
"""Official private -fs interaction. See SCHEMA and EXAMPLES; no existing UI attach.

Run modes: switch, navigate, numeric, sampling. Pin the exact CXOB hash.
All clicked controls must decode from that runtime and belong to Local HMI
(navigation is separately verified). No online/device mode is accepted.
The switch primitive proves actual off/on/off and neighbour stability. It
does NOT claim specified original PNG acceptance until originals is supplied.
"""
import json
from pathlib import Path
import shutil
import tempfile
import time
import struct
import re

if __package__:
    from . import vendor, vendor_win, vendor_offline, offline_workspace, runtime_records as rr
    from . import interaction_io as io, interaction_evidence as evidence
else:
    import vendor, vendor_win, vendor_offline, offline_workspace, runtime_records as rr
    import interaction_io as io, interaction_evidence as evidence


SCHEMA = dict(type="object", required=["mode", "runtime", "expected_runtime_sha256", "dest"],
              properties=dict(mode=dict(enum=["switch", "navigate", "numeric", "sampling"]),
                              runtime=dict(type="string"), expected_runtime_sha256=dict(type="string"),
                              dest=dict(type="string"), target=dict(type="object"), route=dict(type="array"),
                              originals=dict(type="object"), cases=dict(type="array"),
                              sampling=dict(type="object"), executable_path=dict(type="string")))
SCHEMA["properties"].update(linked_rects=dict(type="array"),settle_seconds=dict(type="number",minimum=.2,maximum=5),
                             expected_texts=dict(type="array",minItems=1,items=dict(type="string",minLength=1)),readback_rects=dict(type="array"))
SCHEMA["properties"]["expected_runtime_sha256"]["pattern"]=r"^[0-9a-fA-F]{64}$"
SCHEMA["additionalProperties"]=False
SCHEMA["allOf"]=[
    {"if":{"properties":{"mode":{"enum":["switch","numeric"]}}},"then":{"required":["target","expected_texts"]}}]
EXAMPLES = {
    "switch": dict(mode="switch", runtime="clean.cxob", expected_runtime_sha256="<sha256>", dest="new-run",
                   target=dict(window=10, rect=[1170,171,1560,229]), linked_rects=[[1170,265,1560,323]],expected_texts=["Offline Interaction"]),
    "numeric": dict(mode="numeric", runtime="clean.cxob", expected_runtime_sha256="<sha256>", dest="new-run",
                    target=dict(window=11, rect=[1170,171,1560,229]),expected_texts=["Numeric Settings"],
                    cases=[dict(value="37", commit=True, expected="37"),dict(value="88",commit=False,expected="37")]),
}


def decoded(path, digest):
    data, metadata = rr.archive(path)
    if metadata["runtimeSha256"].lower() != digest.lower():
        raise ValueError("Actual CXOB hash differs from the pinned runtime")
    try:
        devs, _ = rr.devices(data)
    except ValueError:
        # Recipe-free local-only packages use LF immediately after the device
        # directory, instead of the RE marker required by the general reader.
        marker=struct.pack("<I",1)+b"\0\x09\0Local HMI"
        if (data.count(marker)!=1 or data[32:40]!=b"DT\x01\0DE\xff\0" or
                data[data.index(marker)+len(marker):data.index(marker)+len(marker)+2]!=b"LF"):
            raise
        devs=[dict(slot=0,name="Local HMI",driver=255,station=0)]
    try:
        assets=rr.assets(data)
    except ValueError:
        if b"EVENT_LOG" in data:raise
        begin=rr.unique(data,b"HANDLE");count=rr.number(data,begin+6)
        offsets=[begin+8+m.start() for m in re.finditer(b"HA",data[begin+8:])][:count]
        if not 0<count<=30000 or len(offsets)!=count or data[offsets[-1]:offsets[-1]+3]!=b"HA\x04":raise
        end=rr.final_text_end(data,offsets[-1],len(data))
        assets=[data[a:z] for a,z in zip(offsets,offsets[1:]+[end])]
    windows=rr.windows(data,devs,assets)
    for window in windows:
        for i,obj in enumerate(window["controls"]):
            if obj.get("decoded") or obj.get("recordTag")!="TS" or obj["recordBytes"]!=101:continue
            raw=data[obj["recordOffset"]:obj["recordOffset"]+101]
            if raw[:7] not in (b"TSc\0\0\x02\0",b"TSc\0\x40\x02\0"):continue
            normalized=bytearray(raw);normalized[4]=0;normalized[5]=0
            actual=rr._control(bytes(normalized),obj["recordOffset"],devs,assets)
            actual.update(renderFlags=list(raw[4:7]),visibleTextStates=True,actualHeader=raw[:7].hex())
            if raw[4]==0x40:
                if __package__:from .native_art_runtime import gallery
                else:from native_art_runtime import gallery
                groups=gallery(data);index=rr.number(raw,91)
                if index>=len(groups):raise ValueError("Actual TS picture index is outside GL groups")
                actual.update(pictureResourceIndex=index,pictureReferenceOffset=obj["recordOffset"]+91,
                              pictureStates=groups[index],pictureEvidence="actual TS +91 -> GL/BE ordered bytes")
            window["controls"][i]=actual
        if not window["issues"] and all(o["decoded"] and not o.get("partialFields") for o in window["controls"]):window["status"]="decoded"
    return windows, metadata


def control(windows, target, kinds):
    matches = [o for w in windows if w["id"] == target["window"] for o in w["controls"]
               if o.get("rect") == target["rect"] and o.get("decoded") and o.get("kind") in kinds]
    if len(matches) != 1:
        raise ValueError("Actual CXOB does not identify one supported target control")
    return matches[0]


class Session:
    def __init__(self, runtime, digest, folder, executable=None, *, foreground=True):
        self.runtime=Path(runtime).resolve(strict=True);self.digest=digest;self.folder=Path(folder)
        self.executable=vendor.discover("cMTViewer.exe",executable);self.private=None;self.owned=None;self.main=None
        self.foreground=foreground
        self.report=dict(mode="offline",flag="-fs",coldMemory=True,runtime=str(self.runtime),runtimeSha256=digest)
    def __enter__(self):
        try:
            io.configure_dpi()
            if vendor.sha256(self.runtime).lower()!=self.digest.lower():raise ValueError("Runtime pin changed")
            self.private=offline_workspace.Workspace();self.root=Path(self.private.name)
            pkg=self.root/"input.cxob";shutil.copy2(self.runtime,pkg)
            project,drivers=vendor_offline.unpack(pkg,self.root/"unpacked")
            vendor_offline.private_bundle(self.executable.parent,self.root,drivers)
            self.owned=vendor_win.OwnedProcess(self.root/"cMTViewer.exe",["-fs",project,"-allinone"])
            self.report.update(command=[str(self.root/"cMTViewer.exe"),"-fs",str(project),"-allinone"],
                               pid=self.owned.pid,started=self.owned.started)
            until=time.monotonic()+90
            while time.monotonic()<until:
                self.owned.check()
                candidates=[w for w in vendor_win.windows(self.owned.pid) if w["visible"] and
                            ("cMT Viewer" in w["title"] or "Simulation" in w["title"])]
                if len(candidates)==1:self.main=candidates[0]["handle"];break
                if len(candidates)>1:raise ValueError("Ambiguous private viewer frames")
                time.sleep(.25)
            else:raise TimeoutError("Private -fs frame did not open")
            import win32gui
            self.owned.check(self.main)
            if self.foreground:io.foreground(self.owned,self.main)
            time.sleep(3)
            return self
        except Exception:
            self.__exit__(*__import__('sys').exc_info());raise
    def snap(self,name):
        path=self.folder/(name+".png")
        dimensions=self.owned.helper("capture",self.main,path,"client")
        return dict(path=str(path),sha256=vendor.sha256(path),capturedAt=time.time(),**dimensions)
    def tap(self,rect):
        import win32gui
        _,_,width,height=win32gui.GetClientRect(self.main)
        left,top,right,bottom=evidence.box(rect,(width,height))
        return io.pointer(self.owned,self.main,((left+right)//2,(top+bottom)//2))
    def __exit__(self,*error):
        if self.owned is not None:self.report["forcedCleanup"]=self.owned.close(self.main)
        if self.private is not None:
            root=Path(self.private.name).resolve()
            self.private.check()
            if self.owned is not None:
                import psutil
                children=[]
                for process in psutil.process_iter(["pid","exe","create_time"]):
                    try:
                        if (process.info["exe"] and Path(process.info["exe"]).resolve().is_relative_to(root)
                                and process.info["create_time"]>=self.owned.started):
                            children.append(dict(pid=process.pid,started=process.create_time(),executable=process.info["exe"]))
                            process.terminate()
                            try:process.wait(timeout=3)
                            except psutil.TimeoutExpired:process.kill();process.wait(timeout=3)
                    except psutil.NoSuchProcess:pass
                self.report["privateChildCleanup"]=children
            # Qt image plugins can remain briefly mapped after process exit.
            for attempt in range(12):
                try:
                    self.private.cleanup();break
                except PermissionError:
                    if attempt==11:raise
                    time.sleep(.25)
            self.report["privateCopyRemoved"]=True
        self.report["runtimeUnchanged"]=vendor.sha256(self.runtime).lower()==self.digest.lower()


def navigate(session, windows, route):
    events=[]
    for i,step in enumerate(route):
        if set(step)!={"window","rect","target_window","expected_texts"} or not step["expected_texts"]:
            raise ValueError("Navigation requires window, actual rect, destination and expected screen text")
        obj=control(windows,step,{"换页"})
        if obj["target"]!=step["target_window"]:raise ValueError("Runtime navigation destination differs")
        before=session.snap(f"route-{i}-before")
        click=session.tap(step["rect"]);time.sleep(1)
        after=session.snap(f"route-{i}-after")
        observed=io.expect_text(after["path"],step["expected_texts"])
        if before["sha256"]==after["sha256"]:raise ValueError("Navigation did not change the actual image")
        events.append(dict(actual=obj,click=click,before=before,after=after,ocr=observed))
    return events


def run(args):
    common={"mode","runtime","expected_runtime_sha256","dest","executable_path","route","expected_texts"}
    mode=args.get("mode") if isinstance(args,dict) else None
    optional={"switch":{"target","linked_rects","originals","settle_seconds"},
              "navigate":set(),"numeric":{"target","cases","readback_rects"},"sampling":{"sampling"}}
    if mode not in optional or not {"mode","runtime","expected_runtime_sha256","dest"}<=set(args) or set(args)-common-optional[mode]:
        raise ValueError("Unsupported interaction arguments")
    if mode=="sampling":
        if __package__:from . import interaction_sampling
        else:import interaction_sampling
        return interaction_sampling.run(args)
    if mode=="navigate" and (not isinstance(args.get("route"),list) or not args["route"]):
        raise ValueError("Navigation acceptance requires at least one real transition")
    path=Path(args["runtime"]).resolve(strict=True)
    windows,metadata=decoded(path,args["expected_runtime_sha256"])
    executable=vendor.discover("cMTViewer.exe",args.get("executable_path"))
    target=None
    if mode in ("switch","numeric"):
        if (not isinstance(args.get("expected_texts"),list) or not args["expected_texts"] or
                any(not isinstance(v,str) or not v for v in args["expected_texts"])):
            raise ValueError("Target interactions require expected_texts from the actual current screen")
        target=control(windows,args["target"],{"切换"} if mode=="switch" else {"数值输入"})
        if target.get("device")!="Local HMI" or target.get("area")!=("LB" if mode=="switch" else "LW"):
            raise ValueError("Public interaction tests require an actual Local HMI target binding")
        if mode=="switch" and target.get("readBinding")!=target.get("writeBinding"):
            raise ValueError("Switch state acceptance requires the same actual read/write binding")
        related=[]
        for rect in args.get("linked_rects" if mode=="switch" else "readback_rects",[]):
            other=control(windows,dict(window=args["target"]["window"],rect=rect),
                          {"指示灯"} if mode=="switch" else {"数显"})
            if any(other.get(k)!=target.get(k) for k in ("deviceSlot","station","area","address","dataType")):
                raise ValueError("Related evidence rectangle is not the same actual runtime point")
            related.append(other)
    folder=vendor.new_destination(args["dest"],path,executable)
    result=dict(ok=False,operation=mode,**metadata,fieldVerified=False,deviceActions=False)
    if target is not None:result.update(target=target,relatedControls=related)
    session=Session(path,metadata["runtimeSha256"],folder,executable)
    try:
        with session:
            result["route"]=navigate(session,windows,args.get("route",[]))
            if mode in ("switch","numeric"):
                anchor=session.snap("target-screen-anchor")
                result["screenAnchor"]=dict(frame=anchor,ocr=io.expect_text(anchor["path"],args["expected_texts"]))
            if mode=="switch":
                settle=args.get("settle_seconds",.8)
                if type(settle) not in (int,float) or not .2<=settle<=5:raise ValueError("settle_seconds must be .2..5")
                frames=[session.snap("off")];clicks=[]
                for state in ("on","off-again"):
                    clicks.append(session.tap(args["target"]["rect"]));time.sleep(settle);frames.append(session.snap(state))
                observed=evidence.compare_states([f["path"] for f in frames],args["target"]["rect"],
                                                 args.get("linked_rects",[]),folder,args.get("originals"))
                result.update(ok=True,target=target,frames=frames,clicks=clicks,**observed)
            elif mode=="numeric":
                from decimal import Decimal
                from PIL import Image,ImageOps
                cases=args["cases"]
                if not isinstance(cases,list) or not 1<=len(cases)<=16:raise ValueError("Need 1..16 explicit numeric cases")
                result["cases"]=[]
                for i,case in enumerate(cases):
                    if set(case)!={"value","commit","expected"} or type(case["commit"]) is not bool:raise ValueError("Invalid numeric case")
                    before=session.snap(f"number-{i}-before");click=session.tap(args["target"]["rect"]);time.sleep(.4)
                    key=io.numeric_keys(session.owned,session.main,case["value"],case["commit"]);time.sleep(.6)
                    frame=session.snap(f"number-{i}-after")
                    observations=[]
                    for j,rect in enumerate([args["target"]["rect"],*args.get("readback_rects",[])]):
                        with Image.open(frame["path"]) as image:
                            crop=image.crop(evidence.box(rect,image.size));crop=ImageOps.expand(crop,border=12,fill="white")
                            crop.save(folder/f"number-{i}-crop-{j}.png")
                        ocr=io.read_image_text(folder/f"number-{i}-crop-{j}.png",numeric=True)
                        if ocr.get("error"):raise ValueError(ocr["error"])
                        values=[s.replace(" ","") for s in ocr["texts"] if __import__('re').fullmatch(r"-?\d+(?:\.\d+)?",s.replace(" ",""))]
                        if len(values)!=1 or Decimal(values[0])!=Decimal(case["expected"]):raise ValueError("Actual numeric OCR did not match case expectation: "+repr(ocr))
                        observations.append(dict(rect=rect,ocr=ocr))
                    result["cases"].append(dict(**case,before=before,frame=frame,click=click,keys=key,observations=observations))
                result["ok"]=True
            else:result["ok"]=True
    except Exception as exc:result.update(ok=False,error=f"{type(exc).__name__}: {exc}")
    result["session"]=session.report
    if not session.report.get("runtimeUnchanged"):result["ok"]=False
    return vendor.receipt(folder,"interaction",result)
