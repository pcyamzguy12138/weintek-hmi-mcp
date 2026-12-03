# Source: pcyamzguy12138/weintek-hmi-mcp
"""Measure committed private -fs SQLite sample timestamps, not screenshot timing."""
from contextlib import closing
import json
import math
from pathlib import Path
import re
import sqlite3
import statistics
import time

if __package__:
    from . import vendor, runtime_records as rr, runtime_sampling
    from .interaction import Session, decoded, navigate
else:
    import vendor, runtime_records as rr, runtime_sampling
    from interaction import Session, decoded, navigate


def timing(rows, period, channels):
    """Retain the established minimum sample count and jitter acceptance bands."""
    if not 13<=len(rows)<=1024:raise ValueError("Need 13..1024 adjacent actual sample rows")
    for row in rows:
        if (len(row)!=channels+2 or type(row[0]) is not int or
                any(type(v) not in (int,float) or not math.isfinite(v) for v in row[1:])):
            raise ValueError("Invalid actual timestamp/channel row")
    deltas=[]
    for a,b in zip(rows,rows[1:]):
        if b[0]!=a[0]+1 or b[1]<=a[1]:raise ValueError("Sample indexes/timestamps are not adjacent and increasing")
        deltas.append((b[1]-a[1])*1000)
    median,mean=statistics.median(deltas),statistics.mean(deltas)
    inside=sum(abs(v-period)<=max(40,.35*period) for v in deltas)
    return dict(ok=abs(median-period)<=max(15,.10*period) and abs(mean-period)<=max(15,.10*period) and inside>=.90*len(deltas),
                expectedMs=period,rows=len(rows),medianMs=median,meanMs=mean,minMs=min(deltas),maxMs=max(deltas),
                intervals=len(deltas),withinJitterBand=inside,distinctPerChannel=[len({r[i+2] for r in rows}) for i in range(channels)])


def _group(path,digest,name):
    data,meta=rr.archive(path)
    if meta["runtimeSha256"].lower()!=digest.lower():raise ValueError("Sampling runtime pin differs")
    try:devs,_=rr.devices(data)
    except ValueError:
        # Same narrow local-only directory variant used by interaction.decoded.
        decoded(path,digest)
        if data[32:40]!=b"DT\x01\0DE\xff\0":raise
        devs=[dict(slot=0,name="Local HMI",station=0)]
    try:groups=runtime_sampling.decode(data,devs)
    except ValueError:
        # Recipe/alarm-free official packages omit DATA_LOG and put the one
        # DL directly before WI. Do not invent its history filename: observe
        # the actual datalog database and validate its channel schema instead.
        if b"DATA_LOG" in data:raise
        at=rr.unique(data,runtime_sampling.COMMENT)
        names=at+len(runtime_sampling.COMMENT)
        if rr.number(data,at-2)!=len(runtime_sampling.COMMENT) or rr.number(data,names+4,"I")!=0 or rr.number(data,names+8,"I")!=1:
            raise ValueError("Only one recipe-free sampling group is qualified")
        if rr.number(data,names+12)!=0:raise ValueError("Unknown sampling name ID")
        actual_name,_=rr.text(data,names+14)
        marker=b"DL\x6e\0\0\0\0";pos=rr.unique(data,marker)
        row=rr.block(data,pos,112);period=rr.number(row,74,"I")
        if (data[pos-19:pos-17]!=b"ES" or rr.number(data,pos-17)!=17 or
                row[82:85]!=b"\x02\x01\0" or row[94:]!=runtime_sampling.CHANNEL or
                data[pos+112:pos+114]!=b"WI" or period not in {*range(100,1000,100),*range(1000,10000,1000)}):
            raise ValueError("Unsupported recipe-free DL record framing")
        groups=[dict(name=actual_name,**rr.binding(row,7,devs),periodMs=period,
                     dataType="UINT16",channelCount=1,recordOffset=pos,recordBytes=112,
                     historyFile=None,historyEvidence="must observe actual private datalog file")]
    matches=[g for g in groups if g["name"]==name]
    if len(matches)!=1 or matches[0]["device"]!="Local HMI" or matches[0]["area"]!="LW":
        raise ValueError("Sampling target must be one actual direct Local HMI UINT16 group")
    return matches[0]


