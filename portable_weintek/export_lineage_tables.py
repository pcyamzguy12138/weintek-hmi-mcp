# Source: pcyamzguy12138/weintek-hmi-mcp
"""Bounded actual-cell parsers; positional maps are profile-qualified, not guessed."""
from decimal import Decimal, InvalidOperation
import csv
import hashlib
import io
import json

if __package__:
    from .export_lineage import module,file
else:
    from export_lineage import module,file

V4_HEADER_SHA="d5afa67200129df0ac3c71fc3be24268424920f8960d5dfe2893e0da38cb18be"
LEVELS=("Low","Middle","High","Emergency")


def matrix(path,trim=True):
    p=file(path)
    if p.suffix.lower()==".xls":
        try:import xlrd
        except ImportError as exc:raise ValueError("BIFF8 export parsing requires optional xlrd") from exc
        book=xlrd.open_workbook(file_contents=p.read_bytes(),on_demand=True)
        try:
            if book.nsheets!=1:raise ValueError("Select a single-sheet XLS export")
            s=book.sheet_by_index(0)
            if s.ncols>256 or s.nrows*s.ncols>250000:raise ValueError("Export exceeds bounded cell count")
            rows=[]
            for i in range(s.nrows):
                r=[]
                for cell in s.row(i):
                    if cell.ctype in (xlrd.XL_CELL_EMPTY,xlrd.XL_CELL_BLANK):v=""
                    elif cell.ctype==xlrd.XL_CELL_NUMBER:v=str(int(cell.value)) if cell.value.is_integer() else str(cell.value)
                    elif cell.ctype==xlrd.XL_CELL_BOOLEAN:v="True" if cell.value else "False"
                    else:v=str(cell.value)
                    r.append(v)
                if trim:
                    while r and r[-1]=="":r.pop()
                rows.append(r)
            return rows,dict(encoding="BIFF8 actual cached cells",formulaAbsenceVerified=False)
        finally:book.release_resources()
    if p.suffix.lower() in (".csv",".tsv"):
        raw=p.read_bytes()
        if len(raw)>32*1024**2:raise ValueError("Export exceeds 32 MiB")
        text,encoding=module("file_audit_tables")._decode(raw)
        if "replacement" in encoding or "\0" in text:raise ValueError("Unreliable text encoding")
        rows=[];cells=0
        dialect=csv.excel_tab if p.suffix.lower()==".tsv" else csv.excel
        for row in csv.reader(io.StringIO(text,newline=""),dialect,strict=True):
            cells+=len(row)
            if len(row)>256 or cells>250000 or len(rows)>10000:raise ValueError("Export exceeds bounded cell count")
            rows.append(row)
        return rows,dict(encoding=encoding,formulaEvaluation=False)
    sheets,info=module("field_exports_tables").read(path)
    if len(sheets)!=1:raise ValueError("Select a single-sheet export")
    s=next(iter(sheets.values()));rows=[]
    for r in range(1,s["rows"]+1):
        row=[s["cells"].get((r,c),"") for c in range(1,s["columns"]+1)]
        if trim:
            while row and row[-1]=="":row.pop()
        rows.append(row)
    return rows,info


def integer(x):
    try:d=Decimal(x)
    except (InvalidOperation,ValueError,TypeError) as exc:raise ValueError("Invalid exported integer") from exc
    if not d.is_finite() or d!=d.to_integral_value() or not -2**63<=d<2**63:raise ValueError("Nonintegral/oversized export value")
    return int(d)


def number(x):
    try:d=Decimal(x)
    except InvalidOperation as exc:raise ValueError("Invalid exported numeric constant") from exc
    if not d.is_finite():raise ValueError("Nonfinite export constant")
    return int(d) if d==d.to_integral_value() else float(d)


def sampling(rows):
    if not rows or rows[0]!=["Version: 4"]:raise ValueError("Only actual Version: 4 sampling export layout is qualified")
    starts=[i for i,r in enumerate(rows) if r[:1]==["Data Sampling"]]
    if not starts or starts[0]!=1 or len(starts)>128:raise ValueError("Sampling blocks absent/ambiguous")
    out=[]
    for begin,end in zip(starts,starts[1:]+[len(rows)]):
        b=rows[begin:end]
        if len(b)<6 or len(b[0])!=2 or b[1][:3]!=["","Sample Mode","Time-based"] or len(b[1])!=4:raise ValueError("Unsupported sampling mode/block")
        period=b[1][3]
        if not period.endswith(" ms"):raise ValueError("Unqualified sampling time unit")
        read=[r for r in b if r[:2]==["","Read Address"]]
        if len(read)!=1 or len(read[0])!=8:raise ValueError("Sampling direct-address row missing/ambiguous")
        r=read[0];channels=[]
        for v in b:
            if len(v)>=7 and v[:2]==["",""]:
                if len(v) not in (7,13):raise ValueError("Unsupported channel column count")
                channels.append(dict(name=v[2],format=v[3],leftDigits=v[4],rightDigits=v[5],leadingZero=v[6],
                                     binding=v[7:] if len(v)==13 else None))
        if not channels or len(channels)>128 or len({c["name"] for c in channels})!=len(channels):raise ValueError("Missing/duplicate sampling channels")
        stems=[v[3] for v in b if len(v)==4 and v[:3]==["","","File Name"]]
        if len(stems)!=1:raise ValueError("History filename absent/ambiguous")
        out.append(dict(name=b[0][1],device=r[2],area=r[3],systemTag=r[4],userTag=r[5],address=r[6],index=r[7],
                        periodMs=integer(period[:-3]),channels=channels,historyFile=stems[0],cells=b))
    if len({r["name"] for r in out})!=len(out):raise ValueError("Duplicate sampling group")
    return dict(format="sampling-v4",rows=out,columns=None,raw=rows)


