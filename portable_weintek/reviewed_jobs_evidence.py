# Source: pcyamzguy12138/weintek-hmi-mcp
"""Pinned existing official-property receipts and unique compile-pair discovery."""
import json
from pathlib import Path
import re
import struct

if __package__:
    from . import engine,file_audit_core as files,handoff,native,source_view,project_ops
else:
    import engine,file_audit_core as files,handoff,native,source_view,project_ops


def document(path):
    path=Path(path).absolute();raw=files.read_bytes(path,files.MAX_TEXT_FILE)
    value=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(value,dict):raise ValueError("Receipt must be a JSON object")
    return value,native.digest(raw)


def source(args,prefix=""):
    path=Path(args[prefix+"project"]).absolute();pin=files.sha(path)
    if pin!=args[prefix+"expected_sha256"]:raise ValueError("Source SHA256 differs")
    index=Path(args.get(prefix+"index") or path.with_name("layout-index.json"))
    index_pin=files.sha(index)
    view,spans,raw,_=source_view.records(path,index)
    if view["sourceSha256"]!=pin:raise ValueError("Source adapter pin differs")
    _,body=native.decode(raw)
    for page in view["pages"]:
        for obj in page["objects"]:
            at,size=spans[page["title"],obj["key"]];record=body[at:at+size];typ=record[2]
            caption=13 if typ==23 else 23 if typ in (29,30) else 12
            object_prefix={21:"TX",23:"BL",25:"SB",29:"NE",30:"ND",33:"FK"}.get(typ)
            if object_prefix:
                offset=native.fields(record)[caption][0]-93
                obj["nativeObjectId"]=object_prefix+"_"+str(struct.unpack_from("<I",record,offset)[0])
    if files.sha(path)!=pin or files.sha(index)!=index_pin:raise ValueError("Source/index changed while locating reviewed targets")
    view["indexSha256"]=index_pin
    return path.resolve(),index.resolve(),view


def pairs(project,pin,root=None):
    if files.sha(Path(project))!=pin:raise ValueError("Source pin differs before compile search")
    if root is None:return dict(status="not-provided",verified=False,matches=[],rejected=[])
    root=Path(root).resolve(strict=True);paths,issues=files.inventory_files(root)
    if not root.is_dir():raise ValueError("Compile-pair search requires an explicit directory")
    byparent={}
    for path in paths:
        if path.suffix.lower() in (".cmtp",".cxob"):byparent.setdefault(path.parent,[]).append(path)
    hashes={};found={};rejected=[]
    def digest(path):
        if path not in hashes:hashes[path]=files.sha(path)
        return hashes[path]
    for receipt in paths:
        if receipt.suffix.lower()!=".json":continue
        try:r,rpin=document(receipt)
        except (ValueError,OSError,UnicodeError):continue
        if r.get("sourceSha256")!=pin:continue
        local=byparent.get(receipt.parent,[])
        sources=[p for p in local if p.suffix.lower()==".cmtp" and digest(p)==pin]
        runtimes=[p for p in local if p.suffix.lower()==".cxob" and digest(p)==r.get("runtimeSha256")]
        if not sources or not runtimes:
            rejected.append(dict(receipt=str(receipt),reason="matching adjacent source/runtime files are absent"));continue
        for src in sources:
            for rt in runtimes:
                if src.stem!=rt.stem:continue
                try:proof=handoff.compile_pair(src,rt,receipt)
                except (ValueError,OSError) as exc:
                    rejected.append(dict(receipt=str(receipt),reason=str(exc)));continue
                key=(str(src.resolve()),str(rt.resolve()))
                item=found.setdefault(key,dict(project=key[0],runtime=key[1],**proof,receipts=[]))
                item["receipts"].append(dict(path=str(receipt.resolve()),sha256=rpin))
    matches=list(found.values());status="unique" if len(matches)==1 and not issues else "ambiguous" if len(matches)>1 else "missing"
    for match in matches:
        if files.sha(Path(match["project"]))!=pin or files.sha(Path(match["runtime"]))!=match["runtimeSha256"]:
            raise ValueError("Compile-pair files changed during discovery")
        if any(files.sha(Path(r["path"]))!=r["sha256"] for r in match["receipts"]):raise ValueError("Compile receipt changed during discovery")
    if issues:status="incomplete-search"
    return dict(status=status,verified=status=="unique",matches=matches,rejected=rejected,scanIssues=issues,
                scope="successful local receipt contract and actual file hashes; not vendor-signature authentication")