def _one(path,digest,config,folder,executable,route):
    group=_group(path,digest,config["name"])
    period=config["expected_period_ms"]
    if type(period) is not int or group["periodMs"]!=period:raise ValueError("Expected period differs from actual CXOB")
    channels=config["channels"]
    if not isinstance(channels,list) or len(channels)!=1 or not all(isinstance(c,str) and c for c in channels):
        raise ValueError("Public native sampling requires one explicit expected channel label")
    stem=group["historyFile"]
    if stem is not None and not re.fullmatch(r"[A-Za-z0-9_ -]{1,80}",stem):raise ValueError("Unsupported history database name")
    folder.mkdir(parents=True,exist_ok=False)
    result=dict(ok=False,runtime=str(path),runtimeSha256=digest,actualGroup=group)
    session=Session(path,digest,folder,executable,foreground=False)
    try:
        windows,_=decoded(path,digest)
        with session:
            result["route"]=navigate(session,windows,route)
            result["screen"]=session.snap("sampling-screen")
            datalog=session.root/"HMI_memory"/"datalog"
            timeout=config.get("timeout_seconds",120)
            if type(timeout) not in (int,float) or not 20<=timeout<=300:raise ValueError("timeout_seconds must be 20..300")
            until=time.monotonic()+timeout
            destination=folder/"observed.db"
            while time.monotonic()<until:
                session.owned.check(session.main)
                candidates=[datalog/(stem+".db")] if stem is not None else list(datalog.glob("*.db"))
                if len(candidates)>1:raise ValueError("Actual recipe-free sampling database is ambiguous")
                database=candidates[0] if candidates else None
                if database is not None and database.is_file():
                    try:
                        with closing(sqlite3.connect(database.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
                            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                            if {"data","data_format"}<=tables and db.execute("SELECT count(*) FROM data").fetchone()[0]>=13:
                                with closing(sqlite3.connect(destination)) as output:db.backup(output)
                                break
                    except sqlite3.OperationalError:pass
                time.sleep(.5)
            else:raise TimeoutError("Private sampling cache did not commit at least 13 real timestamp rows")
            with closing(sqlite3.connect(destination.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                fmt=list(db.execute("SELECT data_format_index,comment,data_type,size FROM data_format ORDER BY data_format_index"))
                if [(r[0],r[1]) for r in fmt]!=list(enumerate(channels)) or [r[2:] for r in fmt]!=[("UINT16",1)]:
                    raise ValueError("Actual database channel labels/types differ from the requested single UINT16 channel")
                columns=[r[1] for r in db.execute("PRAGMA table_info(data)")]
                if columns!=["data_index","time@timestamp","data_format_0"]:raise ValueError("Unknown sample table layout")
                values=db.execute("SELECT * FROM data ORDER BY data_index LIMIT 1024").fetchall()
            measurement=timing(values,period,1)
            result.update(measurement,database=str(destination),databaseSha256=vendor.sha256(destination),
                          actualHistoryFile=database.name,channelFormat=fmt,actualRows=values)
    except Exception as exc:result.update(ok=False,error=f"{type(exc).__name__}: {exc}")
    result["session"]=session.report
    if not session.report.get("runtimeUnchanged"):result["ok"]=False
    return result


def run(args):
    config=args.get("sampling")
    if not isinstance(config,dict) or not {"name","expected_period_ms","channels"}<=set(config) or set(config)-{
        "name","expected_period_ms","channels","timeout_seconds","reference"}:
        raise ValueError("sampling requires name, expected_period_ms, channels; optional timeout_seconds/reference")
    path=Path(args["runtime"]).resolve(strict=True)
    executable=vendor.discover("cMTViewer.exe",args.get("executable_path"))
    _group(path,args["expected_runtime_sha256"],config["name"])
    folder=vendor.new_destination(args["dest"],path,executable)
    jobs=[]
    reference=config.get("reference")
    if reference is not None:
        if not isinstance(reference,dict) or set(reference)!={"runtime","sha256","expected_period_ms"}:
            raise ValueError("reference requires runtime, sha256 and expected_period_ms")
        if reference["expected_period_ms"]==config["expected_period_ms"]:raise ValueError("Two-run period measurement requires two different requested periods")
        jobs.append(("reference",Path(reference["runtime"]).resolve(strict=True),reference["sha256"],
                     dict(config,expected_period_ms=reference["expected_period_ms"])))
    jobs.append(("candidate",path,args["expected_runtime_sha256"],config))
    observations=[]
    for name,pin,digest,settings in jobs:
        observation=_one(pin,digest,settings,folder/name,executable,args.get("route",[]))
        observations.append(observation)
        if not observation["ok"]:break
    result=dict(ok=len(observations)==len(jobs) and all(o["ok"] for o in observations),operation="sampling",
                measurements=observations,twoIndependentRunsVerified=len(observations)==2 and all(o["ok"] for o in observations),
                evidence="private -fs committed SQLite time@timestamp rows",physicalStorageVerified=False,
                fieldVerified=False,deviceActions=False)
    return vendor.receipt(folder,"interaction",result)
