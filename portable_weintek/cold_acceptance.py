# Source: pcyamzguy12138/weintek-hmi-mcp
"""Owned offline cold-start acceptance and read-only evidence replay.

collect is an explicit future GUI operation (allow_offline_launch=True).
All other modes only read supplied files. No model is execution evidence.
"""
import hashlib
import importlib
import json
from pathlib import Path


def module(name):
    return importlib.import_module((__package__+"." if __package__ else "")+name)


def file(path):
    p=Path(path).resolve(strict=True)
    if not p.is_file() or p.stat().st_size>256*1024**2:raise ValueError("Regular file <=256 MiB required")
    return p


def sha(path):
    h=hashlib.sha256()
    with file(path).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()


def document(path):
    p=file(path)
    if p.stat().st_size>16*1024**2:raise ValueError("Evidence JSON exceeds 16 MiB")
    return module("engine").load(p)


def write(path,value):
    with Path(path).open("x",encoding="utf-8") as f:json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False)


def stable(proofs):
    if any(sha(p)!=v for p,v in proofs.items()):raise ValueError("Evidence changed during acceptance")


def runtime(args,local_only=False):
    p=file(args["runtime"]);pin=args["expected_runtime_sha256"].lower()
    if sha(p)!=pin:raise ValueError("Actual runtime hash differs from pin")
    rr=module("runtime_records");data,meta=rr.archive(p)
    devs,pos=rr.devices(data)
    if local_only:
        if len(devs)!=1 or devs[0]["name"]!="Local HMI" or devs[0]["driver"]!=255:
            raise ValueError("Launch refused: runtime contains external or unsupported devices")
        import tarfile
        with tarfile.open(p,"r:*") as arc:
            if any("/driver/" in m.name for m in arc):raise ValueError("Launch refused: external driver members")
        macros=rr.macros(data)
        # Parse only to restrict I/O calls; never evaluate a macro as evidence.
        for macro in macros:
            ops=module("macro_lab").parse(macro["sourceText"])
            if any(op[0]=="io" and not op[3].startswith("Local HMI/") for op in ops):
                raise ValueError("Launch refused: macro I/O is not exclusively Local HMI")
    return p,data,devs,pos,meta


def session_proof(doc,pin):
    errors=[]
    if doc.get("schema")!="weintek-cold-session/1":errors.append("unsupported session schema")
    if doc.get("runtimeSha256")!=pin:errors.append("session/runtime hash mismatch")
    proc=doc.get("process",{});pid,start=proc.get("pid"),proc.get("started")
    if type(pid) is not int or pid<=0 or type(start) not in (int,float) or not __import__('math').isfinite(start):
        errors.append("missing process identity")
    cmd=doc.get("command",[])
    if not isinstance(cmd,list) or len(cmd)!=4 or cmd[1:2]!=["-fs"] or cmd[-1:]!=["-allinone"]:
        errors.append("not an explicit private -fs command")
    elif (not Path(doc.get("workspace","")).is_absolute() or Path(cmd[0]).parent!=Path(doc["workspace"])
          or not Path(cmd[2]).is_relative_to(Path(doc["workspace"])/"unpacked")):
        errors.append("command is outside the private workspace")
    if doc.get("closed") is not True or doc.get("runtimeUnchanged") is not True:errors.append("session not closed or runtime changed")
    stopped=doc.get("stoppedAt")
    if type(stopped) not in (int,float) or not __import__('math').isfinite(stopped) or type(start) not in (int,float) or stopped<start:
        errors.append("missing chronological process stop")
    if doc.get("phase")=="cold":
        if doc.get("prelaunchFiles")!=[] or doc.get("prelaunchObserved") is not True:
            errors.append("startup empty memory was not observed")
    elif doc.get("phase")=="restart":
        if not doc.get("prelaunchFiles") or not doc.get("priorProcess") or doc.get("prelaunchObserved") is not True:
            errors.append("retained restart memory/prior process absent")
    else:errors.append("unknown launch phase")
    if doc.get("localOnlyValidated") is not True:errors.append("no local-only launch gate evidence")
    return errors


