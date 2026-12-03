# Source: pcyamzguy12138/weintek-hmi-mcp
"""Read the General tab of selected original EB word controls, on a disposable copy."""
from pathlib import Path
import re
import shutil
import tempfile
import time

if __package__:from . import engine,vendor,vendor_win as vw
else:import engine,vendor,vendor_win as vw

OBJECT=re.compile(r"(MS|WL)_(0|[1-9][0-9]{0,4})")
MANUAL="https://dl.weintek.com/public/EBPro/UserManual/eng/UserManual_separate_chapter/Chapter-13-Objects-UserManual-eng.pdf"
TITLES=("多状态切换开关/多状态指示灯的属性","多状态指示灯/多状态切换开关的属性")


def listed_address(entry):
    m=re.fullmatch(r"((?:MS|WL)_[0-9]+)\s*:\s*(LW|PLW)-([0-9]{1,5})(?: \(16bit\)\s*:\s*([^;；\r\n]+))?",entry)
    if not m or int(m[3])>65535 or m[4] is not None and not m[1].startswith("WL_"):
        raise ValueError("未识别的本机 LW/PLW 对象清单项："+entry)
    return m[1],(m[2],int(m[3]))


def targets(rows):
    if not isinstance(rows,list) or not 1<=len(rows)<=32:raise ValueError("一次需要 1~32 个原生多态对象")
    result=[]
    for r in rows:
        engine.keys(r,("window_id","object_id"))
        w,k=r["window_id"],r["object_id"]
        if type(w)!=int or not 0<=w<=1999 or not isinstance(k,str) or not OBJECT.fullmatch(k) or (w,k) in result:
            raise ValueError("窗口号或 MS_/WL_ 原生对象标识无效或重复")
        result.append((w,k))
    return result


def interpret(key,f):
    """Only derive nominal word values for the documented direct UINT16 Value mode."""
    switch=key.startswith("MS_");n=f["count"]
    if type(n)!=int or not 1<=n<=256 or (f["lampSelected"],f["switchSelected"])!=((0,1) if switch else (1,0)):
        raise ValueError("属性页类型或状态数与所选原生对象不符")
    offset=f.get("offset")
    qualified=(f["mode"]=="数据" and f.get("format")=="16-bit Unsigned" and f.get("mapping")==0 and
               type(offset)==int and 0<=offset<=65536-n)
    return dict(kind="多态开关" if switch else "字状态指示灯",stateCount=n,fields=f,
                nominalStateValues=list(range(offset,offset+n)) if qualified else None,
                valuesEvidence="official-editor-properties-and-documented-Value-mode" if qualified else "not-qualified",
                switchDirection={"加":"JOG+","减":"JOG-"}.get(f.get("style")),
                cyclic={"停用":False,"启用":True}.get(f.get("cycle")),behaviorTested=False)


def wait(fn,reason,timeout=7):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        result=fn()
        if result:return result
        time.sleep(.12)
    raise TimeoutError(reason)


def one(seq):
    items=list(seq)
    return items[0] if len(items)==1 else None


def visible_window_step(wid,rows):
    numbered=[]
    for row,title in rows:
        m=re.fullmatch(r"\s*([0-9]{1,4})\s*[:：]\s*(\S.*?)\s*",title)
        if m:numbered.append((int(m[1]),m[2],row))
    hits=[(title,row) for n,title,row in numbered if n==wid]
    ids=[n for n,_,_ in numbered]
    if len(hits)>1:raise ValueError(f"目录树显示多个窗口 {wid}")
    if hits:return hits[0],0,ids
    direction=0
    if ids and sorted(ids)==ids:
        direction=1 if wid>ids[-1] else -1 if wid<ids[0] else 0
    return None,direction,ids


