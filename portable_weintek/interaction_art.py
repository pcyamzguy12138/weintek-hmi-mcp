# Source: pcyamzguy12138/weintek-hmi-mcp
"""Two-route #199 acceptance in ONE owned -fs process, on exact pinned PNGs.

run({handoff, compile_receipt, dest, background:[R,G,B],
     fit:'vendor-inclusive-nearest'|'native'|'stretch', executable_path?}).
Requires public native-art handoff/1; preserves it and every source artifact.
Output: interaction-art.json, runtime TS->GL binding, full frames, glyph crops,
exact off/on/off restoration and unchanged pixels outside EACH target.
"""
import json
from pathlib import Path
import time

if __package__:
    from . import interaction, interaction_io as io, interaction_evidence as evidence
    from . import vendor, runtime_records as rr, native_art_runtime
else:
    import interaction, interaction_io as io, interaction_evidence as evidence
    import vendor, runtime_records as rr, native_art_runtime

SCHEMA=dict(type="object",required=["handoff","compile_receipt","dest","background","fit"],
    properties=dict(handoff=dict(type="string"),compile_receipt=dict(type="string"),dest=dict(type="string"),
        background=dict(oneOf=[dict(const="sample-surround"),dict(type="array",minItems=3,maxItems=3,items=dict(type="integer",minimum=0,maximum=255))]),
        fit=dict(enum=["vendor-inclusive-nearest","vendor-inclusive-premultiplied","native","stretch"]),input_method=dict(enum=["pointer","posted"]),executable_path=dict(type="string")),
    additionalProperties=False)
SCHEMA["properties"].update(saved_observation=dict(type="string"),observation_sha256=dict(type="string",pattern="^[a-f0-9]{64}$"))


def measure(row,sub,background,fit):
    item=row["item"];paths=[f["path"] for f in row["frames"]]
    row["pixels"]=evidence.observe_art(paths,item["rect"],item["states"],background,fit)
    contract=dict(states=[{k:s[k] for k in ("path","sha256")} for s in item["states"]],rect=item["rect"],
                  background=row["pixels"]["background"],fit=fit,max_mean_error=0,min_margin=1)
    linked=[item["feedbackRect"]] if "feedbackRect" in item else []
    if linked:
        from PIL import Image,ImageChops
        lamps=[]
        for path in paths:
            with Image.open(path) as image:lamps.append(image.convert("RGB").crop(linked[0]))
        row["feedback"]=dict(rect=linked[0],changed=ImageChops.difference(*lamps[:2]).getbbox() is not None,
                             restored=ImageChops.difference(lamps[0],lamps[2]).getbbox() is None)
    observed=evidence.compare_states(paths,item["rect"],linked,sub,contract)
    if not observed["targetChanged"]:raise ValueError("Target glyph did not visibly change")
    row.update(ok=True,**observed)


def replay(args,targets,pins,source,runtime):
    path=Path(args["saved_observation"]).resolve(strict=True);digest=args["observation_sha256"]
    if vendor.sha256(path)!=digest:raise ValueError("Saved observation fingerprint mismatch")
    pins[path]=digest
    old=json.loads(path.read_text("utf8"));session=old.get("session",{});pid=session.get("pid")
    if (old.get("operation")!="art-switch-pair" or old.get("sameProcessVerified") is not True or old.get("inputsUnchanged") is not True
        or old.get("sourceSha256")!=source or old.get("runtimeSha256")!=runtime or session.get("runtimeSha256")!=runtime
        or session.get("flag")!="-fs" or session.get("runtimeUnchanged") is not True or type(pid)!=int
        or len(old.get("controls",[]))!=len(targets)):raise ValueError("Saved observations not paired with this offline runtime")
    rows=[]
    for target,past in zip(targets,old["controls"],strict=True):
        item=target["item"];record=past["item"];frames=past["frames"];clicks=past["clicks"]
        if (any(record.get(k)!=item.get(k) for k in ("window","rect","control","device","area","address","feedbackRect"))
            or [v["sha256"] for v in item["states"]]!=[v["sha256"] for v in record["states"]]
            or len(clicks)!=2 or any(c.get("pid")!=pid for c in clicks) or len(frames)!=3
            or not session["started"]<=frames[0]["capturedAt"]<frames[1]["capturedAt"]<frames[2]["capturedAt"]):
            raise ValueError("Saved target, clicks or ordered frame metadata differs")
        for frame in frames:
            file=Path(frame["path"]).resolve(strict=True)
            if vendor.sha256(file)!=frame["sha256"]:raise ValueError("Saved screenshot differs")
            pins[file]=frame["sha256"]
        rows.append(dict(target,frames=frames,clicks=clicks))
    folder=Path(args["dest"]).resolve();folder.mkdir(parents=True,exist_ok=False)
    for i,row in enumerate(rows):
        sub=folder/f"route-{i}";sub.mkdir()
        try:measure(row,sub,args["background"],args["fit"])
        except ValueError as exc:row.update(ok=False,error=str(exc))
    stable=all(vendor.sha256(p)==sha for p,sha in pins.items())
    return vendor.receipt(folder,"art-replay",dict(ok=stable and all(r["ok"] for r in rows),operation="art-frame-replay",
        observationSha256=digest,sourceSha256=source,runtimeSha256=runtime,inputsUnchanged=stable,
        controls=rows,newSimulationExecuted=False,officialCaptureOriginAuthenticated=False,deviceActions=False,fieldVerified=False))


