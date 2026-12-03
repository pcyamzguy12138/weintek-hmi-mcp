# Source: pcyamzguy12138/weintek-hmi-mcp
"""UINT16 public recipe acceptance, guarded keyed staging, and export rereads."""
import copy
from pathlib import Path
import sqlite3
import struct

if __package__:
    from .field_exports import Cells, document, file, digest, module, pairing, pair_level, unchanged
else:
    from field_exports import Cells, document, file, digest, module, pairing, pair_level, unchanged

SYSTEM=("Selection","Count","Command","Result")


def native_tables(path):
    raw=file(path).read_bytes()
    b=module("native").decode(raw)[1]
    tag=b"\xff\xff\x01\x00\x13\x00CEBRecipeContainerS"
    if b.count(tag)!=1:
        raise ValueError("Recipe container absent/ambiguous")
    pos=b.index(tag)+len(tag)
    def take(fmt):
        nonlocal pos
        size=struct.calcsize("<"+fmt)
        if pos+size>len(b):raise ValueError("Truncated native recipe")
        value=struct.unpack_from("<"+fmt,b,pos);pos+=size
        return value
    def text():
        nonlocal pos
        n=take("H")[0]
        if n>1024 or pos+n>len(b):raise ValueError("Native recipe string boundary")
        value=b[pos:pos+n].decode("ascii");pos+=n
        return value
    version,count=take("HI")
    if version!=1 or count>8:raise ValueError("Unsupported native recipe profile")
    out={}
    for i in range(count):
        a,c,n,idx=take("4H")
        if (a,c,idx)!=(0,1,i+1) or not 1<=n<=100:raise ValueError("Unsupported recipe slots/header")
        name=text();cols=take("I")[0]
        if name in out or not 5<=cols<=36:raise ValueError("Duplicate/unsupported native recipe")
        rows=[{} for _ in range(n)];fields=[];meta=[]
        for j in range(cols):
            a,c,fid,code,width=take("HHHBH");field=text();decimals,display,flag=take("3B");slots=take("I")[0]
            if (a,c,code,width,slots)!=(0,1,6,2,n) or field in fields or j<4 and field!=SYSTEM[j]:
                raise ValueError("Unsupported native recipe field")
            fields.append(field);meta.append([field,code,width,decimals])
            for row in rows:
                s=text()
                if not s.isdigit() or not 0<=int(s)<=65535:raise ValueError("Invalid UINT16 native value")
                row[field]=int(s)
        out[name]=dict(fields=fields,records=rows,metadata=meta)
    return out


def database(path):
    ops=module("data_ops_sqlite")
    p,raw=ops.snapshot(path)
    objects={}
    with ops.connect(p) as db:
        ops.integrity(db)
        schema=db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name").fetchall()
        ordinary=ops.tables(db)
        for name in ordinary:
            cols=ops.columns(db,name)
            if any(r[6] for r in db.execute("PRAGMA table_xinfo("+ops.quote(name)+")")):
                raise ValueError("Generated/hidden SQLite columns unsupported")
            try:
                vals=db.execute("SELECT rowid,* FROM "+ops.quote(name)+" ORDER BY rowid").fetchmany(10001)
            except sqlite3.OperationalError as exc:
                raise ValueError("Recipe comparisons require rowid tables") from exc
            if len(vals)>10000:raise ValueError("At most 10000 rows per table")
            objects[name]=dict(columns=cols,fields=[c["name"] for c in cols],
                               records=[[ops.value(v) for v in r] for r in vals])
    if p.read_bytes()!=raw:raise ValueError("SQLite changed during snapshot")
    return dict(path=str(p),sha256=digest(p),schema=[list(r) for r in schema],tables=objects)


def compare_rows(checks,label,left,right):
    checks.check(label+"/row-count",len(left),len(right))
    for i in range(max(len(left),len(right))):
        a=left[i] if i<len(left) else []
        b=right[i] if i<len(right) else []
        checks.check(f"{label}/{i}/column-count",len(a),len(b))
        for j in range(max(len(a),len(b))):
            checks.check(f"{label}/{i}/{j}",a[j] if j<len(a) else None,b[j] if j<len(b) else None)


def keyed(table,key):
    index=table["fields"].index(key)+1 if key else 0
    out={}
    for row in table["records"]:
        k=row[index]
        if type(k) not in (str,int):raise ValueError("Comparison keys must be text/integer")
        typed=(type(k).__name__,k)
        if typed in out:raise ValueError("Duplicate recipe comparison key")
        out[typed]=row
    return out