def activate(ow,h,project,wid):
    import win32api,win32gui
    from pywinauto import Desktop
    root=Desktop(backend="uia").window(handle=h).wrapper_object()
    def owned_click(e,host,double=False):
        ow.check(host)
        if e.element_info.process_id!=ow.pid or not win32gui.IsChild(h,host):raise ValueError("目录树不属于当前工程")
        pt=tuple(e.rectangle().mid_point());xy=win32gui.ScreenToClient(host,pt)
        _,_,w,b=win32gui.GetClientRect(host)
        if not (0<=xy[0]<w and 0<=xy[1]<b):raise ValueError("目录项不在可见区域")
        lp=win32api.MAKELONG(*xy)
        # Qt tracks the hovered row independently after the tree scrolls.
        ow.post(host,512,0,lp);time.sleep(.06)
        for m,k in ([(513,1),(514,0),(515,1),(514,0)] if double else [(513,1),(514,0)]):
            ow.post(host,m,k,lp);time.sleep(.06)
    def tree():return one(root.descendants(control_type="Tree"))
    tr=tree()
    if tr is None:
        tab=one(e for e in root.descendants(control_type="TabItem") if e.window_text()=="目录树")
        if tab is None:raise ValueError("未找到唯一原生目录树标签")
        owned_click(tab,tab.parent().handle);tr=wait(tree,"目录树未打开")
    host=tr
    for _ in range(5):
        if host.handle:break
        host=host.parent()
    if not host.handle or host.element_info.class_name!="Qt5QWindowIcon":raise ValueError("目录树宿主未识别")
    visited=set();extent=tr.rectangle()
    for _ in range(48):
        ow.check(host.handle)
        entries=tr.descendants(control_type="TreeItem")
        if not entries:entries=tr.children()
        visible=[]
        for e in entries:
            r=e.rectangle();x,y=tuple(r.mid_point())
            if r.width()>0 and r.height()>0 and extent.left<=x<extent.right and extent.top<=y<extent.bottom:
                visible.append((e,e.window_text()))
        hit,direction,ids=visible_window_step(wid,visible)
        if hit:break
        if not direction or tuple(ids) in visited:break
        visited.add(tuple(ids))
        x,y=tuple(extent.mid_point())
        ow.post(host.handle,0x20a,(-360*direction & 0xffff)<<16,win32api.MAKELONG(x & 0xffff,y & 0xffff));time.sleep(.22)
    if not hit:
        raise ValueError(f"目录树未定位窗口 {wid}；可见编号 {ids}，滚动 {len(visited)} 次；当前行 {[v for _,v in visible[:8]]}")
    title,row=hit
    expected=f" - [{wid} - {title}]";state={"copy":project}
    def active():
        ow.check(h);vw.dismiss_notices(ow,state)
        name=win32gui.GetWindowText(h).rsplit(" - [",1)[-1]
        return name.endswith("]") and name[:-1].strip()==f"{wid} - {title}" and win32gui.IsWindowEnabled(h)
    if not active():
        owned_click(row,host.handle,True)
        try:wait(active,"目标窗口未成为活动文档")
        except TimeoutError as exc:raise TimeoutError(f"期望窗口 {expected}，实际：{win32gui.GetWindowText(h)}") from exc
    return title


def read_fields(ow,h,key):
    import win32gui
    from pywinauto.controls.win32_controls import ComboBoxWrapper,EditWrapper
    controls=[z for z in vw.windows(ow.pid,h) if z["visible"]]
    def get(code,cls,optional=False):
        z=one(z for z in controls if z["id"]==code and z["className"]==cls)
        if z is None:
            if optional:return None
            raise ValueError(f"常规属性 {code}/{cls} 缺失或不唯一")
        handle=z["handle"];ow.check(handle)
        if cls=="ComboBox":return ComboBoxWrapper(handle).selected_text()
        if cls=="Edit":return EditWrapper(handle).window_text()
        if cls=="Button":return win32gui.SendMessage(handle,0xf0,0,0)
        return z["title"]
    offset=get(1083,"Edit",True)
    fields=dict(lampSelected=get(1005,"Button"),switchSelected=get(1006,"Button"),mode=get(1411,"ComboBox"),
                count=int(get(1209,"ComboBox")),offset=int(offset) if offset and re.fullmatch("-?[0-9]+",offset) else None,
                mapping=get(1568,"Button",True),format=get(1342,"Static",True),device=get(1646,"ComboBox",True))
    if key.startswith("MS_"):
        fields.update(style=get(1151,"ComboBox"),cycle=get(1153,"ComboBox",True),
                      separateAddresses=get(1205,"Button",True),onRelease=get(1650,"Button",True))
    return interpret(key,fields)


