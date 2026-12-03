# Source: pcyamzguy12138/weintek-hmi-mcp
"""Public file-only audits; standard library required, legacy XLS xlrd optional.

run({mode, path, other?, dest?, limit?}) supports scan/binary/diff/tree/tables/db.
path is always explicit. other is required only for diff. dest is an optional
NEW JSON report FILE, never an existing file or an input-tree descendant.
limit is 0..1000 (default 20): bounds returned file/string/region/table lists;
table previews have at most 20 rows and DB samples at most 100 rows per object.
Counts, hashes and schema are still inspected beyond the presentation limit.
Skipped/unsupported input and bounded excerpts are reported, not silently passed.

No GUI, installation/registry discovery, decryption, file extraction, database
updates or workspace defaults. These audits describe bytes/stored data, not
native compilation, physical equipment or editable-project acceptance.
"""
import json
from pathlib import Path

if __package__:
    from . import file_audit_core as core, file_audit_tables as table_reader, file_audit_db as database
else:
    import file_audit_core as core
    import file_audit_tables as table_reader
    import file_audit_db as database

MODES = ("scan", "binary", "diff", "tree", "tables", "db")


def run(args):
    """Audit explicit inputs, optionally save the returned report without overwrite."""
    if (not isinstance(args, dict) or not {"mode", "path"} <= args.keys()
            or set(args) - {"mode", "path", "other", "dest", "limit"}):
        raise ValueError("required mode/path; optional other/dest/limit")
    mode, value, limit = args["mode"], args["path"], args.get("limit", 20)
    if mode not in MODES or type(limit) is not int or not 0 <= limit <= 1000:
        raise ValueError("mode must be scan/binary/diff/tree/tables/db; limit 0..1000")
    if not isinstance(value, (str, Path)) or not str(value):
        raise ValueError("path must be explicit")
    chosen = Path(value).absolute()
    if chosen.is_symlink() or getattr(chosen.lstat(), "st_file_attributes", 0) & 0x400:
        raise ValueError("input path must not be a link/reparse point")
    path = chosen.resolve(strict=True)
    other = None
    if mode == "diff":
        if not isinstance(args.get("other"), (str, Path)) or not str(args["other"]):
            raise ValueError("diff requires other")
        supplied = Path(args["other"]).absolute()
        core.regular(supplied)
        other = supplied.resolve(strict=True)
    elif "other" in args:
        raise ValueError("other is only valid for diff")
    if mode in ("binary", "diff", "db"):
        core.regular(path)
    dest = None
    if args.get("dest") is not None:
        if not isinstance(args["dest"], (str, Path)):
            raise ValueError("dest must be a new JSON report path")
        dest = Path(args["dest"]).resolve()
        if (dest.suffix.lower() != ".json" or dest.exists() or dest in (path, other)
                or path.is_dir() and dest.is_relative_to(path)):
            raise ValueError("dest must be a new JSON file outside the selected input tree")
    handlers = {"scan": core.scan, "binary": core.binary, "tree": core.tree,
                "tables": table_reader.tables, "db": database.db}
    result = core.diff(path, other, limit) if mode == "diff" else handlers[mode](path, limit)
    result.update(schema="weintek-file-audits/1", mode=mode, path=str(path), limit=limit,
                  read_only_inputs=True, uses_gui=False, workspace_dependency=False)
    if dest is not None:
        result["result_path"] = str(dest)
        encoded = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("x", encoding="utf-8") as stream:
            stream.write(encoded)
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("path")
    parser.add_argument("--other")
    parser.add_argument("--dest")
    parser.add_argument("--limit", type=int, default=20)
    options = vars(parser.parse_args())
    options = {k: v for k, v in options.items() if v is not None}
    try:
        report = run(options)
    except (ValueError, OSError) as error:
        parser.exit(2, str(error) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    if not report["ok"]:
        parser.exit(1)
