# Source: pcyamzguy12138/weintek-hmi-mcp
"""Explicit-launch collector using the existing owned private -fs Session lifecycle.

Importing this module does not start a process. Tests replace new_session;
production paths record prelaunch memory and observe worker-open SQLite files.
"""
from contextlib import closing
import copy
import math
from pathlib import Path
import shutil
import sqlite3
import time

if __package__:
    from .cold_acceptance import module,file,sha,write,runtime,inspect,compare
else:
    from cold_acceptance import module,file,sha,write,runtime,inspect,compare


def memory_files(root):
    memory=(Path(root)/"HMI_memory").resolve(strict=True);out=[]
    for p in sorted(memory.rglob("*")):
        if p.is_symlink() or not p.resolve().is_relative_to(memory):raise ValueError("Redirected private memory entry")
        if p.is_file():
            if len(out)>=10000:raise ValueError("Private memory file bound exceeded")
            out.append(dict(path=str(p),sha256=sha(p)))
    return out


def ready(s):
    win=module("vendor_win");until=time.monotonic()+90
    while time.monotonic()<until:
        s.owned.check()
        windows=[w for w in win.windows(s.owned.pid) if w["visible"] and ("cMT Viewer" in w["title"] or "Simulation" in w["title"])]
        if len(windows)==1:s.main=windows[0]["handle"];return
        if len(windows)>1:raise ValueError("Ambiguous owned viewer windows")
        time.sleep(.25)
    raise TimeoutError("Owned -fs viewer was not ready")


def new_session(runtime_path,pin,folder,executable=None):
    interaction=module("interaction")
    class ObservedSession(interaction.Session):
        def __enter__(self):
            try:
                interaction.io.configure_dpi()
                if sha(self.runtime)!=self.digest:raise ValueError("Runtime pin changed before launch")
                self.private=module("offline_workspace").Workspace();self.root=Path(self.private.name)
                pkg=self.root/"input.cxob";shutil.copy2(self.runtime,pkg)
                project,drivers=module("vendor_offline").unpack(pkg,self.root/"unpacked")
                if drivers:raise ValueError("External viewer drivers are not allowed for cold acceptance")
                module("vendor_offline").private_bundle(self.executable.parent,self.root,[])
                self.prelaunch=memory_files(self.root)
                if self.prelaunch:raise ValueError("Cold startup memory is not actually empty")
                stat=self.root.stat();self.identity=[stat.st_dev,stat.st_ino,stat.st_ctime_ns]
                self.command=[str(self.root/"cMTViewer.exe"),"-fs",str(project),"-allinone"]
                self.owned=module("vendor_win").OwnedProcess(self.root/"cMTViewer.exe",self.command[1:])
                self.report.update(command=self.command,pid=self.owned.pid,started=self.owned.started)
                ready(self);time.sleep(3);return self
            except BaseException:
                self.__exit__(*__import__('sys').exc_info());raise
    return ObservedSession(runtime_path,pin,folder,executable,foreground=False)


def workers(s):
    import psutil
    result=[];root=s.root.resolve()
    for p in psutil.process_iter(["pid","exe","create_time"]):
        try:
            info=p.info
            if info["exe"] and Path(info["exe"]).resolve().is_relative_to(root) and info["create_time"]>=s.owned.started:
                result.append(dict(pid=p.pid,started=info["create_time"],executable=info["exe"],
                                   databases=[str(Path(f.path).resolve()) for f in p.open_files() if f.path.lower().endswith(".db")]))
        except (psutil.NoSuchProcess,psutil.AccessDenied):continue
    return result


def stop(s):
    s.owned.close(s.main)
    import psutil
    for record in workers(s):
        try:
            p=psutil.Process(record["pid"])
            if p.create_time()!=record["started"]:raise ValueError("Worker PID was reused")
            p.terminate()
            try:p.wait(timeout=3)
            except psutil.TimeoutExpired:p.kill();p.wait(timeout=3)
        except psutil.NoSuchProcess:pass


