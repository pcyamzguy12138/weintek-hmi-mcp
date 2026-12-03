# Source: pcyamzguy12138/weintek-hmi-mcp
"""Owned native clipboard insertion; no external session/clipboard attachment.

Called by editor_ops.run(mode='canvas-insert'). Requires the matching public
layout index and source pin. Only ordinary TX/FK objects are qualified here.
The editor creates the native clipboard bytes; this code never synthesizes
EBClipboardObject. The saved CMTP must contain exactly the expected records.
No compile, simulator, device, or existing-window operation is performed.
"""
from pathlib import Path
import re
import shutil
import struct
import time

if __package__:
    from . import editor_ops_native as eb, editor_ops_guard as guard, vendor
    from . import native, source_view, engine, layout
else:
    import editor_ops_native as eb, editor_ops_guard as guard, vendor
    import native, source_view, engine, layout

FORMAT="EBClipboardObject"
CUT_COMMAND_ID=57635


def identity(record):
    if record[2] not in (21,33):raise ValueError("Canvas insertion currently qualifies only native TX/FK objects")
    offset=native.fields(record)[12][0]-93
    return ("TX" if record[2]==21 else "FK")+"_"+str(struct.unpack_from("<I",record,offset)[0]),offset


def normalized(record):
    _,at=identity(record)
    return record[:at]+bytes(4)+record[at+4:]


def translated(record,rect):
    fields=native.fields(record);at=fields[12][0]-63
    old=struct.unpack_from("<4i",record,at)
    if old[2]-old[0]!=rect[2]-rect[0] or old[3]-old[1]!=rect[3]-rect[1]:
        raise ValueError("Insertion cannot resize the native clipboard object")
    dx,dy=rect[0]-old[0],rect[1]-old[1]
    edits=[(at,at+16,native.P(*rect))]
    for field in layout.font_indices(record[2]):
        z=fields[field][1]+1;x,y=struct.unpack_from("<2i",record,z)
        edits.append((z,z+8,native.P(x+dx,y+dy)))
    return native.splice(record,edits)


def prepare(project,index,index_sha,source_window,target_window,object_id,rect,transfer):
    if vendor.sha256(Path(index))!=index_sha.lower():raise ValueError("Canvas layout index pin differs")
    view,spans,raw,idx=source_view.records(project,index)
    if transfer not in ("copy","cut") or (transfer=="cut" and source_window==target_window):
        raise ValueError("Use copy, or cut between two different managed windows")
    if not isinstance(rect,list) or len(rect)!=4 or any(type(v) is not int for v in rect) or not 0<=rect[0]<rect[2]<=view["canvas"][0] or not 0<=rect[1]<rect[3]<=view["canvas"][1]:
        raise ValueError("Expected insertion rectangle is outside the managed canvas")
    _,data=native.decode(raw);profile=engine.profiles()[view["template"]]
    pages={}
    for page in view["pages"]:
        records=[data[spans[(page["title"],o["key"])][0]:sum(spans[(page["title"],o["key"])])] for o in page["objects"]]
        label=idx.get("nativeTitles",{}).get(page["title"],page["title"])
        marker=native.string(label)+native.P(*view["canvas"])
        if data.count(marker)!=1:raise ValueError("Managed page marker is not unique")
        start=data.index(marker);count_at=start+len(native.string(label))+profile["native"]["headBytes"]
        descriptor=profile["native"]["descriptorBytes"]
        pages[page["id"]]=dict(title=page["title"],marker=marker,head=data[start:count_at],
            descriptor=data[count_at+4:count_at+4+descriptor],records=records)
        end=max((a+n for (title,_),(a,n) in spans.items() if title==page["title"]),default=count_at+4+descriptor)
        pages[page["id"]]["tail"]=data[end:end+32]
    if source_window not in pages or target_window not in pages:raise ValueError("Source/target window is not managed by the pinned index")
    matches=[r for r in pages[source_window]["records"] if r[2] in (21,33) and identity(r)[0]==object_id]
    if len(matches)!=1:raise ValueError("Native source object ID is absent or ambiguous")
    original=matches[0];expected=translated(original,rect)
    return dict(pages=pages,original=original,expected=expected,sourceWindow=source_window,
                targetWindow=target_window,transfer=transfer,sourceSha256=native.digest(raw),index=idx)


def readback(project,plan):
    """Consume the declared native record count with an exact candidate pool.

    No guessed record lengths or global string search are used for inserted
    objects. Existing records retain ALL bytes. Only the new object's ID may
    differ from the expected translated source record.
    """
    _,data=native.decode(Path(project).read_bytes());new=None;observed=[]
    for window,page in plan["pages"].items():
        expected=list(page["records"])
        if window==plan["sourceWindow"] and plan["transfer"]=="cut":expected.remove(plan["original"])
        has_new=window==plan["targetWindow"]
        marker=page["marker"]
        if data.count(marker)!=1:raise ValueError("Saved managed page framing is absent or ambiguous")
        start=data.index(marker);at=start+len(page["head"])
        if data[start:at]!=page["head"]:raise ValueError("Saved page header differs")
        count=struct.unpack_from("<I",data,at)[0];at+=4
        if count!=1+len(expected)+has_new or data[at:at+len(page["descriptor"])]!=page["descriptor"]:
            raise ValueError("Saved native page count/descriptor differs")
        at+=len(page["descriptor"]);inserted=None
        for _ in range(count-1):
            old=next((r for r in expected if data.startswith(r,at)),None)
            if old is not None:expected.remove(old);at+=len(old);continue
            candidate=data[at:at+len(plan["expected"])]
            if not has_new or inserted is not None or normalized(candidate)!=normalized(plan["expected"]):
                raise ValueError("Saved object differs from the exact old/new native record pool")
            key,_=identity(candidate)
            if any(r[2] in (21,33) and identity(r)[0]==key for r in page["records"]):
                raise ValueError("Inserted native object ID collides with an existing object")
            inserted=dict(object=key,recordSha256=native.digest(candidate),**source_view.control(candidate))
            at+=len(candidate)
        if expected or has_new!=(inserted is not None):raise ValueError("Saved object pool was not consumed exactly once")
        if data[at:at+len(page["tail"])]!=page["tail"]:raise ValueError("Saved page tail contains undeclared/changed bytes")
        if inserted is not None:new=inserted
        observed.append(dict(window=window,objects=count-1,existingRecordsUnchanged=True))
    return dict(ok=True,inserted=new,pages=observed,projectSha256=vendor.sha256(Path(project)),
                evidence="saved CMTP declared counts + exact existing records + new record normalized only at object ID")


