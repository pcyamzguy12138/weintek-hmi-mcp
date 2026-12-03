# Source: pcyamzguy12138/weintek-hmi-mcp
"""SQLite offline audit: no updates, recovery, extension loading or checkpoint.

Immutable read-only opening avoids creating WAL/SHM files. Nonempty WAL or
rollback-journal sidecars are refused rather than silently ignored. Supply an
offline checkpointed database export for consistent source-only inspection.
"""
import base64
from contextlib import closing
import hashlib
import math
import sqlite3
import time

if __package__:
    from . import file_audit_core as core
else:
    import file_audit_core as core


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def _value(value):
    if isinstance(value, bytes):
        preview = value[:4096]
        return dict(type="bytes", length=len(value), base64=base64.b64encode(preview).decode("ascii"),
                    sha256=hashlib.sha256(value).hexdigest(), truncated=len(preview) < len(value))
    if isinstance(value, str) and len(value) > 4096:
        return dict(type="text", length=len(value), preview=value[:4096], truncated=True)
    if isinstance(value, float) and not math.isfinite(value):
        return dict(type="nonfinite-float", value=str(value))
    return value


def db(path, limit):
    info = core.regular(path)
    if info.st_size > core.MAX_FILE:
        raise ValueError("database exceeds bounded audit size")
    digest = core.sha(path)
    with path.open("rb") as stream:
        if stream.read(16) != b"SQLite format 3\0":
            raise ValueError("path is not a SQLite database")
    for suffix in ("-wal", "-journal"):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.exists() and sidecar.stat().st_size:
            return dict(ok=False, status="unsupported", source_sha256=digest, source_unchanged=core.sha(path) == digest,
                        reason="nonempty SQLite sidecar present; supply an offline checkpointed export",
                        sidecar=sidecar.name, objects=[], integrity_check=None)
    rows, issues, integrity = [], [], None
    deadline = time.monotonic() + 15
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=2)) as connection:
            connection.execute("PRAGMA query_only=ON")
            connection.execute("PRAGMA trusted_schema=OFF")
            if hasattr(connection, "enable_load_extension"):
                connection.enable_load_extension(False)
            if hasattr(connection, "setlimit"):
                connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024**2)
                connection.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 1024**2)
                connection.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 256)
            connection.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
            denied = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE,
                      sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_ALTER_TABLE,
                      sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_DROP_VIEW, sqlite3.SQLITE_CREATE_TABLE,
                      sqlite3.SQLITE_CREATE_VIEW, sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_CREATE_INDEX}
            def authorizer(action, arg1, arg2, database, trigger):
                if action in denied or action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in ("load_extension", "readfile", "writefile", "eval"):
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            connection.set_authorizer(authorizer)
            connection.execute("BEGIN")
            integrity = [str(r[0]) for r in connection.execute("PRAGMA integrity_check(1000)")]
            schema = connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY type,name").fetchall()
            if len(schema) > 1024:
                raise ValueError("database has more than 1024 schema objects")
            for kind, name, table_name, sql in schema:
                item = dict(type=kind, name=name, table_name=table_name, sql=sql)
                try:
                    item["columns"] = [dict(cid=r[0], name=r[1], type=r[2], not_null=bool(r[3]),
                                            default=_value(r[4]), primary_key_order=r[5])
                                       for r in connection.execute("PRAGMA table_info(" + _quote(name) + ")")]
                    item["row_count"] = connection.execute("SELECT COUNT(*) FROM " + _quote(name)).fetchone()[0]
                    cursor = connection.execute("SELECT * FROM " + _quote(name) + " LIMIT ?", (min(limit, 100),))
                    names = [c[0] for c in cursor.description]
                    if len(names) != len(set(names)):
                        raise ValueError("duplicate projected column names cannot form unambiguous JSON rows")
                    item["sample_rows"] = [{key: _value(value) for key, value in zip(names, row)} for row in cursor]
                    item.update(status="decoded", sample_truncated=item["row_count"] > len(item["sample_rows"]))
                except (sqlite3.Error, ValueError) as exc:
                    item.update(status="unsupported", reason=str(exc))
                    issues.append(dict(object=name, reason=str(exc)))
                rows.append(item)
    except (sqlite3.Error, ValueError) as exc:
        issues.append(dict(reason=str(exc)))
    after = core.sha(path)
    unchanged = after == digest
    ok = unchanged and integrity == ["ok"] and not issues
    return dict(ok=ok, status="complete" if ok else "partial" if unchanged else "source_changed",
                source_sha256=digest, source_sha256_after=after, source_unchanged=unchanged,
                integrity_check=integrity, integrity_error_limit=1000, object_count=len(rows), objects=rows,
                sample_row_limit=min(limit, 100), issues=issues, time_budget_seconds=15,
                readonly_connection=True, immutable_offline_snapshot=True,
                notes=["table/view counts are actual SQL reads; samples have no implied ordering",
                       "large text/BLOB samples are explicitly truncated; no updates, recovery or WAL checkpoint performed"])
