# Source: pcyamzguy12138/weintek-hmi-mcp
"""Verify selected artifact/observation records without upgrading hashes to origin.

Observation v1 requires source/copy before+after hashes, export path/hash/bytes,
producer path/hash, process PID/start/stop/command, ordered open/export/close
steps and hashed export-dialog/export-result/window-record artifacts. A window
record is JSON {pid,kind,title}. PNG roles must contain actual PNG headers.
These corroborate recorded facts; they do not authenticate who made the log.
"""
import math
from pathlib import Path
import struct
import zlib

if __package__:
    from .export_lineage import file,sha,document,stable,module
else:
    from export_lineage import file,sha,document,stable,module


def time_value(v):
    return type(v) in (int,float) and math.isfinite(v)


def png(path):
    raw=file(path).read_bytes()
    if raw[:8]!=b"\x89PNG\r\n\x1a\n":raise ValueError("Expected a PNG capture")
    at=8;types=[]
    while at<len(raw):
        if at+12>len(raw):raise ValueError("Truncated PNG capture")
        n=struct.unpack_from(">I",raw,at)[0];tag=raw[at+4:at+8];end=at+12+n
        if end>len(raw) or n>32*1024**2:raise ValueError("PNG capture chunk bounds")
        if zlib.crc32(raw[at+4:at+8+n])&0xffffffff!=struct.unpack_from(">I",raw,at+8+n)[0]:raise ValueError("PNG capture checksum differs")
        if not types:
            if tag!=b"IHDR" or n!=13:raise ValueError("PNG capture has no IHDR")
            w,h=struct.unpack_from(">II",raw,at+8)
            if not w or not h or w*h>16000000:raise ValueError("PNG capture dimensions exceed limits")
        types.append(tag);at=end
        if len(types)>10000:raise ValueError("PNG capture chunk count")
    if not types or types[-1]!=b"IEND" or b"IDAT" not in types:raise ValueError("PNG capture is incomplete")