def compare_tables(a,b,table,key,limit):
    checks=Cells(limit);unsupported=[]
    if table not in a["tables"] or table not in b["tables"]:raise ValueError("Selected table absent")
    left,right=a["tables"][table],b["tables"][table]
    checks.check("table/columns",left["columns"],right["columns"])
    if key and (key not in left["fields"] or key not in right["fields"]):raise ValueError("Key column missing")
    ka,kb=keyed(left,key),keyed(right,key)
    for k in sorted(ka.keys()|kb.keys(),key=str):
        # With a key, rowids are physical storage positions, not record identity.
        compare_rows(checks,"records/"+str(k),[ka[k][1:] if key else ka[k]] if k in ka else [],
                     [kb[k][1:] if key else kb[k]] if k in kb else [])
    metadata=table+".info"
    added,removed=[],[]
    if metadata not in a["tables"] or metadata not in b["tables"]:
        unsupported.append("Missing .info metadata table; values alone do not pass full export acceptance")
    else:
        ma,mb=a["tables"][metadata],b["tables"][metadata]
        common=[k for k in ma["fields"] if k in mb["fields"]]
        added=[k for k in mb["fields"] if k not in ma["fields"]]
        removed=[k for k in ma["fields"] if k not in mb["fields"]]
        if not {"ItemName","ItemType","Size","Decimal_PT"}<=set(common):
            unsupported.append("Required common metadata columns absent")
        for k in common:
            checks.check("metadata/column/"+k,ma["columns"][ma["fields"].index(k)],mb["columns"][mb["fields"].index(k)])
        compare_rows(checks,"metadata/common",[[r[0],*[r[ma["fields"].index(k)+1] for k in common]] for r in ma["records"]],
                     [[r[0],*[r[mb["fields"].index(k)+1] for k in common]] for r in mb["records"]])
    result=checks.result()
    return dict(result,ok=result["ok"] and not unsupported,unsupported=unsupported,
                metadataAdded=added,metadataRemoved=removed,
                scope="all selected-table stored cells and common .info metadata; other tables excluded",
                alignment="key column" if key else "rowid slots")


def audit(args):
    paths={k:file(args[k]) for k in ("request","source","database")}
    proofs={str(p):digest(p) for p in paths.values()}
    q=document(paths["request"])
    plans=module("engine").recipe_plan(q["配方"])
    matches=[v for v in plans if v[0]==args["table"]]
    if len(matches)!=1:raise ValueError("Table not uniquely present in public request")
    name,business,expected=matches[0]
    sources=native_tables(paths["source"])
    if name not in sources:raise ValueError("Table not in actual CMTP")
    actual=sources[name];db=database(paths["database"])
    if name not in db["tables"]:raise ValueError("Table not in actual SQLite")
    stored=db["tables"][name]
    checks=Cells(args.get("limit",100));unsupported=[]
    checks.check("request/source/fields",business,actual["fields"][4:])
    compare_rows(checks,"request/source/business",[[r[k] for k in business] for r in expected],
                 [[r.get(k) for k in business] for r in actual["records"]])
    if stored["fields"] not in (business,actual["fields"]):
        unsupported.append("SQLite columns must exactly match business fields or full native fields in order")
    else:
        key=args.get("key_column")
        if key and key not in business:raise ValueError("Key must be a declared business field")
        aligned=stored["records"]
        if key:
            keyed(stored,key)
            native_keys=[r[key] for r in actual["records"]]
            if len(set(native_keys))!=len(native_keys):raise ValueError("Duplicate native recipe key")
            bykey={r[stored["fields"].index(key)+1]:r for r in aligned}
            checks.check("source/database/key-set",sorted(native_keys),sorted(bykey))
            aligned=[bykey[k] for k in native_keys if k in bykey]
        else:
            checks.check("database/rowids",list(range(1,len(aligned)+1)),[r[0] for r in aligned])
        compare_rows(checks,"source/database/values",[[r[k] for k in stored["fields"]] for r in actual["records"]],
                     [r[1:] for r in aligned])
        for c in stored["columns"]:
            if c["type"].upper() not in ("INTEGER","INT","INT UNSIGNED"):
                unsupported.append("Unqualified SQLite declared type: "+c["name"]+"/"+c["type"])
        meta=db["tables"].get(name+".info")
        if not meta or not {"ItemName","ItemType","Size","Decimal_PT"}<=set(meta["fields"]):
            unsupported.append("Missing required recipe .info metadata")
        else:
            keys=("ItemName","ItemType","Size","Decimal_PT")
            m=[[r[meta["fields"].index(k)+1] for k in keys] for r in meta["records"]]
            compare_rows(checks,"source/database/metadata",[r for r in actual["metadata"] if r[0] in stored["fields"]],m)
            extra=set(meta["fields"])-set(keys)
            if extra:unsupported.append("Source semantics not decoded for optional .info fields: "+",".join(sorted(extra)))
    unchanged(proofs)
    r=checks.result()
    return dict(r,ok=r["ok"] and not unsupported,status="unsupported" if unsupported else "matched" if r["ok"] else "mismatch",
                table=name,unsupported=unsupported,files=proofs,sourceUnchanged=True,
                systemFieldsExcluded=[k for k in SYSTEM if k not in stored["fields"]],
                provenanceGrade="request-source-export-content-only",officialExportOriginVerified=False,
                note="All cells checked within this selected recipe; source initial values are not HMI runtime saves"),db,actual,business