def wait(check,message,timeout):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        value=check()
        if value:return value
        time.sleep(.15)
    raise TimeoutError(message)


def clip_hash():
    import win32clipboard as clipboard
    clipboard.OpenClipboard()
    try:
        fmt=clipboard.RegisterClipboardFormat(FORMAT)
        if not clipboard.IsClipboardFormatAvailable(fmt):raise ValueError("Owned native object clipboard is absent")
        return native.digest(clipboard.GetClipboardData(fmt))
    finally:clipboard.CloseClipboard()


def active(main,window):
    return bool(re.search(r" - \[\s*"+str(window)+r"\s*-\s+",eb._window_title(eb._user32(),main)))


def insert(project_path,out_dir,*,index_path,expected_index_sha256,source_window,target_window,
           object_id,expected_rect,transfer="copy",executable_path=None,load_timeout=120.,dialog_timeout=15.):
    plan=prepare(project_path,index_path,expected_index_sha256,source_window,target_window,object_id,expected_rect,transfer)
    out_dir=Path(out_dir);out_dir.mkdir(exist_ok=False,parents=True)
    copy=out_dir/"canvas.cmtp";shutil.copy2(project_path,copy)
    import psutil
    process=None;main=None;result=dict(ok=False,project_copy=str(copy),guiVerified=False)
    def owned():return guard.project_identity(main,copy)
    def activate(window):
        owned()
        result.setdefault("activations",[]).append(eb._activate_easybuilder_window_by_id(main,process,window,out_dir,
            "canvas",max_pages=16,dialog_timeout=dialog_timeout,memory_limit_mb=2048,min_available_memory_mb=512,resource_samples=[]))
        if not active(main,window):raise ValueError("Owned editor title does not confirm requested active canvas")
    try:
        pop=eb.subprocess.Popen([str(executable_path),str(copy)],cwd=str(Path(executable_path).parent),stdout=eb.subprocess.DEVNULL,stderr=eb.subprocess.DEVNULL)
        process=psutil.Process(pop.pid)
        main=eb._wait_for_main_window(process,copy.name,load_timeout,2048,512,[],[]);owned()
        result.update(pid=process.pid,started=process.create_time())
        activate(source_window)
        existing={w["handle"] for w in eb._top_level_window_details(process.pid)}
        eb._post_editor_command(main,eb.SELECT_ALL_OBJECTS_COMMAND_ID);time.sleep(.3)
        eb._post_editor_command(main,eb.OBJECT_PROPERTIES_COMMAND_ID)
        def selection():
            rows=[w for w in eb._top_level_window_details(process.pid) if w["handle"] not in existing and w["class_name"]=="#32770"]
            if len(rows)>1:raise ValueError("Owned selection dialog is ambiguous")
            return rows[0] if rows else None
        dialog=wait(selection,"Owned object selection dialog did not open",dialog_timeout)
        box=eb._child_by_control_id(dialog["handle"],1343)
        items=eb._listbox_items(box["handle"]);eb._select_listbox_item(box["handle"],items,object_id)
        eb._click_native_button(eb._child_by_control_id(dialog["handle"],2)["handle"])
        wait(lambda:not eb._user32().IsWindow(dialog["handle"]),"Selection dialog did not close",dialog_timeout)
        owned()
        if not active(main,source_window) or vendor.sha256(copy)!=plan["sourceSha256"]:raise ValueError("Source canvas/copy changed before transfer")
        eb._post_editor_command(main,eb.COPY_COMMAND_ID if transfer=="copy" else CUT_COMMAND_ID)
        time.sleep(.4);token=clip_hash();result["clipboardSha256"]=token
        activate(target_window);owned()
        if clip_hash()!=token or not active(main,target_window):raise ValueError("Native clipboard/target canvas changed before paste")
        with (out_dir/"paste-sent.json").open("x",encoding="utf8") as f:
            __import__('json').dump(dict(pid=process.pid,project=str(copy),clipboardSha256=token),f)
        eb._post_editor_command(main,eb.PASTE_COMMAND_ID);time.sleep(.5);owned()
        if not active(main,target_window):raise ValueError("Active canvas changed before save")
        eb._post_editor_command(main,eb.SAVE_PROJECT_COMMAND_ID)
        def saved():
            try:
                if vendor.sha256(copy)==plan["sourceSha256"]:return None
                return readback(copy,plan)
            except (OSError,ValueError,IndexError,struct.error):return None
        result["readback"]=wait(saved,"Saved CMTP failed exact native insertion readback",dialog_timeout)
        result.update(ok=True,saved=True,guiVerified=True,source_unchanged=vendor.sha256(project_path)==plan["sourceSha256"])
        result["screenshot"]=eb._capture_window(main,out_dir/"inserted.png")
    except Exception as exc:result.update(ok=False,error=f"{type(exc).__name__}: {exc}")
    finally:
        if process is not None:result["forced_cleanup"]=eb._close_owned_process(process,main)
    return result
