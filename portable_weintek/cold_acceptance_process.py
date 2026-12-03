# Source: pcyamzguy12138/weintek-hmi-mcp
"""Replay actual owned-action logs and PNG/sample artifacts; never execute a UI."""
import math

if __package__:
    from .cold_acceptance import file,sha,document,module,runtime,stable
else:
    from cold_acceptance import file,sha,document,module,runtime,stable


def replay_step(step,args,process,proofs):
    errors=[]
    if step.get("pid")!=process.get("pid") or step.get("click",{}).get("pid")!=process.get("pid"):
        errors.append("action does not have the launch PID")
    windows=module("interaction").decoded(args["runtime"],args["expected_runtime_sha256"])[0]
    if step.get("op") not in ("navigate-hold","recipe-button"):raise ValueError("Unknown process-step dialect")
    spec=dict(op=step["op"],target=step["target"],expected_texts=step.get("expected_texts",[]),sampling_group=step["group"],expected_value=step["expected_value"])
    if step["op"]=="navigate-hold":spec["target_window"]=step.get("target_window")
    obj,group=module("cold_acceptance_session").prepare_step(spec,args,windows,args["expected_runtime_sha256"])
    if step.get("started")!=process.get("started"):errors.append("action belongs to a different launch creation time")
    if step["op"]=="navigate-hold" and obj.get("target")!=step.get("target_window"):errors.append("navigation target differs from CXOB")
    store=module("cold_acceptance_store");values=[]
    for k in ("beforeDB","afterDB"):
        db=step[k];p=file(db["path"])
        if sha(p)!=db["sha256"]:raise ValueError("Process-step sample snapshot hash mismatch")
        proofs[str(p)]=sha(p);actual=store.sampling(store.snapshot(p),group)
        if not actual["ok"]:errors.append(k+": actual sampling rows invalid")
        values.append(actual["lastRow"])
    a,b=values
    if not a or not b or b[0]<=a[0] or b[2]!=step["expected_value"]:errors.append("no new actual sample with the expected post-action value")
    changed=bool(a and b and a[2]!=b[2])
    if step["op"]=="recipe-button" and not changed:errors.append("same post-action value cannot prove a recipe-button write effect")
    if step["op"]=="navigate-hold" and a and a[2]!=step["expected_value"]:errors.append("pre-navigation value differs")
    for k in ("beforeFrame","afterFrame"):
        f=step[k];p=file(f["path"])
        if sha(p)!=f["sha256"]:raise ValueError("Process-step screenshot hash mismatch")
        proofs[str(p)]=sha(p)
        t=f.get("capturedAt")
        if type(t) not in (int,float) or not math.isfinite(t) or t<process.get("started",float("inf")):
            errors.append("screenshot does not follow launch time")
    return dict(ok=not errors,problems=errors,op=step["op"],beforeSample=a,afterSample=b,
                observedValueChanged=changed,selectedRecipeRowVerified=False,
                sameProcessRecorded=not errors,sourceControl=obj,
                pageVisibilityAuthenticated=False,evidence="owned-action record + actual new Local HMI SQLite samples")


def check(args):
    p,data,devs,pos,meta=runtime(args);log=file(args["log"]);doc=document(log)
    proofs={str(p):sha(p),str(log):sha(log)}
    if doc.get("runtimeSha256")!=sha(p):raise ValueError("Interaction log runtime differs from actual CXOB")
    if doc.get("operation")!="switch":
        return dict(ok=False,status="unsupported",problems=["Only legacy switch logs have full file-based replay; numeric/page retention requires new sampled step evidence"],guiUsed=False)
    session=doc.get("session",{});pid,start=session.get("pid"),session.get("started")
    cmd=session.get("command",[])
    if (type(pid) is not int or type(start) not in (int,float) or not math.isfinite(start) or session.get("runtimeSha256")!=sha(p)
            or session.get("flag")!="-fs" or session.get("runtimeUnchanged") is not True or not isinstance(cmd,list)
            or len(cmd)!=4 or cmd[1]!="-fs" or cmd[-1]!="-allinone"):
        raise ValueError("Missing actual owned -fs identity/command/pin")
    windows=module("interaction").decoded(p,sha(p))[0]
    target=doc["target"]
    matches=[(w,o) for w in windows for o in w["controls"] if o.get("decoded") and o.get("kind")=="切换" and o.get("rect")==target.get("rect")
             and all(o.get(k)==target.get(k) for k in ("device","area","address"))]
    if len(matches)!=1 or matches[0][1].get("device")!="Local HMI":raise ValueError("Switch target not uniquely bound to actual Local HMI control")
    if len(doc.get("clicks",[]))!=2 or any(c.get("pid")!=pid for c in doc["clicks"]):raise ValueError("Missing two owned switch clicks")
    frames=doc.get("frames",[])
    if len(frames)!=3:raise ValueError("Need three actual off/on/off screenshot files")
    from PIL import Image,ImageChops
    images=[]
    try:
        last=start
        for frame in frames:
            path=file(frame["path"])
            if sha(path)!=frame["sha256"]:raise ValueError("Switch screenshot hash mismatch")
            proofs[str(path)]=sha(path)
            t=frame.get("capturedAt")
            if type(t) not in (int,float) or not math.isfinite(t) or t<=last:raise ValueError("Switch frame sequence time is invalid")
            last=t
            image=Image.open(path)
            if image.format!="PNG" or image.width*image.height>16000000:raise ValueError("Bounded PNG screenshots required")
            images.append(image.convert("RGB"));image.close()
        if len({i.size for i in images})!=1:raise ValueError("Switch frame dimensions differ")
        rect=target["rect"];w,h=images[0].size
        if len(rect)!=4 or not 0<=rect[0]<rect[2]<=w or not 0<=rect[1]<rect[3]<=h:raise ValueError("Invalid source crop")
        crops=[i.crop(tuple(rect)) for i in images]
        try:
            changed=ImageChops.difference(crops[0],crops[1]).getbbox() is not None
            restored=ImageChops.difference(crops[0],crops[2]).getbbox() is None
        finally:
            for c in crops:c.close()
        stable(proofs)
        return dict(ok=changed and restored,targetVisualTransition=changed,restoredExactly=restored,
                    loggedSuccess=doc.get("ok"),files=proofs,guiUsed=False,sourceUnchanged=True,
                    bitMemoryReadbackVerified=False,recordAuthenticityVerified=False,
                    evidence="actual pinned CXOB control + re-compared target PNG pixels, not stored success flags")
    finally:
        for image in images:image.close()