def targets(view,items):
    if not isinstance(items,list) or not 1<=len(items)<=128:raise ValueError("Need 1..128 explicit property targets")
    rows=[];seen=set()
    for target in items:
        engine.keys(target,("window","page","object_id"),("control","kind","input_enabled","target_window","property_expectations","tab"))
        if type(target["window"]) is not int or not isinstance(target["object_id"],str) or not re.fullmatch(r"[A-Z]+_[0-9]+",target["object_id"]):raise ValueError("Invalid property target")
        key=(target["window"],target["object_id"])
        if key in seen:raise ValueError("Duplicate property target")
        if "input_enabled" in target and type(target["input_enabled"]) is not bool:raise ValueError("input_enabled must be boolean")
        if "target_window" in target and type(target["target_window"]) is not int:raise ValueError("target_window must be integer")
        if "property_expectations" in target and not isinstance(target["property_expectations"],dict):raise ValueError("property_expectations must be an object")
        seen.add(key)
        page=[p for p in view["pages"] if p["id"]==target["window"] and p["title"]==target["page"]]
        if len(page)!=1:raise ValueError("Property window ID/title does not identify the source page")
        obj=None
        if "control" in target:
            objects=[o for o in page[0]["objects"] if o["key"]==target["control"]]
            if len(objects)!=1:raise ValueError("Property semantic control does not identify one source object")
            obj=objects[0]
            if obj.get("nativeObjectId") and obj["nativeObjectId"]!=target["object_id"]:raise ValueError("Official target ID differs from the indexed native record ID")
            if "kind" in target and obj["kind"]!=target["kind"]:raise ValueError("Property target kind differs from source")
            if "input_enabled" in target and (obj["kind"]=="数值输入") is not target["input_enabled"]:raise ValueError("Numeric input expectation differs from source kind")
            if "target_window" in target and obj.get("target")!=target["target_window"]:raise ValueError("Navigation target differs from source")
        rows.append(dict(spec=target,native=obj))
    return rows