def collect(ow,h,project,spec,items,inventories,endpoint=None,*,edit_fixture=None):
    import win32gui
    from pywinauto.controls.win32_controls import ListBoxWrapper
    if __package__:from .editor_ops_native import SELECT_ALL_OBJECTS_COMMAND_ID,OBJECT_PROPERTIES_COMMAND_ID
    else:from editor_ops_native import SELECT_ALL_OBJECTS_COMMAND_ID,OBJECT_PROPERTIES_COMMAND_ID
    def modal(title):return one(d["handle"] for d in vw.windows(ow.pid) if d["className"]=="#32770" and d["visible"] and d["enabled"] and d["title"]==title)
    def child(d,code,cls):
        value=one(z["handle"] for z in vw.windows(ow.pid,d) if z["className"]==cls and z["id"]==code and z["visible"] and z["enabled"])
        if not value:raise ValueError(f"编辑器子控件 {code}/{cls} 缺失或不唯一")
        return value
    for wid in dict.fromkeys(w for w,k in spec):
        title=activate(ow,h,project,wid)
        def canvas():
            return one(v["handle"] for v in vw.windows(ow.pid,h) if v["className"]=="AfxFrameOrView140u" and v["visible"]
                       and v["title"].strip()==f"{wid} - {title}")
        ow.check(wait(canvas,"未找到当前窗口的画布"))
        # The document title changes before EBPro finishes loading its selectable objects.
        time.sleep(1.2)
        for attempt in range(2):
            ow.check(wait(canvas,"画布已切换"))
            ow.post(h,273,SELECT_ALL_OBJECTS_COMMAND_ID);time.sleep(.5);ow.post(h,273,OBJECT_PROPERTIES_COMMAND_ID)
            sel,settings=wait(lambda:(modal("已选择的元件"),modal("窗口设置")) if
                              (modal("已选择的元件") or modal("窗口设置")) else None,"未打开已选择的元件")
            if sel:break
            ow.post(child(settings,2,"Button"),245)
            wait(lambda:win32gui.IsWindowEnabled(h) and not modal("窗口设置"),"未能取消窗口设置")
            if attempt:raise ValueError(f"窗口 {wid} 没有可选中的元件")
        lb=child(sel,1343,"ListBox");box=ListBoxWrapper(lb)
        inventories[str(wid)]=[s for s in box.item_texts() if OBJECT.fullmatch(s.split("\t",1)[0])]
        selection=[k for w,k in spec if w==wid]
        if endpoint:
            wanted=endpoint[wid] if isinstance(endpoint,dict) else {endpoint}
            selection=[];seen=set()
            for family,addr in sorted(wanted):
                entries=[listed_address(s) for s in inventories[str(wid)] if s.startswith(family+"_")]
                hits=[k for k,a in entries if a==addr]
                if not hits or len(set(hits))!=len(hits) or seen.intersection(hits):raise ValueError("不能唯一枚举同族同读点候选")
                seen.update(hits);selection.extend(hits)
            if len(items)+len(selection)>32:raise ValueError("一次最多读取 32 个源对象属性")
        for k in selection:
            ow.check(lb);entries=box.item_texts()
            idx=one(i for i,s in enumerate(entries) if s.split("\t",1)[0]==k)
            if idx is None:raise ValueError(f"窗口 {wid} 没有唯一对象 {k}")
            box.select(idx)
            if tuple(box.selected_indices())!=(idx,):raise ValueError("原生对象选择异常")
            ow.post(child(sel,3,"Button"),245)
            try:prop=wait(lambda:one(v for v in (modal(t) for t in TITLES) if v),"未打开匹配的多态属性页")
            except TimeoutError as exc:
                titles=[z["title"] for z in vw.windows(ow.pid) if z["visible"] and z["className"]=="#32770"]
                raise ValueError("未识别属性页："+repr(titles)) from exc
            items.append(dict(window=wid,windowTitle=title,objectId=k,editorEntry=entries[idx],**read_fields(ow,prop,k)))
            if edit_fixture is not None:edit_fixture(ow,prop,k)
            ow.post(child(prop,1 if edit_fixture is not None else 2,"Button"),245)
            wait(lambda:modal("已选择的元件")==sel,"取消后未返回对象列表")
        ow.post(child(sel,2,"Button"),245)
        wait(lambda:win32gui.IsWindowEnabled(h) and not modal("已选择的元件"),"对象列表未关闭")


def run(a):
    engine.keys(a,("mode","project","expected_source_sha256","dest","targets"),("editor",))
    return read_settings(a,targets(a["targets"]))


def read_settings(a,spec,endpoint=None):
    source=Path(a["project"]).resolve(strict=True);pin=a["expected_source_sha256"]
    if source.suffix.lower()!=".cmtp" or not isinstance(pin,str) or not re.fullmatch("[0-9a-f]{64}",pin) or vendor.sha256(source)!=pin:
        raise ValueError("需要指纹匹配的 CMTP 源工程")
    exe=vendor.discover("EasyBuilder Pro.exe",a.get("editor"));folder=vendor.new_destination(a["dest"],source,exe)
    result=dict(schema="word-state-settings/1",ok=False,sourceSha256=pin,items=[],windowInventory={},guiUsed=True,ocrUsed=False,saveRequested=False,
                manual=MANUAL+"#page=32",nativeWriter=False)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        proj=Path(tmp)/"Inspect.cmtp";shutil.copyfile(source,proj);ow=None;h=None
        try:
            if vendor.sha256(proj)!=pin:raise ValueError("启动时副本与要求的源指纹不同")
            ow=vw.OwnedProcess(exe,[proj]);h,_=vw.wait_editor(ow,proj)
            collect(ow,h,proj,spec,result["items"],result["windowInventory"],endpoint)
            result["ok"]=True
        except Exception as exc:
            result["error"]=f"{type(exc).__name__}: {exc}"
        finally:
            if ow:ow.close(h)
        result["inputsUnchanged"]=vendor.sha256(proj)==vendor.sha256(source)==pin
        result["ok"] &= result["inputsUnchanged"]
    return vendor.receipt(folder,"word-state-settings",result)