def inspect(args):
    p,data,devs,pos,meta=runtime(args,local_only=True)
    mf=file(args["manifest"]);doc=document(mf)
    proofs={str(p):sha(p),str(mf):sha(mf)};errors=session_proof(doc,sha(p));checks={};snapshots={}
    if doc.get("projectSha256")!=meta["projectSha256"]:errors.append("launched project member is not hash-bound to actual CXOB")
    for kind,entry in doc.get("databases",{}).items():
        if kind not in ("recipe","sampling","events"):raise ValueError("Unknown captured database role")
        db=file(entry["path"])
        if sha(db)!=entry["sha256"]:raise ValueError("Captured database hash mismatch")
        if entry.get("closedSnapshot") is not True:errors.append(kind+": no closed post-stop database snapshot")
        proofs[str(db)]=sha(db)
        workers=entry.get("workers",[])
        root=Path(doc.get("workspace",""))
        original=Path(entry.get("sourcePath",""))
        if not root.is_absolute() or not original.is_absolute() or not original.is_relative_to(root/"HMI_memory"):
            errors.append(kind+": database not inside recorded private memory")
        capture=entry.get("capturedAt")
        owners=[w for w in workers if entry.get("sourcePath") in w.get("databases",[]) and
                Path(w.get("executable","")).is_absolute() and Path(w["executable"]).is_relative_to(root) and
                type(w.get("started")) in (int,float) and type(capture) in (int,float) and
                doc.get("process",{}).get("started",float("inf"))<=w["started"]<=capture<=doc.get("stoppedAt",-1)]
        if not owners:errors.append(kind+": no owned process observed holding source SQLite")
        snapshot=module("cold_acceptance_store").snapshot(db);snapshots[kind]=snapshot
        if kind=="recipe":checks[kind]=module("cold_acceptance_store").recipe(snapshot,module("cold_acceptance_store").compiled_recipes(data,pos))
        elif kind=="sampling":
            group=module("interaction_sampling")._group(p,sha(p),entry["group"])
            checks[kind]=module("cold_acceptance_store").sampling(snapshot,group)
        else:
            rr=module("runtime_records");alarms=rr.alarms(data,devs,rr.assets(data))
            checks[kind]=module("cold_acceptance_store").events(snapshot,alarms,args.get("require_recovery",False))
    if not checks:errors.append("no actual SQLite snapshots")
    steps=doc.get("steps",[])
    step_checks=[]
    for step in steps:
        if step.get("pid")!=doc.get("process",{}).get("pid"):errors.append("step PID is not this launch")
        if step.get("ok") is not True:errors.append("an observed process step failed")
        for name in ("beforeFrame","afterFrame"):
            if name in step:
                frame=step[name];path=file(frame["path"])
                if sha(path)!=frame["sha256"]:raise ValueError("Recorded step frame changed")
                proofs[str(path)]=sha(path)
        observed=module("cold_acceptance_process").replay_step(step,args,doc.get("process",{}),proofs)
        step_checks.append(observed)
        if not observed["ok"]:errors.append("actual process-step replay failed")
    stable(proofs)
    ok=not errors and all(v["ok"] for v in checks.values())
    return dict(ok=ok,status="verified-records" if ok else "incomplete-or-mismatch",checks=checks,problems=errors,
                recipeInitialsVerified=ok and "recipe" in checks,
                committedSamplingVerified=ok and "sampling" in checks,
                alarmEventsVerified=ok and "events" in checks,
                phase=doc.get("phase"),process=doc.get("process"),workspace=doc.get("workspace"),
                runtimeSha256=sha(p),files=proofs,steps=step_checks,sourceUnchanged=True,
                evidence="actual SQLite + hash-bound owned-session records, not a model",
                recordAuthenticityVerified=False,physicalStorageVerified=False,guiUsed=False)


def compare(args):
    rows=[];docs=[];proofs={};identities=set()
    for item in args["runs"]:
        if not isinstance(item,dict) or set(item)!={"runtime","expected_runtime_sha256","manifest"}:raise ValueError("Each run requires runtime, pin and manifest only")
        result=inspect(dict(item))
        doc=document(item["manifest"]);docs.append(doc)
        token=(doc.get("process",{}).get("pid"),doc.get("process",{}).get("started"))
        if token in identities:raise ValueError("Repeated process identity is not an independent new launch")
        identities.add(token);rows.append(result);proofs.update(result["files"])
    if len(rows)!=2:raise ValueError("Compare exactly two independent launches")
    if docs[1].get("process",{}).get("started",0)<=docs[0].get("process",{}).get("started",0):
        raise ValueError("Launches are not in independent chronological order")
    if docs[1].get("process",{}).get("started",0)<docs[0].get("stoppedAt",float("inf")):
        raise ValueError("New launch predates the prior recorded process stop")
    store=module("cold_acceptance_store");retention={};initials=[];unsupported=[]
    for kind in set(docs[0].get("databases",{}))|set(docs[1].get("databases",{})):
        if not all(kind in d.get("databases",{}) for d in docs):
            unsupported.append(kind+": missing one launch snapshot");continue
        left,right=[store.snapshot(d["databases"][kind]["path"]) for d in docs]
        if kind=="recipe":initials=store.differences(left,right)
        elif docs[1].get("phase")=="restart":retention[kind]=store.retained(left,right,kind)
    if docs[1].get("phase")=="restart":
        if docs[1].get("priorProcess")!=docs[0].get("process") or docs[0].get("workspaceIdentity")!=docs[1].get("workspaceIdentity"):
            unsupported.append("restart is not linked to the prior owned workspace/process")
        expected_seed=docs[1].get("prelaunchFiles",[])
        for kind,entry in docs[0].get("databases",{}).items():
            if not any(v.get("path")==entry.get("sourcePath") and v.get("sha256")==entry.get("sourceSha256AfterStop") for v in expected_seed):
                unsupported.append(kind+": post-stop source hash not bound to restart seed")
    expected=args.get("expected_changes",[])
    if json.dumps(initials,sort_keys=True,allow_nan=False)!=json.dumps(expected,sort_keys=True,allow_nan=False):unsupported.append("actual recipe cell differences do not exactly match expected_changes")
    stable(proofs)
    ok=all(r["ok"] for r in rows) and not unsupported and all(r["ok"] for r in retention.values())
    return dict(ok=ok,runs=rows,initialDifferences=initials,retention=retention,problems=unsupported,
                recipeInitialsCompared=all("recipe" in d.get("databases",{}) for d in docs),
                independentLaunchesVerified=True,freshColdPair=all(d.get("phase")=="cold" for d in docs),
                retainedRestart=docs[1].get("phase")=="restart",guiUsed=False,recordAuthenticityVerified=False)


