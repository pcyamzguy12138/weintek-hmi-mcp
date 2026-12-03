# Source: pcyamzguy12138/weintek-hmi-mcp
"""Exact SQLite recipe copy operations; never modify the source database."""
import base64
from contextlib import contextmanager
import json
import math
from pathlib import Path
import sqlite3
import time

if __package__:
    from .data_ops import source, sha, save
else:
    from data_ops import source, sha, save


def quote(s):
    return '"' + s.replace('"', '""') + '"'


def value(v):
    if isinstance(v, bytes):
        return {"base64": base64.b64encode(v).decode("ascii")}
    if isinstance(v, float) and not math.isfinite(v):
        raise ValueError("Nonfinite SQLite value unsupported")
    return v


def unvalue(v):
    if isinstance(v, dict) and set(v) == {"base64"} and isinstance(v["base64"],str):
        raw = base64.b64decode(v["base64"],validate=True)
        if value(raw) != v:
            raise ValueError("Noncanonical base64")
        return raw
    if v is None or type(v) in (str,int,float):
        if type(v) is int and not -2**63 <= v < 2**63:
            raise ValueError("SQLite integer overflow")
        if type(v) is float and not math.isfinite(v):
            raise ValueError("Finite numbers required")
        return v
    raise ValueError("Invalid SQLite scalar")


def kind(v):
    return "null" if v is None else {str:"text",int:"integer",float:"real",bytes:"blob"}[type(v)]


def snapshot(path):
    p = source(path)
    for suffix in ("-wal", "-journal"):
        side = Path(str(p)+suffix)
        if side.exists() and side.stat().st_size:
            raise ValueError("Use a closed, checkpointed database without active sidecars")
    raw = p.read_bytes()
    if not raw.startswith(b"SQLite format 3\0"):
        raise ValueError("Actual SQLite input required")
    return p, raw


@contextmanager
def connect(p, writable=False):
    db = sqlite3.connect(str(p) if writable else p.as_uri()+"?mode=ro&immutable=1", uri=not writable, timeout=2)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        if not writable:
            db.execute("PRAGMA query_only=ON")
        if hasattr(db,"enable_load_extension"):
            db.enable_load_extension(False)
        if hasattr(db,"setlimit"):
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024**2)
        deadline = time.monotonic()+20
        db.set_progress_handler(lambda: int(time.monotonic()>deadline),10000)
        yield db
    finally:
        db.close()


def tables(db):
    return sorted(r[1] for r in db.execute("PRAGMA main.table_list") if r[2] == "table" and not r[1].startswith("sqlite_"))


def columns(db,t):
    if t not in tables(db):
        raise ValueError("Select an ordinary stored table (not a view/virtual/shadow table)")
    return [dict(cid=r[0],name=r[1],type=r[2],notnull=bool(r[3]),default=r[4],pk=r[5])
            for r in db.execute("PRAGMA table_info("+quote(t)+")")]


def integrity(db):
    result = [r[0] for r in db.execute("PRAGMA integrity_check")]
    if result != ["ok"]:
        raise ValueError("Database integrity check failed: "+str(result[:3]))
    return result


def rows(db,t):
    cur = db.execute("SELECT * FROM "+quote(t))
    result = cur.fetchmany(100001)
    if len(result)>100000:
        raise ValueError("Export/compare limited to 100000 rows; no partial success")
    return [d[0] for d in cur.description], [[value(v) for v in row] for row in result]


def canonical(x):
    return json.dumps(x,ensure_ascii=False,separators=(",",":"),sort_keys=True,allow_nan=False)


