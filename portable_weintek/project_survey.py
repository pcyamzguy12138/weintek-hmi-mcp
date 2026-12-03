# Source: pcyamzguy12138/weintek-hmi-mcp
"""Inventory ordinary project corpora and runtime archives without starting vendor applications."""
from collections import Counter
import json
from pathlib import Path
import re
import struct
import tarfile
from tempfile import TemporaryDirectory

if __package__:from . import engine,file_audit_core as core,file_audit_tables,native,vendor_offline
else:import engine,file_audit_core as core,file_audit_tables,native,vendor_offline

def parsed(b):
    head,data=native.decode(b)
    if native.encode(head,data)!=b:raise ValueError("ordinary container did not round-trip byte-for-byte")
    return head,data

def facts(b,head,data):
    # This is a catalog of byte-level evidence, not a parsed object count.
    classes=Counter(m[1].decode("ascii") for m in re.finditer(rb"\xff\xff.\x00.\x00(C[A-Za-z_][A-Za-z0-9_]{2,64})",data))
    return dict(sourceSha256=native.digest(b),payloadSha256=native.digest(data),headerBytes=len(head),
                bytes=len(b),payloadBytes=len(data),version=core.version(b),byteExactRoundTrip=True,
                assetSignatures={k:data.count(s) for k,s in (("PNG",b"\x89PNG\r\n\x1a\n"),("JPEG",b"\xff\xd8\xff"),("RIFF",b"RIFF"))},
                classNameCandidates=dict(sorted(classes.items())),nativeObjectCoverage="not inferred from signatures")

def corpus(root,limit):
    files,issues=core.inventory_files(root);cache={};rows=[];hist=Counter()
    for p in files:
        if p.suffix.lower() not in (".cmtp",".emtp"):continue
        record=dict(file=core.relative(p,root))
        try:
            raw=core.read_bytes(p);pin=native.digest(raw)
            if pin not in cache:
                try:
                    head,data=parsed(raw);result=dict(status="roundtrip",**facts(raw,head,data))
                except (ValueError,IndexError,struct.error,UnicodeError) as exc:result=dict(status="unsupported",sourceSha256=pin,reason=str(exc))
                cache[pin]=(record["file"],result)
            first,result=cache[pin];record.update(result)
            if first!=record["file"]:record["duplicateOf"]=first
        except (OSError,ValueError) as exc:record.update(status="unreadable",reason=str(exc))
        hist[record["status"]]+=1;rows.append(record)
    return dict(ok=bool(rows) and not issues and set(hist)=={"roundtrip"},files=len(rows),distinctContents=len(cache),
                counts=dict(hist),items=rows[:limit],omitted=max(0,len(rows)-limit),skipped=issues,
                scope="ordinary supported containers; unknown/protected formats not converted")

def diff(a,b,limit):
    _,x=parsed(core.read_bytes(a));_,y=parsed(core.read_bytes(b))
    n=min(len(x),len(y));start=0;tail=0
    while start<n and x[start]==y[start]:start+=1
    while tail<n-start and x[len(x)-1-tail]==y[len(y)-1-tail]:tail+=1
    import itertools
    spans=[];total=0;different=0
    def offsets():
        for i in range(start,n):
            if x[i]!=y[i]:yield i
        yield from range(n,max(len(x),len(y)))
    for _,g in itertools.groupby(enumerate(offsets()),lambda k:k[1]-k[0]):
        first=last=next(g)[1]
        for _,last in g:pass
        total+=1;different+=last-first+1
        if len(spans)<limit:spans.append(dict(start=first,endExclusive=last+1,before=x[first:min(last+1,first+24)].hex(),after=y[first:min(last+1,first+24)].hex()))
    return dict(beforePayloadSha256=native.digest(x),afterPayloadSha256=native.digest(y),same=x==y,commonPrefix=start,commonSuffix=tail,
                beforeBytes=len(x),afterBytes=len(y),differentBytesAtSameOffsets=different,totalRanges=total,ranges=spans)

def run(a):
    mode=a.get("mode");optional={"corpus":("limit",),"structure":(),"payload_diff":("other","limit"),"unpack":("dest",),"analyze":("dest","limit")}
    if mode not in optional:raise ValueError("mode: corpus/structure/payload_diff/unpack/analyze")
    engine.keys(a,("mode","path"),optional[mode]);root=Path(a["path"]).resolve(strict=True)
    limit=a.get("limit",100)
    if type(limit)!=int or not 1<=limit<=1000:raise ValueError("limit: 1..1000")
    if mode=="structure":
        raw=core.read_bytes(root);return facts(raw,*parsed(raw))
    if mode=="payload_diff":return diff(root,Path(a["other"]).resolve(strict=True),limit)
    if mode=="corpus":return corpus(root,limit)
    out=Path(a["dest"]).resolve()
    if out.exists() or root.is_dir() and out.is_relative_to(root):raise ValueError("输出须为新目录，且不得位于输入目录中")
    if mode=="unpack" and (not root.is_file() or root.suffix.lower()!=".cxob"):raise ValueError("请指定 CXOB")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        dest=Path(tmp)/"report";dest.mkdir()
        if mode=="unpack":
            member,_=vendor_offline.unpack(root,dest/"payload",viewer_drivers=False)
            result=dict(runtimeSha256=core.sha(root),project=member.relative_to(dest).as_posix(),projectSha256=core.sha(member),executed=False)
        else:
            if not root.is_dir():raise ValueError("analyze 需要工程目录")
            files,_=core.inventory_files(root)
            result=dict(inventory=core.scan(root,limit),sourceCorpus=corpus(root,limit),tables=file_audit_tables.tables(root,limit),runtimes=[])
            for p in (f for f in files if f.suffix.lower()==".cxob"):
                row=dict(file=core.relative(p,root),sha256=core.sha(p))
                # Analyze each runtime separately; extracted driver files are never executed.
                with TemporaryDirectory(dir=tmp) as scratch:
                    d=Path(scratch)
                    try:
                        member,_=vendor_offline.unpack(p,d,viewer_drivers=False)
                        row.update(status="unpacked",projectBytes=member.stat().st_size,projectSha256=core.sha(member),texts=core.tree(d,limit),tables=file_audit_tables.tables(d,limit))
                    except (ValueError,OSError,EOFError,tarfile.TarError) as exc:row.update(status="unsupported",reason=str(exc))
                result["runtimes"].append(row)
        (dest/"survey.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        dest.rename(out)
    return dict(mode=mode,dest=str(out),report=str(out/"survey.json"),deviceActions=False,**({"project":str(out/result["project"])} if mode=="unpack" else {"runtimes":len(result["runtimes"])}))