def restart(s):
    stop(s)
    seeds=memory_files(s.root)
    if not seeds:raise ValueError("No retained private memory exists for restart")
    prior=dict(pid=s.owned.pid,started=s.owned.started)
    s.prelaunch=seeds
    s.owned=module("vendor_win").OwnedProcess(s.root/"cMTViewer.exe",s.command[1:]);s.main=None
    s.report.update(pid=s.owned.pid,started=s.owned.started)
    ready(s);time.sleep(3)
    return prior,seeds


def finalize(s,report):
    stop(s)
    for e in report["databases"].values():
        original=file(e["sourcePath"])
        module("cold_acceptance_store").snapshot(original)
        closed=sha(original)
        shutil.copyfile(original,e["path"])
        if sha(original)!=closed or sha(e["path"])!=closed:raise ValueError("Closed SQLite snapshot changed")
        e.update(sha256=closed,sourceSha256AfterStop=closed,closedSnapshot=True)
    report.update(closed=True,stoppedAt=time.time(),runtimeUnchanged=sha(s.runtime)==s.digest)


def backup(s,path,dest,deadline,minimum=None):
    p=Path(path).resolve(strict=True)
    if not p.is_relative_to(s.root.resolve()/"HMI_memory") or p.is_symlink():raise ValueError("Capture outside private memory refused")
    owners=workers(s)
    if not any(str(p) in w["databases"] for w in owners):raise ValueError("No owned worker holds this SQLite")
    with closing(sqlite3.connect(p.as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
        db.execute("PRAGMA query_only=ON");db.execute("PRAGMA trusted_schema=OFF")
        if minimum:
            for name,n in minimum.items():
                q='"'+name.replace('"','""')+'"'
                if db.execute("SELECT count(*) FROM "+q).fetchone()[0]<n:raise sqlite3.OperationalError("committed rows not ready")
        with Path(dest).open("xb"):pass
        try:
            with closing(sqlite3.connect(dest)) as output:
                def progress(*unused):
                    if time.monotonic()>deadline:raise TimeoutError("SQLite backup deadline")
                db.backup(output,pages=256,progress=progress,sleep=.05)
        except BaseException:
            Path(dest).unlink(missing_ok=True);raise
    try:module("cold_acceptance_store").snapshot(dest)
    except BaseException:
        Path(dest).unlink(missing_ok=True);raise
    return dict(path=str(dest),sha256=sha(dest),sourcePath=str(p),workers=owners,capturedAt=time.time())


def capture(s,kind,folder,timeout,compiled=None,group=None,tag=""):
    deadline=time.monotonic()+timeout;last="database not created"
    if kind=="recipe":
        candidates=lambda:[s.root/"HMI_memory/recipe/recipe.db"]
        minimum={t["name"]:t["slots"] for t in compiled}
    elif kind=="sampling":
        base=s.root/"HMI_memory/datalog";stem=group.get("historyFile")
        if stem and (Path(stem).name!=stem or "/" in stem or "\\" in stem):raise ValueError("Unsafe sampling stem")
        candidates=lambda:[base/(stem+".db")] if stem else list(base.rglob("*.db"))
        minimum={"data":13}
    else:
        candidates=lambda:list((s.root/"HMI_memory/eventlog").rglob("*.db"))
        minimum={"event":1}
    while time.monotonic()<deadline:
        s.owned.check(s.main)
        paths=[p for p in candidates() if p.is_file()]
        if len(paths)>1:raise ValueError("Ambiguous private "+kind+" databases")
        if paths:
            try:
                result=backup(s,paths[0],folder/(kind+tag+".db"),deadline,minimum)
                if group:result["group"]=group["name"]
                return result
            except (sqlite3.OperationalError,ValueError) as exc:last=str(exc)
        time.sleep(.25)
    raise TimeoutError("Actual private "+kind+" SQLite not ready: "+last)


def prepare_step(spec,args,windows,pin):
        required={"op","target","expected_texts","sampling_group","expected_value"}
        if not isinstance(spec,dict) or not required<=spec.keys()<=required|{"target_window"}:raise ValueError("Invalid observed step fields")
        if spec["op"] not in ("navigate-hold","recipe-button"):raise ValueError("Only explicit navigation hold/recipe macro taps enabled")
        if type(spec["expected_value"]) is not int or not 0<=spec["expected_value"]<=65535:raise ValueError("UINT16 expected value required")
        if not isinstance(spec["expected_texts"],list) or not spec["expected_texts"] or any(not isinstance(t,str) or not t for t in spec["expected_texts"]):
            raise ValueError("Actual post-action screen text is required")
        if not isinstance(spec["target"],dict) or set(spec["target"])!={"window","rect"}:raise ValueError("Target requires actual window and rect")
        interaction=module("interaction")
        control=interaction.control(windows,spec["target"],{"换页"} if spec["op"]=="navigate-hold" else {"执行宏"})
        group=module("interaction_sampling")._group(args["runtime"],pin,spec["sampling_group"])
        if spec["op"]=="navigate-hold":
            if control.get("target")!=spec.get("target_window"):raise ValueError("Actual navigation target differs")
        else:
            if "target_window" in spec:raise ValueError("Recipe button does not accept a navigation destination")
            rr=module("runtime_records");raw,_=rr.archive(args["runtime"])
            macros={m["id"]:m for m in rr.macros(raw)}
            macro=macros.get(control.get("macro"))
            if macro is None:raise ValueError("Actual manual macro is not embedded")
            ops=module("macro_lab").parse(macro["sourceText"])
            ref=f'Local HMI/LW/{group["address"]}'
            if not any(op[0]=="io" and op[1]=="SetData" and op[3]==ref for op in ops):
                raise ValueError("Observed sampling point is not a declared target of this actual macro")
        return control,group


def steps(s,args,folder,windows,pin):
    results=[]
    for i,spec in enumerate(args.get("steps",[])):
        control,group=prepare_step(spec,args,windows,pin)
        pre=capture(s,"sampling",folder,args.get("timeout_seconds",120),group=group,tag=f"-step{i}-before")
        pre_row=module("cold_acceptance_store").sampling(module("cold_acceptance_store").snapshot(pre["path"]),group)["lastRow"]
        if spec["op"]=="navigate-hold" and pre_row[2]!=spec["expected_value"]:raise ValueError("Pre-navigation actual value differs")
        before=s.snap(f"step{i}-before");click=s.tap(spec["target"]["rect"])
        if click.get("pid")!=s.owned.pid:raise ValueError("Click does not belong to the owned process")
        time.sleep(max(.5,group["periodMs"]/1000*1.2))
        post=capture(s,"sampling",folder,args.get("timeout_seconds",120),group=group,tag=f"-step{i}-after")
        post_row=module("cold_acceptance_store").sampling(module("cold_acceptance_store").snapshot(post["path"]),group)["lastRow"]
        after=s.snap(f"step{i}-after")
        ocr=module("interaction").io.expect_text(after["path"],spec["expected_texts"])
        valid=post_row[0]>pre_row[0] and post_row[2]==spec["expected_value"]
        if spec["op"]=="recipe-button" and post_row[2]==pre_row[2]:valid=False
        report=dict(op=spec["op"],target=spec["target"],target_window=spec.get("target_window"),pid=s.owned.pid,
                    group=group["name"],expected_value=spec["expected_value"],beforeDB=pre,afterDB=post,
                    expected_texts=spec["expected_texts"],started=s.owned.started,
                    beforeFrame=before,afterFrame=after,click=click,ocr=ocr,ok=valid)
        results.append(report)
        if not valid:raise ValueError("Actual new sample after the owned action did not match")
    return results


def collect(args):
    p,data,devs,pos,meta=runtime(args,local_only=True)
    rr=module("runtime_records");compiled=module("cold_acceptance_store").compiled_recipes(data,pos)
    if args.get("recipe",True) and not compiled:raise ValueError("Runtime has no compiled recipes; set recipe=false explicitly")
    timeout=args.get("timeout_seconds",120)
    if type(timeout) not in (int,float) or not math.isfinite(timeout) or not 20<=timeout<=300:raise ValueError("timeout_seconds must be 20..300")
    strategy=args.get("strategy","fresh-pair")
    if strategy not in ("single","fresh-pair","restart"):raise ValueError("Unknown launch strategy")
    if not args.get("recipe",True) and not args.get("events",False) and "sampling_group" not in args:
        raise ValueError("Select an actual recipe, sample or event SQLite capture")
    group=module("interaction_sampling")._group(p,sha(p),args["sampling_group"]) if "sampling_group" in args else None
    windows=module("interaction").decoded(p,sha(p))[0]
    # Factory system windows include unsupported keypad/diagnostic controls.
    # They are not clicked or accepted by this workflow. Every explicit step
    # must instead resolve to a supported control and a Local HMI sample point.
    unreviewed=sum(any(not o.get("decoded") for o in w["controls"]) for w in windows)
    for spec in args.get("steps",[]):prepare_step(spec,args,windows,sha(p))
    dest=Path(args["dest"]).resolve()
    if dest.exists() or dest.is_relative_to(p.parent):raise ValueError("Use a new output directory outside runtime source directory")
    dest.mkdir(parents=True)
    manifests=[];failure=None
    def phase(s,number,kind,prior=None):
        folder=dest/f"run-{number}";folder.mkdir(exist_ok=True);s.folder=folder
        report=dict(schema="weintek-cold-session/1",runtime=str(p),runtimeSha256=sha(p),phase=kind,
                    projectSha256=sha(s.command[2]),
                    prelaunchObserved=True,prelaunchFiles=copy.deepcopy(s.prelaunch),
                    process=dict(pid=s.owned.pid,started=s.owned.started),priorProcess=prior,
                    workspace=str(s.root),workspaceIdentity=s.identity,command=s.command,
                    localOnlyValidated=True,databases={},steps=[],closed=False,runtimeUnchanged=False)
        try:
            if args.get("recipe",True):report["databases"]["recipe"]=capture(s,"recipe",folder,timeout,compiled=compiled)
            if group:report["databases"]["sampling"]=capture(s,"sampling",folder,timeout,group=group)
            if args.get("steps"):report["steps"]=steps(s,args,folder,windows,sha(p))
            if args.get("events",False):report["databases"]["events"]=capture(s,"events",folder,timeout)
        except Exception as exc:
            report.update(error=f"{type(exc).__name__}: {exc}",ok=False)
            write(folder/"failed-session.json",report)
            raise
        return report
    try:
        count=2 if strategy=="fresh-pair" else 1
        for number in range(count):
            folder=dest/f"run-{number}";folder.mkdir(exist_ok=True)
            with new_session(p,sha(p),folder,args.get("executable_path")) as s:
                first=phase(s,number,"cold")
                if strategy=="restart":
                    # Stop once before seeding the next launch, retaining actual
                    # memory bytes and recording the seed hashes.
                    finalize(s,first)
                    manifests.append(first)
                    # restart() also performs an idempotent owned close.
                    prior,seeds=restart(s)
                    second=phase(s,1,"restart",prior)
                else:second=None
                finalize(s,second or first)
            finished=second or first
            finished.update(closed=True,runtimeUnchanged=s.report.get("runtimeUnchanged") is True)
            manifests.append(finished)
        for i,doc in enumerate(manifests):write(dest/f"run-{i}"/"session.json",doc)
        runs=[dict(runtime=str(p),expected_runtime_sha256=sha(p),manifest=str(dest/f"run-{i}"/"session.json")) for i in range(len(manifests))]
        result=compare(dict(runs=runs)) if len(runs)==2 else inspect(runs[0])
    except Exception as exc:
        failure=f"{type(exc).__name__}: {exc}"
        result=dict(ok=False,error=failure)
    result.update(runtime=str(p),runtimeSha256=sha(p),manifests=[str(dest/f"run-{i}"/"session.json") for i in range(len(manifests))],
                  guiUsed=True,offlineOnly=True,recordAuthenticityVerified=False,
                  unreviewedWindowCount=unreviewed,allWindowBehaviorVerified=False)
    result["failureEvidence"]=[str(p) for p in dest.glob("run-*/failed-session.json")]
    write(dest/"acceptance.json",result)
    return dict(result,receipt=str(dest/"acceptance.json"))