def update(args,p,raw):
    t,k,c = args["table"],args["key_column"],args["column"]
    key,old,new = (unvalue(args[n]) for n in ("key_value","expected_old","value"))
    count = args.get("expected_count",1)
    if type(count) is not int or not 1<=count<=10000 or (kind(old),old)==(kind(new),new):
        raise ValueError("Require expected_count 1..10000 and a genuinely different new value")
    with connect(p) as db:
        names = [r["name"] for r in columns(db,t)]
        if k not in names or c not in names:
            raise ValueError("Unknown key/target column")
        if db.execute("SELECT 1 FROM sqlite_schema WHERE type='trigger' AND tbl_name=?",(t,)).fetchone():
            raise ValueError("Triggered updates unsupported")
        integrity(db)
    dest = Path(args["dest"]).resolve()
    save(dest,raw)
    try:
        with connect(dest,True) as db:
            # Reject secondary effects, including cascades to other columns/tables.
            def guard(action,a,b,database,trigger):
                if trigger or action in (sqlite3.SQLITE_INSERT,sqlite3.SQLITE_DELETE,sqlite3.SQLITE_ATTACH,sqlite3.SQLITE_DETACH):
                    return sqlite3.SQLITE_DENY
                if action == sqlite3.SQLITE_UPDATE and (a != t or b != c):
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            db.set_authorizer(guard)
            db.execute("BEGIN IMMEDIATE")
            where = quote(k)+" IS ? AND typeof("+quote(k)+")=? AND "+quote(c)+" IS ? AND typeof("+quote(c)+")=?"
            binds = (key,kind(key),old,kind(old))
            matched = db.execute("SELECT count(*) FROM "+quote(t)+" WHERE "+where,binds).fetchone()[0]
            if matched != count:
                raise ValueError("Exact old-value/key match count differs: "+str(matched))
            cur = db.execute("UPDATE "+quote(t)+" SET "+quote(c)+"=? WHERE "+where+" RETURNING "+quote(c)+",typeof("+quote(c)+")",(new,*binds))
            actual = cur.fetchall()
            if len(actual) != count or db.total_changes != count:
                raise ValueError("Unexpected changed row count")
            if any(v != new or typ != kind(new) for v,typ in actual):
                raise ValueError("Readback type/value mismatch (column affinity may have changed the input)")
            integrity(db)
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Foreign key check failed")
            db.commit()
        with connect(dest) as db:
            integrity(db)
        if p.read_bytes() != raw:
            raise ValueError("Source changed during operation")
        return dict(path=str(dest),sourceSha256=sha(raw),copySha256=sha(dest.read_bytes()),
                    changedRows=count,sourceUnchanged=True,integrityCheck="ok",writtenToCMTP=False,
                    evidence="SQLite transaction on exclusive new copy; exact key/old value and storage type guard")
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


def run(args):
    mode = args["mode"]
    p,raw = snapshot(args["path"])
    if mode == "db-update":
        return update(args,p,raw)
    proof = dict(sourceSha256=sha(raw),writtenToCMTP=False,evidence="actual SQLite stored tables")
    with connect(p) as db:
        integrity(db)
        if mode == "db-read":
            if "table" not in args:
                result = dict(tables=[dict(name=t,columns=columns(db,t)) for t in tables(db)])
            else:
                t = args["table"]
                cols = columns(db,t)
                total = db.execute("SELECT count(*) FROM "+quote(t)).fetchone()[0]
                start,n = args.get("offset",0),args.get("limit",100)
                vals = db.execute("SELECT * FROM "+quote(t)+" LIMIT ? OFFSET ?",(n,start)).fetchall()
                result = dict(table=t,columns=cols,total=total,items=[[value(v) for v in r] for r in vals],
                              nextOffset=start+n if start+n<total else None,ordering="SQLite scan order; not stable under writes")
        else:
            t = args["table"]
            schema = columns(db,t)
            names,left = rows(db,t)
            if mode == "db-export":
                doc = dict(schema="weintek-sqlite-table/1",table=t,columns=schema,rows=left,**proof)
                result = dict(path=save(args["dest"],canonical(doc).encode("utf-8")),rows=len(left),
                              format="typed lossless JSON export, NOT a native CMTP table")
            else:
                other,other_raw = snapshot(args["other"])
                with connect(other) as rightdb:
                    integrity(rightdb)
                    right_schema = columns(rightdb,t)
                    right_names,right = rows(rightdb,t)
                keys = args["key_columns"]
                if not isinstance(keys,list) or not keys or len(set(keys))!=len(keys) or any(k not in names or k not in right_names for k in keys):
                    raise ValueError("Supply unique existing key_columns")
                if schema != right_schema:
                    result = dict(ok=False,status="schema_mismatch",before=schema,after=right_schema)
                else:
                    indices = [names.index(k) for k in keys]
                    def index(values):
                        out = {}
                        for r in values:
                            key = canonical([r[i] for i in indices])
                            if key in out:
                                raise ValueError("Duplicate comparison key; no silent row collapse")
                            out[key] = r
                        return out
                    a,b = index(left),index(right)
                    changed = [dict(key=json.loads(k),before=a.get(k),after=b.get(k)) for k in sorted(a.keys()|b.keys()) if canonical(a.get(k))!=canonical(b.get(k))]
                    result = dict(ok=not changed,differenceCount=len(changed),items=changed[:args.get("limit",100)],
                                  truncated=len(changed)>args.get("limit",100),comparison="exact typed cells keyed by key_columns; ignores row order")
                if other.read_bytes()!=other_raw:
                    raise ValueError("Comparison source changed")
                result["otherSha256"] = sha(other_raw)
    if p.read_bytes()!=raw:
        raise ValueError("Source changed during operation")
    return dict(proof,sourceUnchanged=True,**result)