def save_copy(args):
    before,db,actual,business=audit(args)
    if not before["ok"]:raise ValueError("Baseline recipe audit must pass before staging")
    values,old=args["values"],args["expected_old"]
    if (not isinstance(values,dict) or not values or not isinstance(old,dict) or values.keys()!=old.keys()
            or not set(values)<=set(business) or args["key_column"] in values):
        raise ValueError("Updates must name matching old/new business fields, excluding the key")
    if type(args["key_value"]) is not int or not 0<=args["key_value"]<=65535:
        raise ValueError("UINT16 key required")
    for v in [*values.values(),*old.values()]:
        if type(v) is not int or not 0<=v<=65535:raise ValueError("Only UINT16 recipe saves supported")
    table=args["table"];target=db["tables"][table];key=args["key_column"]
    matches=[r for r in target["records"] if type(r[target["fields"].index(key)+1]) is int and r[target["fields"].index(key)+1]==args["key_value"]]
    if len(matches)!=1:raise ValueError("Save key must match exactly one stored record")
    record=matches[0]
    for k,v in old.items():
        if record[target["fields"].index(k)+1]!=v:raise ValueError("Expected old value mismatch: "+k)
    if all(old[k]==v for k,v in values.items()):raise ValueError("Save must change a value")
    if any(r[0] not in ("table","index") for r in db["schema"]):
        raise ValueError("Save refuses views/triggers and other schema objects")
    ops=module("data_ops_sqlite")
    dest=Path(args["dest"]).resolve()
    p,raw=ops.snapshot(args["database"])
    if digest(p)!=db["sha256"]:raise ValueError("Database changed after baseline audit")
    with dest.open("xb") as f:f.write(raw)
    try:
        with ops.connect(dest,True) as conn:
            def guard(action,a,b,database,trigger):
                if trigger or action in (sqlite3.SQLITE_INSERT,sqlite3.SQLITE_DELETE,sqlite3.SQLITE_ATTACH,sqlite3.SQLITE_DETACH):return sqlite3.SQLITE_DENY
                if action==sqlite3.SQLITE_UPDATE and (a!=table or b not in values):return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            conn.set_authorizer(guard)
            conn.execute("BEGIN IMMEDIATE")
            fields=list(values)
            where=ops.quote(key)+" IS ? AND typeof("+ops.quote(key)+")='integer'"
            params=[args["key_value"]]
            for k,v in old.items():
                where+=" AND "+ops.quote(k)+" IS ? AND typeof("+ops.quote(k)+")='integer'";params.append(v)
            sql="UPDATE "+ops.quote(table)+" SET "+",".join(ops.quote(k)+"=?" for k in fields)+" WHERE "+where
            if conn.execute(sql,(*[values[k] for k in fields],*params)).rowcount!=1 or conn.total_changes!=1:
                raise ValueError("Save transaction did not change exactly one row")
            ops.integrity(conn)
            if conn.execute("PRAGMA foreign_key_check").fetchone():raise ValueError("Foreign key validation failed")
            conn.commit()
        reread=database(dest)
        expected=copy.deepcopy(db)
        for row in expected["tables"][table]["records"]:
            if row[0]==record[0]:
                for k,v in values.items():row[target["fields"].index(k)+1]=v
        check=Cells(args.get("limit",100))
        check.check("copy/schema",expected["schema"],reread["schema"])
        check.check("copy/tables",list(expected["tables"]),list(reread["tables"]))
        for name,t in expected["tables"].items():
            other=reread["tables"].get(name,{})
            check.check(name+"/columns",t["columns"],other.get("columns"))
            compare_rows(check,"copy/"+name,t["records"],other.get("records",[]))
        if not check.result()["ok"]:raise ValueError("Copy reread differs from exactly the intended cells")
        unchanged(before["files"])
        return dict(check.result(),path=str(dest),sourceSha256=db["sha256"],copySha256=reread["sha256"],
                    savedKey=args["key_value"],savedValues=values,changedCells=sum(v!=old[k] for k,v in values.items()),
                    rereadVerified=True,allOtherStoredCellsUnchanged=True,sourceUnchanged=True,
                    baseline=before,stage="offline-keyed-copy-save",officialExportOriginVerified=False,
                    limitations=["Explicit file save, not an observed HMI button press or cold-start database generation"])
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


def run(args):
    if args["mode"]=="recipe-audit":return audit(args)[0]
    if args["mode"]=="recipe-save":return save_copy(args)
    left,right=file(args["path"]),file(args["other"])
    if left.samefile(right):raise ValueError("Independent exports must be different files")
    proofs={str(p):digest(p) for p in (left,right)}
    paired=[pairing(p,args.get(k),args.get("source"),args.get("runtime")) for p,k in ((left,"left_receipt"),(right,"right_receipt"))]
    for pair in paired:proofs.update(pair["files"])
    level=pair_level(paired)
    a,b=database(left),database(right)
    result=compare_tables(a,b,args["table"],args.get("key_column"),args.get("limit",100))
    unchanged(proofs)
    return dict(result,ok=result["ok"] and level["ok"],files=proofs,pairing=paired,pairingLevel=level,sourceUnchanged=True,independentFiles=True,
                officialExportOriginVerified=False,contentEqualityDoesNotProveOrigin=True)