def check(kind,project,export,receipt=None,trusted=None,_depth=0):
    if _depth>3:raise ValueError("Receipt chain too deep")
    project,export=file(project),file(export)
    source_hash,export_hash=sha(project),sha(export)
    proofs={str(project):source_hash,str(export):export_hash}
    base=dict(ok=True,kind=kind,sourceSha256=source_hash,exportSha256=export_hash,
              officialProductionVerified=False,producerIdentityAuthenticated=False,
              processFactsLiveVerified=False,recordAuthenticityVerified=False)
    if receipt is None:
        if trusted is not None:raise ValueError("Producer pin requires an actual observation receipt")
        return dict(base,grade="unbound-file",files=proofs)
    rp=file(receipt);proofs[str(rp)]=sha(rp);doc=document(rp)
    if doc.get("schema")=="weintek-export-lineage-record/1":
        original=doc.get("originalReceipt",{})
        if doc.get("sourceSha256")!=source_hash or doc.get("exportSha256")!=export_hash:raise ValueError("Normalized lineage belongs to different bytes")
        if not original or sha(original["path"])!=original["sha256"]:raise ValueError("Original observation record changed or is missing")
        result=check(kind,project,export,original["path"],trusted,_depth+1)
        result["files"].update(proofs);stable(result["files"]);return result
    original=dict(path=str(rp),sha256=sha(rp))
    if doc.get("schema")=="weintek-field-pair/1":
        if trusted is not None:raise ValueError("Ordinary pair receipt contains no producer to pin")
        report=module("field_exports").pairing(export,rp,project)
        return dict(base,grade="hash-bound-claim",files=report["files"],originalReceipt=original,
                    observationRecordVerified=False)
    if doc.get("schema")=="weintek-editor-export-observation/1":
        if doc.get("kind")!=kind:raise ValueError("Observation export kind differs")
        for role,selected in (("source",project),("copy",None),("export",export),("producer",None)):
            record=doc.get(role)
            if not isinstance(record,dict):raise ValueError("Missing observation role: "+role)
            p=file(record["path"]);got=sha(p)
            if selected is not None and not p.samefile(selected):raise ValueError("Observation points to a different "+role)
            expected=record.get("sha256") if role in ("export","producer") else record.get("sha256Before")
            if got!=expected or role in ("source","copy") and record.get("sha256After")!=got:raise ValueError("Stale/changed observation role: "+role)
            if role=="copy" and got!=source_hash:raise ValueError("Editor copy differs from selected source")
            if role=="copy" and p.samefile(project):raise ValueError("Disposable editor copy must be independent of source")
            if role=="export" and record.get("bytes")!=p.stat().st_size:raise ValueError("Export byte count differs")
            proofs[str(p)]=got
        proc=doc.get("process",{});pid,start,stop=(proc.get(k) for k in ("pid","started","stopped"))
        if type(pid) is not int or pid<=0 or not time_value(start) or not time_value(stop) or stop<=start:raise ValueError("Invalid recorded producer process identity/times")
        cmd=proc.get("command",[])
        if not isinstance(cmd,list) or len(cmd)!=2 or not file(cmd[0]).samefile(file(doc["producer"]["path"])) or not file(cmd[1]).samefile(file(doc["copy"]["path"])):
            raise ValueError("Producer command does not open the bound disposable copy")
        steps=doc.get("steps",[])
        if [s.get("action") for s in steps]!=["open-copy","export","close-without-save"]:raise ValueError("Incomplete observed export sequence")
        last=start
        for s in steps:
            if s.get("pid")!=pid or not time_value(s.get("at")) or not last<=s["at"]<=stop:raise ValueError("Mixed-process or unordered export sequence")
            last=s["at"]
        opened,exported,closed=[s["at"] for s in steps]
        captures=doc.get("artifacts",[]);roles=set()
        if not isinstance(captures,list) or len(captures)>32:raise ValueError("Bounded artifact list required")
        for a in captures:
            p=file(a["path"])
            if sha(p)!=a["sha256"]:raise ValueError("Observation artifact changed")
            if a.get("pid")!=pid or not time_value(a.get("at")) or not start<=a["at"]<=stop:raise ValueError("Observation artifact is not tied to this process/time")
            role=a.get("role");roles.add(role);proofs[str(p)]=sha(p)
            if not opened<=a["at"]<=closed:raise ValueError("Artifact is outside the open-copy/close sequence")
            if role=="export-dialog" and a["at"]>exported:raise ValueError("Export dialog capture follows recorded export")
            if role=="export-result" and a["at"]<exported:raise ValueError("Export result capture predates recorded export")
            if role in ("export-dialog","export-result"):
                png(p)
            elif role=="window-record":
                w=document(p)
                if w.get("pid")!=pid or w.get("kind")!=kind or not isinstance(w.get("title"),str) or not w["title"]:raise ValueError("Dialog record differs from process/kind")
            else:raise ValueError("Unknown observation artifact role")
        if not {"export-dialog","export-result","window-record"}<=roles:raise ValueError("Missing corroborating export capture/window record")
        pinned=trusted is not None
        if pinned and sha(doc["producer"]["path"])!=trusted.lower():raise ValueError("Producer differs from caller pin")
        stable(proofs)
        return dict(base,grade="corroborated-editor-record" if pinned else "corroborated-unpinned-process-record",files=proofs,
                    originalReceipt=original,observationRecordVerified=True,producerCheckedAgainstCallerPin=pinned,
                    process=dict(pid=pid,started=start,stopped=stop),exportedAt=exported,
                    producerSha256=sha(doc["producer"]["path"]),
                    note="Recorded command/copy/export/captures are internally consistent. Neither a signer nor official production is authenticated.")
    # Older observation jobs are useful, but lack the complete producer/capture
    # chain. Preserve that narrower grade rather than copying their ok flag.
    if doc.get("ok") is not True:raise ValueError("Unsupported or failed export receipt")
    exported=None;copy_path=None
    if "nativeExport" in doc:
        if doc.get("sourceSha256")!=source_hash or doc.get("unchanged") is not True or not file(doc["source"]).samefile(project):raise ValueError("Legacy sampling source differs")
        exported=doc["nativeExport"]
        copy_path=doc.get("project_copy")
    elif "features" in doc:
        if any(doc.get(k) is not True for k in ("source_unchanged","copy_unchanged")) or any(doc.get(k)!=source_hash for k in ("source_sha256_before","source_sha256_after","copy_sha256_before","copy_sha256_after")):
            raise ValueError("Legacy source/copy guards differ")
        exported=doc["features"].get("event_log" if kind=="alarms" else "data_sampling",{}).get("nativeExport")
        copy_path=doc.get("project_copy")
    elif "csv_path" in doc and kind=="tags":
        if any(doc.get(k) is not True for k in ("source_unchanged","copy_unchanged")) or any(doc.get(k)!=source_hash for k in ("source_sha256_before","source_sha256_after","copy_sha256_before","copy_sha256_after")):
            raise ValueError("Legacy tag source/copy guards differ")
        exported=dict(path=doc["csv_path"],sha256=doc["csv_sha256"])
        if not file(doc["source_project"]).samefile(project):raise ValueError("Legacy tag source path differs")
    if not exported or not file(exported["path"]).samefile(export) or exported.get("sha256")!=export_hash:raise ValueError("Legacy export does not match selected bytes")
    if "bytes" in exported and exported["bytes"]!=export.stat().st_size:raise ValueError("Legacy export byte count differs")
    if copy_path:
        cp=file(copy_path)
        if sha(cp)!=source_hash:raise ValueError("Legacy copy changed")
        proofs[str(cp)]=sha(cp)
    if trusted is not None:raise ValueError("Legacy receipt lacks a producer identity to pin")
    stable(proofs)
    return dict(base,grade="legacy-export-record-hash-bound",files=proofs,originalReceipt=original,
                observationRecordVerified=False,missingEvidence=["complete producer process and screenshot chain"])