def alarms(rows):
    header=module("feature_revisions_tables").ALARM_HEADER
    if rows and rows[0]==header:width,skip,fmt=29,1,"event-example-29"
    elif (len(rows)>=2 and rows[0][:4]==["VERSION","4","HARDWARE_VERSION","188"]):
        h=rows[1]
        signature=hashlib.sha256(json.dumps(h,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        if len(h)!=179 or signature!=V4_HEADER_SHA:raise ValueError("Unknown Event v4/188 179-column header; no positional guessing")
        width,skip,fmt=179,2,"event-v4-hw188-179"
    else:raise ValueError("Unsupported alarm export header")
    out=[]
    for i,v in enumerate(rows[skip:]):
        if len(v)!=width:raise ValueError("Alarm export row width differs from qualified header")
        category=v[0].split(":",1)[0] if width==179 else v[0]
        if v[1] not in LEVELS:raise ValueError("Unknown native priority label")
        out.append(dict(category=integer(category),level=LEVELS.index(v[1]),addressMode=v[2],device=v[3],area=v[4],
                        systemTag=v[5],userTag=v[6],address=v[7],index=v[8],readFormat=v[9],
                        condition=v[18].removeprefix("wd: "),threshold=number(v[19]),message=v[20],cells=v))
    return dict(format=fmt,rows=out,columns=rows[skip-1],raw=rows)


def read(kind,path,table=None):
    p=file(path)
    if kind=="recipes" and p.suffix.lower() in (".db",".sqlite",".sqlite3"):
        db=module("field_exports_recipe").database(p)
        names=[n for n in db["tables"] if not n.endswith(".info")]
        if table is None:
            if len(names)!=1:raise ValueError("Select an explicit recipe table")
            table=names[0]
        if table not in names:raise ValueError("Recipe table absent")
        t=db["tables"][table]
        return dict(format="recipe-sqlite",table=table,columns=t["fields"],rows=[dict(slot=r[0],values=dict(zip(t["fields"],r[1:]))) for r in t["records"]],database=db)
    rows,info=matrix(p,trim=kind!="alarms")
    if kind=="sampling":out=sampling(rows)
    elif kind=="alarms":out=alarms(rows)
    elif kind=="tags":
        if p.suffix.lower() not in (".csv",".tsv") or any(len(r)!=6 or not all(r[:4]) for r in rows):raise ValueError("Actual headerless six-column tag CSV/TSV required")
        if len({r[0].casefold() for r in rows})!=len(rows):raise ValueError("Duplicate exported tag name")
        out=dict(format="address-tags-six-column",rows=rows,columns=["name","device","area","address","description","mode"],raw=rows)
    elif kind=="recipes":
        if not rows or not rows[0] or not all(rows[0]) or len(set(rows[0]))!=len(rows[0]):raise ValueError("Duplicate/empty recipe header")
        fields=rows[0]
        if any(len(r)!=len(fields) for r in rows[1:]):raise ValueError("Recipe row width mismatch")
        out=dict(format="recipe-delimited",table=table,columns=fields,rows=[dict(slot=i,values=dict(zip(fields,[integer(v) for v in r]))) for i,r in enumerate(rows[1:],1)],raw=rows)
    else:raise ValueError("Unknown export kind")
    out["readerNotes"]=info;return out


def against(kind,parsed,view,project,selected,limit):
    check=module("field_exports").Cells(limit);unsupported=[];native_fields=[];source_only=[]
    if kind=="sampling":
        left,right=view["sampling"],parsed["rows"]
        check.check("sampling/count",len(left),len(right))
        for i in range(max(len(left),len(right))):
            a=left[i] if i<len(left) else {};b=right[i] if i<len(right) else {}
            for k in ("name","device","area","periodMs","historyFile"):
                check.check(f"sampling/{i+1}/{k}",a.get(k),b.get(k))
            check.check(f"sampling/{i+1}/address",a.get("address"),integer(b["address"]) if b else None)
            for k,want in (("systemTag","System Tag: Off"),("userTag","User-defined Tag: Off"),("index","IDX: null")):
                check.check(f"sampling/{i+1}/{k}",want,b.get(k))
            channels=b.get("channels",[]);check.check(f"sampling/{i+1}/channels",1 if a else 0,len(channels))
            if channels and a:
                c=channels[0]
                check.check(f"sampling/{i+1}/channel",a["channel"],c["name"])
                check.check(f"sampling/{i+1}/format","16-bit Unsigned",c["format"])
                if c["binding"] is not None:
                    check.check(f"sampling/{i+1}/channel-binding",[a["device"],a["area"],"System Tag: Off","User-defined Tag: Off",str(a["address"]),"IDX: null"],c["binding"])
            if len(channels)>1:unsupported.append(f"group {i+1}: source reader qualifies single-channel UINT16 only")
        native_fields=["group name","device","area","address","period","history filename","channel name/type/binding","direct tag/index flags"]
        unsupported.extend(["priority/storage/sync flags not independently decoded","numeric channel display digits not independently decoded"])
    elif kind=="alarms":
        left,right=view["alarms"],parsed["rows"];check.check("alarm/count",len(left),len(right))
        native_fields=["category","level","device","area","address","condition","threshold","message","addressMode","readFormat","direct tag/index flags"]
        for i in range(max(len(left),len(right))):
            a=left[i] if i<len(left) else {};b=right[i] if i<len(right) else {}
            for k in ("category","level","device","area","condition","threshold","message"):
                check.check(f"alarm/{i+1}/{k}",a.get(k),b.get(k))
            check.check(f"alarm/{i+1}/address",a.get("address"),integer(b["address"]) if b else None)
            for k,want in (("addressMode","Word"),("readFormat","16-bit Unsigned"),("systemTag","False"),("userTag","False"),("index","null")):
                check.check(f"alarm/{i+1}/{k}",want,b.get(k))
        unsupported.append("notification/recovery/label/font/sound/history/watch columns are retained but not mapped to source fields")
    elif kind=="tags":
        src=module("data_ops").tags(project)["rows"];right=parsed["rows"]
        check.check("tags/count",len(src),len(right))
        for i in range(max(len(src),len(right))):
            a=src[i] if i<len(src) else None;b=right[i] if i<len(right) else []
            mode=module("data_ops").csv_tag_mode(a) if a else None
            if a and mode is None:unsupported.append(f"tag {i+1}: source type/mode mapping unqualified")
            expected=[a[k] for k in ("name","device","area","address","description")]+[mode] if a else [None]*6
            for j,v in enumerate(expected):check.check(f"tags/{i+1}/{j+1}",v,b[j] if j<len(b) else None)
        native_fields=parsed["columns"]
    else:
        name=selected or parsed.get("table")
        if name is None:
            if len(view["recipes"])!=1:raise ValueError("Select a recipe table")
            name=view["recipes"][0]["name"]
        native=module("field_exports_recipe").native_tables(project)
        if name not in native:raise ValueError("Selected recipe not present in actual source")
        t=native[name];fields=parsed["columns"]
        source_only=[f for f in t["fields"] if f not in fields]
        if fields not in (t["fields"],t["fields"][4:]):unsupported.append("Recipe exported fields/order do not match qualified source schema")
        check.check("recipe/rows",len(t["records"]),len(parsed["rows"]))
        for i in range(max(len(t["records"]),len(parsed["rows"]))):
            a=t["records"][i] if i<len(t["records"]) else {};b=parsed["rows"][i] if i<len(parsed["rows"]) else {}
            check.check(f"recipe/{i+1}/slot",i+1,b.get("slot"))
            for f in fields:check.check(f"recipe/{i+1}/{f}",a.get(f),b.get("values",{}).get(f))
        if parsed["format"]=="recipe-sqlite":
            meta=parsed["database"]["tables"].get(name+".info")
            keys=["ItemName","ItemType","Size","Decimal_PT"]
            if not meta or not set(keys)<=set(meta["fields"]):unsupported.append("Required recipe .info metadata absent")
            else:
                actual=[[r[meta["fields"].index(k)+1] for k in keys] for r in meta["records"]]
                expected=[m for m in t["metadata"] if m[0] in fields]
                module("field_exports_recipe").compare_rows(check,"recipe/metadata",expected,actual)
                if set(meta["fields"])-set(keys):unsupported.append("Optional recipe display metadata has no decoded source counterpart")
        else:unsupported.append("Delimited recipe export has no type/precision metadata; values-only comparison")
        native_fields=list(fields)
        if parsed["format"]=="recipe-sqlite" and not any("metadata absent" in s for s in unsupported):native_fields.extend(["ItemName","ItemType","Size","Decimal_PT"])
    result=check.result()
    return dict(result,ok=result["ok"] and not unsupported,contentMatch=result["ok"],
                status="mismatch" if not result["ok"] else "partial" if unsupported else "mapped-content-match",
                mappedNativeFields=native_fields,unsupported=unsupported,
                sourceOnlyFields=source_only,fullMappedExportCoverage=not unsupported,
                fullNativeConfigurationCoverage=not unsupported and not source_only,writtenToCMTP=False,
                comparisonScope="selected export fields and slots; not all native project configuration")