_TEXT={"type":"string","minLength":1}
_PIN={"type":"string","pattern":"^[0-9a-fA-F]{64}$"}
_FIELDS={k:_TEXT for k in ("runtime","manifest","dest","path","other","sampling_group","executable_path","log")}
_FIELDS.update(expected_runtime_sha256=_PIN,allow_offline_launch={"const":True},
               strategy={"enum":["single","fresh-pair","restart"],"default":"fresh-pair"},
               recipe={"type":"boolean","default":True},events={"type":"boolean","default":False},
               require_recovery={"type":"boolean","default":False},
               timeout_seconds={"type":"number","minimum":20,"maximum":300,"default":120},
               kind={"enum":["sampling","events"]},
               runs={"type":"array","minItems":2,"maxItems":2,"items":{"type":"object","required":["runtime","expected_runtime_sha256","manifest"],"additionalProperties":False,
                     "properties":{"runtime":_TEXT,"expected_runtime_sha256":_PIN,"manifest":_TEXT}}},
               expected_changes={"type":"array","maxItems":1000,"items":{"type":"object","required":["table","slot","field","before","after"],"additionalProperties":False,
                   "properties":{"table":_TEXT,"slot":{"type":"integer","minimum":1},"field":_TEXT,"before":{},"after":{}}}},
               steps={"type":"array","maxItems":16,"items":{"type":"object","required":["op","target","expected_texts","sampling_group","expected_value"],"additionalProperties":False,
                   "properties":{"op":{"enum":["navigate-hold","recipe-button"]},"target":{"type":"object"},"expected_texts":{"type":"array","minItems":1,"items":_TEXT},
                                 "sampling_group":_TEXT,"expected_value":{"type":"integer","minimum":0,"maximum":65535},"target_window":{"type":"integer"}}}})
MODES={"collect":(("runtime","expected_runtime_sha256","dest","allow_offline_launch"),("strategy","recipe","events","sampling_group","timeout_seconds","steps","executable_path")),
       "inspect":(("runtime","expected_runtime_sha256","manifest"),("require_recovery",)),
       "compare":(("runs",),("expected_changes",)),
       "history":(("runtime","expected_runtime_sha256","path","kind"),("other","sampling_group","require_recovery","log")),
       "process":(("runtime","expected_runtime_sha256","log"),())}
SCHEMA={"$schema":"https://json-schema.org/draft/2020-12/schema","title":"weintek-cold-acceptance/1","oneOf":[
    {"type":"object","required":["mode",*req],"additionalProperties":False,
     "properties":{"mode":{"const":mode},**{k:_FIELDS[k] for k in (*req,*opt)}}} for mode,(req,opt) in MODES.items()]}


def run(args):
    if not isinstance(args,dict) or args.get("mode") not in MODES:raise ValueError("Unknown mode; see SCHEMA")
    mode=args["mode"];req,opt=MODES[mode]
    if not set(req)<=args.keys()<={"mode",*req,*opt}:raise ValueError("Invalid mode fields")
    for k in set(args)&_FIELDS.keys()-{"allow_offline_launch","recipe","events","require_recovery","timeout_seconds","runs","expected_changes","steps"}:
        if not isinstance(args[k],str) or not args[k]:raise ValueError("Nonempty text required: "+k)
    for k in ("recipe","events","require_recovery"):
        if k in args and type(args[k]) is not bool:raise ValueError("Boolean required: "+k)
    if mode=="collect":
        if args["allow_offline_launch"] is not True:raise ValueError("Explicit offline launch authorization required")
        if "steps" in args and (not isinstance(args["steps"],list) or len(args["steps"])>16):raise ValueError("Use at most 16 explicit process steps")
        result=module("cold_acceptance_session").collect(args)
    elif mode=="inspect":result=inspect(args)
    elif mode=="compare":
        if not isinstance(args["runs"],list) or len(args["runs"])!=2:raise ValueError("Exactly two runs required")
        if "expected_changes" in args and (not isinstance(args["expected_changes"],list) or len(args["expected_changes"])>1000):raise ValueError("expected_changes must be a bounded list")
        result=compare(args)
    elif mode=="history":result=module("cold_acceptance_store").history(args)
    else:result=module("cold_acceptance_process").check(args)
    return dict(result,schema="weintek-cold-acceptance-result/1",deviceActions=False,modelUsedAsEvidence=False)