def property_receipt(project,pin,target,receipt):
    engine.keys(receipt,("path","sha256"))
    path=Path(receipt["path"]).resolve(strict=True);r,rpin=document(path)
    if rpin!=receipt["sha256"]:raise ValueError("Property receipt SHA256 differs")
    outer=r
    if "nativeResult" in r:
        if r.get("ok") is not True or r.get("sourceSha256")!=pin or r.get("sourceUnchanged") is not True:
            raise ValueError("Public editor receipt does not match the source")
        r=r["nativeResult"]
    required=("source_sha256_before","source_sha256_after","copy_sha256_before","copy_sha256_after")
    if not all(r.get(k)==pin for k in required) or not all(r.get(k) is True for k in ("ok","source_unchanged","copy_unchanged")):
        raise ValueError("Official properties did not inspect an unchanged byte-identical source copy")
    copy=Path(r["project_copy"])
    # Copied evidence bundles may move. Resolve only an adjacent byte-pinned
    # project, never attach to or infer a project from an arbitrary window.
    adjacent=path.parent/copy.name
    if not adjacent.is_file() or files.sha(adjacent)!=pin:raise ValueError("Property job copy is missing or changed")
    spec=target["spec"];activation=r.get("window_activation",{});title=activation.get("title")
    expected=f'{spec["window"]} - {spec["page"]}'
    if (r.get("requested_window_id")!=spec["window"] or activation.get("window_id")!=spec["window"]
            or title not in (expected,expected+" [全部]") or activation.get("view",{}).get("title")!=title
            or r.get("requested_object_id")!=spec["object_id"]):raise ValueError("Official property window/target identity differs")
    selected=r.get("selected_object",{});rows=r.get("object_ids",[]);index=selected.get("index");text=selected.get("id","")
    if (type(index) is not int or not 0<=index<len(rows) or rows[index]!=text or rows.count(text)!=1
            or text.split(":",1)[0].strip()!=spec["object_id"]):raise ValueError("Official object-list selection is not unique/exact")
    values=r.get("property_control_values",{});observed={};missing=[]
    if target["native"] and not target["native"].get("nativeObjectId"):
        missing.append("mapping this semantic source object to an official object-ID prefix is not qualified")
    numeric=spec.get("kind") in ("数值输入","数显") or spec["object_id"].startswith(("NE_","ND_"))
    if numeric:
        enabled=values.get("1206",{});device=values.get("1646",{});separate=values.get("1205",{})
        if r.get("property_dialog",{}).get("title")!="数值的属性":raise ValueError("Expected actual numeric property dialog")
        if enabled.get("kind")!="button" or enabled.get("text")!="启用输入功能" or type(enabled.get("check_state")) is not int or enabled["check_state"] not in (0,1):
            missing.append("numeric input-enable field is not qualified")
        else:
            writable=enabled["check_state"]==1;observed["inputEnabled"]=writable
            expected_input=spec.get("input_enabled",spec["object_id"].startswith("NE_"))
            if writable is not expected_input:raise ValueError("Official numeric input-enabled state differs")
            if writable and (separate.get("text")!="读取/写入使用不同的地址" or separate.get("check_state")!=0):
                missing.append("numeric common read/write address not proven")
        if device.get("kind")=="combobox" and type(device.get("selected_index")) is int and device["selected_index"]>=0 and device.get("selected_text"):
            observed["device"]=device["selected_text"]
            if target["native"] and target["native"].get("device")!=observed["device"]:raise ValueError("Official numeric device differs from source")
        else:missing.append("numeric device field absent")
        if target["native"] and "address" in target["native"]:
            address=re.fullmatch(r"(LB|LW|[0134]x)-([0-9]+)",text.split(":",1)[1].strip()) if ":" in text else None
            if address:
                if (address[1],int(address[2]))!=(target["native"]["area"],target["native"]["address"]):raise ValueError("Official numeric selected address differs from native source")
                observed["area"],observed["address"]=address[1],int(address[2])
            else:missing.append("numeric selected-address notation is not qualified")
    for control_id,expected_value in spec.get("property_expectations",{}).items():
        if not isinstance(expected_value,dict) or set(expected_value)-{"text","selected_text","check_state","kind"}:
            raise ValueError("Property expectations must name explicit captured value fields")
        if not expected_value or any(values.get(control_id,{}).get(k)!=v for k,v in expected_value.items()):
            raise ValueError("Explicit official property value differs: "+control_id)
    if "target_window" in spec:missing.append("navigation target is native-source verified only; no universal official-dialog field is assumed")
    if files.sha(path)!=rpin or files.sha(Path(project))!=pin or files.sha(adjacent)!=pin:raise ValueError("Property inputs changed while reading")
    return dict(verified=True,window=spec["window"],page=spec["page"],objectId=spec["object_id"],
                receipt=str(path),receiptSha256=rpin,copySha256=pin,selectedEntry=text,observed=observed,
                native=target["native"],unproven=missing,fullyProven=not missing,receiptAuthenticity="validated local receipt contract, not a vendor digital signature")


def properties(project,pin,view,items,receipts):
    requested=targets(view,items);receipts=receipts or []
    if len(receipts)>len(requested):raise ValueError("More property receipts than explicit targets")
    results=[]
    for i,target in enumerate(requested):
        if i>=len(receipts):results.append(dict(verified=False,spec=target["spec"],reason="no official property receipt supplied"))
        else:results.append(property_receipt(project,pin,target,receipts[i]))
    return dict(allTargetsVerified=all(r["verified"] for r in results),fullyProven=all(r.get("fullyProven",False) for r in results),results=results)


def difference(before,after,before_index=None,after_index=None):
    args=dict(before=str(before),after=str(after),limit=1000)
    if before_index:args["before_index"]=str(before_index)
    if after_index:args["after_index"]=str(after_index)
    report=project_ops.compare(args);offset=report.get("nextOffset")
    while offset is not None:
        more=project_ops.compare(dict(args,offset=offset))
        if any(more[k]!=report[k] for k in ("beforeSha256","afterSha256","semanticChangeCount")):raise ValueError("Sources changed during difference collection")
        report["items"].extend(more["items"]);offset=more.get("nextOffset")
    report["nextOffset"]=None
    return report