def nav_probe(windows,source_window,nav):
    if not isinstance(nav,dict) or set(nav)!={"rect","target","title_rect","from_title","to_title"}:raise ValueError("Invalid navigation probe")
    if nav["target"]==source_window or nav["from_title"]==nav["to_title"]:raise ValueError("Navigation probe needs distinct pages and titles")
    btn=interaction.control(windows,dict(window=source_window,rect=nav["rect"]),{"换页"})
    if btn["target"]!=nav["target"]:raise ValueError("Navigation probe destination differs from actual CXOB")
    for win,key in ((source_window,"from_title"),(btn["target"],"to_title")):
        l,t,r,b=nav["title_rect"]
        matches=[o for w in windows if w["id"]==win for o in w["controls"] if o.get("decoded") and o.get("kind")=="文本"
                 and o["rect"][:2]==[l,t] and l<r<=o["rect"][2] and t<b<=o["rect"][3]
                 and any(s["text"]==nav[key] and nav[key] for s in o.get("textStates",[]))]
        if len(matches)!=1:raise ValueError("Probe title differs from native text")
    return btn


def probe_navigation(session,tap,nav):
    from PIL import Image
    result=dict(ok=False,target=nav["target"])
    try:
        for stage,key in (("before","from_title"),("after","to_title")):
            if stage=="after":
                l,t,r,b=nav["rect"];result["click"]=tap(session.owned,session.main,[(l+r)//2,(t+b)//2])
                time.sleep(.8)
            frame=session.snap("navigation-"+stage)
            crop=session.folder/("navigation-title-"+stage+".png")
            with Image.open(frame["path"]) as pic:pic.crop(evidence.box(nav["title_rect"],pic.size)).save(crop)
            result[stage]=dict(frame=frame,titleCrop=str(crop),expectedTitle=nav[key])
            result[stage]["ocr"]=io.expect_text(crop,[nav[key]])
        result["ok"]=result["before"]["frame"]["sha256"]!=result["after"]["frame"]["sha256"]
    except (OSError,RuntimeError,ValueError) as exc:result.update(error=str(exc))
    return result


def opaque_click(item,fit):
    """One point supported by BOTH supplied PNG alpha masks, not transparent center."""
    from PIL import Image
    rect=item["rect"];width,height=rect[2]-rect[0],rect[3]-rect[1]
    masks=[]
    for state in item["states"]:
        with Image.open(state["path"]) as im:im=im.convert("RGBA")
        if fit in ("vendor-inclusive-nearest","vendor-inclusive-premultiplied"):im=im.resize((width+1,height+1),Image.Resampling.NEAREST).crop((0,0,width,height))
        elif fit=="stretch":im=im.resize((width,height),Image.Resampling.BILINEAR)
        elif fit!="native" or im.size!=(width,height):raise ValueError("Unqualified click image fit")
        masks.append(im.getchannel("A"))
    candidates=[(min(m.getpixel((x,y)) for m in masks),-((x-width/2)**2+(y-height/2)**2),x,y)
                for y in range(height) for x in range(width)]
    alpha,_,x,y=max(candidates)
    if alpha<128:raise ValueError("No safely visible click pixel shared by both PNG states")
    return dict(client=[rect[0]+x,rect[1]+y],minimumStateAlpha=alpha,method="both-pinned-PNG-alpha")


def run(args):
    if not isinstance(args,dict) or not set(SCHEMA["required"])<=set(args) or set(args)-set(SCHEMA["properties"]):
        raise ValueError("Requires handoff, compile_receipt, new dest, background and explicit fit")
    handoff=Path(args["handoff"]).resolve(strict=True);compilation=Path(args["compile_receipt"]).resolve(strict=True)
    handoff_sha=vendor.sha256(handoff);compile_sha=vendor.sha256(compilation)
    h=json.loads(handoff.read_text("utf8"));c=json.loads(compilation.read_text("utf8"))
    if h.get("schema")!="weintek-native-art-handoff/1" or len(h.get("controls",[]))!=2:
        raise ValueError("Expected the two-route public native art handoff")
    if (len({t["window"] for t in h["controls"]})!=1 or len({tuple(t["rect"]) for t in h["controls"]})!=2):
        raise ValueError("Expected two distinct switches on the anchored page")
    if c.get("ok") is not True or c.get("errors")!=0 or c.get("sourceSha256")!=h["projectSha256"]:
        raise ValueError("Official compilation receipt does not accept this exact handoff source")
    pins={handoff:handoff_sha,compilation:compile_sha,Path(h["project"]).resolve(strict=True):h["projectSha256"]}
    runtime=Path(c["runtime"]).resolve(strict=True);pins[runtime]=c["runtimeSha256"]
    windows,meta=interaction.decoded(runtime,c["runtimeSha256"])
    if "navigationProbe" in h:nav_probe(windows,h["controls"][0]["window"],h["navigationProbe"])
    data,_=rr.archive(runtime);groups=native_art_runtime.gallery(data)
    targets=[]
    for item in h["controls"]:
        obj=interaction.control(windows,item,{"切换"})
        if obj.get("readBinding")!=obj.get("writeBinding") or any(obj.get(k)!=item[k] for k in ("device","area","address")):
            raise ValueError("Actual runtime read/write binding differs from artwork handoff")
        if obj["device"]!="Local HMI" or obj["area"]!="LB":raise ValueError("Only offline Local HMI LB is qualified")
        if "feedbackRect" in item:
            lamp=interaction.control(windows,dict(window=item["window"],rect=item["feedbackRect"]),{"指示灯"})
            if any(lamp.get(k)!=obj.get(k) for k in ("device","area","address")) or lamp.get("writable") is not False:
                raise ValueError("Diagnostic feedback is not a read-only lamp on the same native bit")
            a,b=item["rect"],item["feedbackRect"]
            if a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]:raise ValueError("Feedback overlaps the switch")
        raw=rr.block(data,obj["recordOffset"],101)
        if not rr.ts_picture(raw) or raw[79]!=2:
            raise ValueError("Unknown TS picture profile/action")
        index=rr.number(raw,91)
        for state in item["states"]:
            pins[Path(state["path"]).resolve(strict=True)]=state["sha256"]
        if [s["state"] for s in item["states"]]!=[0,1] or index>=len(groups) or [s["sha256"] for s in groups[index]]!=[s["sha256"] for s in item["states"]]:
            raise ValueError("Actual TS +91 -> GL/BE ordered PNG hashes differ from handoff")
        targets.append(dict(item=item,actual=obj,resourceIndex=index,states=groups[index],
                            pictureReferenceOffset=obj["recordOffset"]+91,actualHeader=raw[:7].hex()))
    for path,digest in pins.items():
        if vendor.sha256(path)!=digest:raise ValueError("Pinned input differs: "+str(path))
    if ("saved_observation" in args)!=("observation_sha256" in args):raise ValueError("Saved observation requires its fingerprint")
    if "saved_observation" in args:
        if "executable_path" in args or "input_method" in args:raise ValueError("Frame replay does not take viewer options")
        return replay(args,targets,pins,h["projectSha256"],c["runtimeSha256"])
    executable=vendor.discover("cMTViewer.exe",args.get("executable_path"))
    folder=vendor.new_destination(args["dest"],runtime,executable)
    result=dict(ok=False,operation="art-switch-pair",**meta,sourceSha256=h["projectSha256"],
                compileReceipt=str(compilation),warnings=c.get("warnings"),fieldVerified=False,deviceActions=False,controls=[])
    method=args.get("input_method","posted")
    if method not in ("posted","pointer"):raise ValueError("Unknown input method")
    tap=io.pointer if method=="pointer" else io.posted_tap
    session=interaction.Session(runtime,c["runtimeSha256"],folder,executable,foreground=(method=="pointer"))
    try:
        with session:
            anchor=session.snap("screen-anchor");result["screenAnchor"]=dict(frame=anchor,ocr=io.expect_text(anchor["path"],[h["controls"][0]["title"]]))
            for i,target in enumerate(targets):
                item=target["item"];sub=folder/f"route-{i}";sub.mkdir()
                point=opaque_click(item,args["fit"])
                frames=[session.snap(f"route-{i}-off")];clicks=[]
                for name in ("on","off-again"):
                    clicks.append(tap(session.owned,session.main,point["client"]));time.sleep(.8)
                    frames.append(session.snap(f"route-{i}-{name}"))
                row=dict(**target,frames=frames,clicks=clicks,clickSelection=point)
                try:
                    measure(row,sub,args["background"],args["fit"])
                except ValueError as exc:
                    row.update(ok=False,error=str(exc))
                result["controls"].append(row)
            passed=all(r["ok"] for r in result["controls"])
            result.update(ok=passed,sameProcessVerified=True,orderedOriginalsVerified=passed,
                          allOutsidePixelsUnchanged=all(r.get("neighboursUnchanged") for r in result["controls"]))
            if not passed:result["error"]="; ".join(r["item"]["control"]+": "+r["error"] for r in result["controls"] if not r["ok"])
            if "navigationProbe" in h:result["navigationProbe"]=probe_navigation(session,tap,h["navigationProbe"])
    except Exception as exc:result.update(ok=False,error=f"{type(exc).__name__}: {exc}")
    result["session"]=session.report
    changed=[str(p) for p,digest in pins.items() if vendor.sha256(p)!=digest]
    result["inputsUnchanged"]=not changed
    if changed:result.update(ok=False,changedInputs=changed)
    if not session.report.get("runtimeUnchanged"):result["ok"]=False
    return vendor.receipt(folder,"interaction-art",result)
