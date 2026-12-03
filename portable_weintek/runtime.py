# Source: pcyamzguy12138/weintek-hmi-mcp
"""Standalone, read-only public CXOB inspection and reviewed-layout comparison.

inspect(args): required runtime path; optional layout path, query string,
limit (1..200, default 50), offset (>=0). No source project is required.
Malformed inputs raise ValueError. Semantic mismatches and unsupported checks
return ok=False with status mismatch/partial; pagination never reduces checks.
Returned item.actual is decoded from CXOB. item.expected, when present, comes
only from the supplied layout. Symbolic layout keys/point names are not claimed
as runtime-decoded identities. Offsets refer to the archive project member.

Source text embedded in a runtime is not bytecode execution evidence. Recorded
configuration is not live-device, visible-chart, timing or persistence proof.
"""
from collections import Counter
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
import tarfile

if __package__:
    from . import runtime_records as records, runtime_sampling as sampling
else:
    import runtime_records as records
    import runtime_sampling as sampling


def _load_layout(path):
    p = Path(path).resolve(strict=True)
    if not p.is_file() or p.stat().st_size > 16 * 1024**2:
        raise ValueError("layout must be a bounded reviewed JSON file")
    raw = p.read_bytes()
    def unique_pairs(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError("duplicate layout JSON key: " + k)
            result[k] = v
        return result
    value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_pairs,
                       parse_constant=lambda s: (_ for _ in ()).throw(ValueError("non-finite layout number")))
    if __package__:from . import provenance
    else:import provenance
    value=provenance.payload(value)
    if not isinstance(value, dict) or value.get("schema") != "weintek-review/1.3":
        raise ValueError("supported layout schema is weintek-review/1.3")
    if "sixPageLocalDemo" in value:
        demo=value["sixPageLocalDemo"]
        if not isinstance(demo,dict) or set(demo)!={"点位","宏","配方","报警","趋势"} or not all(isinstance(rows,list) for rows in demo.values()):
            raise ValueError("invalid browser-only demonstration data")
    if set(value) - {"schema", "project", "template", "canvas", "baseHash", "pages", "macros", "alarms", "sampling","nativeArtwork","sixPageLocalDemo"}:
        raise ValueError("reviewed layout contains unsupported top-level expectations")
    pages = value.get("pages")
    if not isinstance(pages, list) or not 1 <= len(pages) <= 64:
        raise ValueError("reviewed layout needs 1..64 pages")
    ids = set()
    for page in pages:
        if not isinstance(page, dict) or type(page.get("id")) is not int or page["id"] in ids:
            raise ValueError("layout page IDs must be unique integers")
        ids.add(page["id"])
        objects = page.get("objects")
        if not isinstance(objects, list) or len(objects) > 1024:
            raise ValueError("invalid layout object list")
        for obj in objects:
            if (not isinstance(obj, dict) or not isinstance(obj.get("kind"), str)
                    or not isinstance(obj.get("rect"), list) or len(obj["rect"]) != 4
                    or any(type(v) is not int for v in obj["rect"])
                    or not 0 <= obj["rect"][0] < obj["rect"][2] <= 65535
                    or not 0 <= obj["rect"][1] < obj["rect"][3] <= 65535):
                raise ValueError("layout objects require a kind and valid integer rectangle")
    for key in ("macros", "alarms", "sampling"):
        rows = value.get(key, [])
        if not isinstance(rows, list) or any(not isinstance(v, dict) for v in rows):
            raise ValueError("invalid expected " + key + " list")
    if "nativeArtwork" in value:
        if __package__:from . import art_order,engine
        else:import art_order,engine
        art_order.validate(value["nativeArtwork"],pages,engine.profiles()[value["template"]])
        by_key={(pg["title"],o["key"]):o for pg in pages for o in pg["objects"]}
        for group in value["nativeArtwork"]:
            for t in group["目标"]:by_key[t["窗口"],t["控件"]]["nativePictureHashes"]=[s["SHA256"] for s in group["两态"]]
    return value, hashlib.sha256(raw).hexdigest()


def _check(field, expected, actual, supported=True, reason=None):
    result = dict(field=field, expected=expected, actual=actual,
                  status="matched" if supported and expected == actual else "mismatch" if supported else "unsupported")
    if reason:
        result["reason"] = reason
    return result


def _finish(checks):
    states = [c["status"] for c in checks]
    return dict(status="mismatch" if "mismatch" in states else "partial" if "unsupported" in states else "matched",
                checks=checks)


def _object_check(expected, actual):
    if expected is None or actual is None:
        return _finish([_check("presence", expected is not None, actual is not None)])
    checks = [_check("kind", expected["kind"], actual.get("kind"))]
    if not actual.get("decoded"):
        checks.append(_check("decode", "supported", actual.get("reason"), False, "runtime record could not be decoded"))
        return _finish(checks)
    kind = expected["kind"]
    if kind == "文本" and actual["kind"] == kind:
        checks.append(_check("anchor", expected["rect"][:2], actual.get("anchor")))
        checks.append(_check("sourceFrame", expected["rect"], None, False,
                             "runtime TX stores draw bounds, not the original source frame"))
    else:
        checks.append(_check("rect", expected["rect"], actual.get("rect")))
    bit = kind in ("指示灯", "点动", "置位", "复位", "切换")
    numeric = kind in ("数显", "数值输入")
    if "drawing" in expected:
        checks.append(_check("drawing",expected["drawing"],actual.get("drawing")))
    if "condition" in expected or actual.get("condition") is not None:
        gate=expected.get("condition")
        checks.append(_check("condition",{k:v for k,v in gate.items() if k!="point"} if gate else None,actual.get("condition")))
    if kind in ("字符输入","字符显示"):
        for key in ("device","area","address","dataType","span"):
            checks.append(_check(key,expected[key],actual.get(key)))
        checks.extend([_check("controlWritable",kind=="字符输入",actual.get("writable")),
                       _check("termination","first-nul",actual.get("termination"))])
    if expected.get("nativeWordLamp"):
        for key in ("device","area","address"):
            checks.append(_check("readBinding."+key,expected[key],actual.get("readBinding",{}).get(key)))
        checks.extend([_check("stateCount",3,actual.get("stateCount")),_check("controlWritable",False,actual.get("writable")),
                       _check("captions",[s["caption"] for s in expected["states"]],[s["text"] for s in actual.get("textStates",[])])])
    if bit or numeric:
        for key in ("device", "area", "address", "dataType", "limits", "engineering"):
            if key in expected:
                if key == "limits" and kind != "数值输入":
                    checks.append(_check("pointLimits", expected[key], None, False,
                                         "point limits on a readout are not runtime input constraints"))
                else:
                    checks.append(_check(key, expected[key], actual.get(key)))
        for key in ("span", "decimals"):
            if key in expected:
                value = (1 if key == "span" else 0) if bit else actual.get(key)
                checks.append(_check(key, expected[key], value, reason="derived from BOOL type" if bit else None))
        if "access" in expected:
            checks.append(_check("pointAccess", expected["access"], None, False,
                                 "point capability is not the widget's runtime write permission"))
        checks.append(_check("controlWritable", kind in ("数值输入", "点动", "置位", "复位", "切换"),
                             actual.get("writable")))
        if kind in ("点动", "置位", "复位", "切换"):
            for key in ("device", "area", "address"):
                checks.append(_check("readBinding." + key, expected.get(key), actual.get("readBinding", {}).get(key)))
    for key in ("target", "macro", "sampleIndex"):
        if key in expected:
            checks.append(_check(key, expected[key], actual.get(key)))
    if "trendName" in expected:
        checks.append(_check("samplingName", expected["trendName"], actual.get("samplingName")))
    if "scale" in expected:
        checks.append(_check("scale", expected["scale"], None, False, "SG axis range not qualified by this reader"))
    if expected.get("text"):
        states = actual.get("textStates")
        checks.append(_check("text", expected["text"], states[0]["text"] if states else None,
                             bool(states), None if states else "no decoded visible caption for this record"))
    if expected.get("style"):
        states = actual.get("textStates", [])
        for key, value in expected["style"].items():
            decoded_key = {"字号": "fontSize", "文字色": "color"}.get(key)
            decoded = states[0].get(decoded_key) if states and decoded_key else None
            checks.append(_check("style." + key, value, decoded, decoded is not None,
                                 None if decoded is not None else "style field is not decoded"))
    known = {"kind", "rect", "key", "point", "text", "device", "area", "address", "dataType",
             "limits", "engineering", "span", "decimals", "access", "target", "macro",
             "sampleIndex", "trendName", "scale", "style", "alarm","nativePictureHashes","drawing","layer","condition"}
    if "nativePictureHashes" in expected:
        checks.append(_check("nativePictureHashes",expected["nativePictureHashes"],[s["sha256"] for s in actual.get("pictureStates",[])],
            actual.get("recordTag") in ("TS","BL") or "pictureStates" in actual,"actual runtime object picture reference, not a byte-presence check"))
    for key in set(expected) - known:
        checks.append(_check(key, expected[key], None, False, "unrecognized per-object expectation"))
    if "alarm" in expected:
        checks.append(_check("alarmRole", expected["alarm"], bool(actual.get("alarmCategories"))))
    return _finish(checks)


def _compare(layout, windows, features, items):
    outcomes, count_checks = [], []
    windows_by_id = {w["id"]: w for w in windows}
    control_items = {(v["window"], v["ordinal"]): v for v in items if v["category"] == "control"}
    for page in layout["pages"]:
        win = windows_by_id.get(page["id"])
        if win is None:
            check = _finish([_check("window", page["id"], None)])
            items.append(dict(category="comparison", expected=page, actual=None, layoutCheck=check))
            outcomes.append(check)
            continue
        page_checks = [_check("canvas", layout.get("canvas"), win["canvas"]),
                       _check("objectCount", len(page["objects"]), len(win["controls"]))]
        win["layoutCheck"] = _finish(page_checks)
        window_item = next((v for v in items if v["category"] == "windows" and v["window"] == page["id"]), None)
        if window_item is not None:
            window_item.update(layoutCheck=win["layoutCheck"],
                               expected=dict(id=page["id"], title=page.get("title"), canvas=layout.get("canvas")))
        outcomes.append(win["layoutCheck"])
        for index, (expected, actual) in enumerate(zip_longest(page["objects"], win["controls"])):
            check = _object_check(expected, actual)
            item = control_items.get((page["id"], index))
            if item is None:
                item = dict(category="comparison", window=page["id"], ordinal=index, actual=None)
                items.append(item)
            item.update(expected=expected, layoutCheck=check)
            outcomes.append(check)
    for section, keys in (("macros", ("id", "name", "body")),
                          ("alarms", ("device", "area", "address", "condition", "threshold", "level", "category", "message")),
                          ("sampling", ("name", "device", "area", "address", "dataType", "periodMs", "historyFile"))):
        if section not in layout:
            continue
        expected_rows, actual_rows = layout[section], features.get(section, [])
        count_check = _finish([_check(section + ".count", len(expected_rows), len(actual_rows))])
        count_checks.extend(count_check["checks"])
        outcomes.append(count_check)
        for index, (expected, actual) in enumerate(zip_longest(expected_rows, actual_rows)):
            checks = []
            if expected is None or actual is None:
                checks.append(_check("presence", expected is not None, actual is not None))
            else:
                for key in keys:
                    if key not in expected:
                        checks.append(_check(key, None, actual.get(key), False, "required expected field absent"))
                        continue
                    e, a = expected[key], actual.get("sourceText" if key == "body" else key)
                    if key == "body":
                        if not isinstance(e, str):
                            checks.append(_check(key, e, None, False, "expected macro body must be text"))
                            continue
                        e, a = e.replace("\r\n", "\n").strip(), (a or "").replace("\r\n", "\n").strip()
                    checks.append(_check(key, e, a))
                if section == "sampling" and "saveDays" in expected:
                    checks.append(_check("saveDays", expected["saveDays"], None, False,
                                         "storage bytes are decoded but retention days are not established"))
            check = _finish(checks)
            target = next((v for v in items if v["category"] == section and v.get("ordinal") == index), None)
            if target is None:
                target = dict(category="comparison", section=section, ordinal=index, actual=None)
                items.append(target)
            target.update(expected=expected, layoutCheck=check)
            outcomes.append(check)
    counts = Counter(c["status"] for o in outcomes for c in o["checks"])
    return dict(status="mismatch" if counts["mismatch"] else "partial" if counts["unsupported"] else "matched",
                matchedFields=counts["matched"], mismatchedFields=counts["mismatch"],
                unsupportedFields=counts["unsupported"], expectedObjects=sum(len(p["objects"]) for p in layout["pages"]),
                supportedFieldsMatch=counts["mismatch"] == 0, coverageComplete=counts["unsupported"] == 0,
                sectionCounts=count_checks,
                identity="layout keys and point labels stay under expected; no runtime identity is inferred from them",
                notCompared=["recipe rows and device endpoints: no such expectations in review/1.3 layout",
                             "machine behavior, chart pixels, sampling timing, history persistence, macro execution"])


def inspect(args):
    """Read actual CXOB records, optionally compare the full reviewed model."""
    if not isinstance(args, dict) or "runtime" not in args or set(args) - {"runtime", "layout", "query", "limit", "offset"}:
        raise ValueError("runtime required; optional layout, query, limit, offset")
    if not isinstance(args["runtime"], (str, Path)) or not str(args["runtime"]):
        raise ValueError("runtime must be a CXOB path")
    if args.get("layout") is not None and not isinstance(args["layout"], (str, Path)):
        raise ValueError("layout must be a reviewed JSON path")
    query, limit, offset = args.get("query", ""), args.get("limit", 50), args.get("offset", 0)
    if not isinstance(query, str) or len(query) > 500 or type(limit) is not int or not 1 <= limit <= 200 or type(offset) is not int or offset < 0:
        raise ValueError("query must be text; limit 1..200; offset >=0")
    layout, layout_sha = _load_layout(args["layout"]) if args.get("layout") is not None else (None, None)
    try:
        data, metadata = records.archive(args["runtime"])
    except (tarfile.TarError, EOFError, UnicodeError) as exc:
        raise ValueError("unsupported or damaged CXOB archive") from exc
    sections, problems, features, items = {}, [], {}, []
    def section(name, fn):
        try:
            value = fn()
            sections[name] = dict(status="decoded", count=len(value))
            return value
        except (ValueError, UnicodeError, IndexError) as exc:
            sections[name] = dict(status="unsupported", reason=str(exc))
            problems.append(dict(section=name, reason=str(exc)))
            return []
    try:
        devs, recipe_start = records.devices(data)
        sections["devices"] = dict(status="decoded", count=len(devs))
    except (ValueError, UnicodeError) as exc:
        devs, recipe_start = [], None
        sections["devices"] = dict(status="unsupported", reason=str(exc))
        problems.append(dict(section="devices", reason=str(exc)))
    resources = section("resources", lambda: records.assets(data))
    if resources:
        sections["resources"]["status"] = "indexed-not-all-resource-payloads-decoded"
    selected = {p["id"] for p in layout["pages"]} if layout else None
    windows = section("windows", lambda: records.windows(data, devs, resources, selected))
    features["macros"] = section("macros", lambda: records.macros(data))
    features["recipes"] = section("recipes", lambda: records.recipes(data, recipe_start))
    features["sampling"] = section("sampling", lambda: sampling.decode(data, devs))
    features["alarms"] = section("alarms", lambda: records.alarms(data, devs, resources))
    sections["windows"].update(selectedCount=sum(w["status"] != "not-selected" for w in windows),
                               decodedCount=sum(w["status"] == "decoded" for w in windows))
    if any(w["status"] == "partial" for w in windows):
        sections["windows"]["status"] = "partial"
    for device in devs:
        items.append(dict(category="devices", actual=device))
        if device.get("endpointStatus") == "unsupported":
            sections["devices"]["status"] = "partial"
            problems.append(dict(section="devices", reason=device["reason"], slot=device["slot"]))
    ids = {w["id"] for w in windows}
    for win in windows:
        if win["status"] == "not-selected":
            continue
        public_window = {k: v for k, v in win.items() if k != "controls"}
        items.append(dict(category="windows", window=win["id"], actual=public_window))
        if win["status"] != "decoded":
            problems.append(dict(section="windows", window=win["id"], reason="child stream has unsupported records or boundaries"))
        for ordinal, obj in enumerate(win["controls"]):
            if obj.get("kind") == "指示灯" and obj.get("deviceSlot") == 0 and obj.get("area") == "LB":
                obj["alarmCategories"] = [a["category"] for a in features["alarms"]
                                          if obj["address"] == 12400 + a["category"]]
            if obj.get("kind") == "趋势图":
                index = obj["sampleIndex"]
                if 0 <= index < len(features["sampling"]):
                    obj["samplingName"] = features["sampling"][index]["name"]
                else:
                    problems.append(dict(section="controls", offset=obj["recordOffset"], reason="chart sampling reference out of range"))
            if obj.get("kind") == "换页" and obj["target"] not in ids:
                problems.append(dict(section="controls", offset=obj["recordOffset"], reason="navigation target window absent"))
            if obj.get("kind") == "执行宏" and obj["macro"] >= len(features["macros"]):
                problems.append(dict(section="controls", offset=obj["recordOffset"], reason="macro key refers outside embedded source directory"))
            items.append(dict(category="control", window=win["id"], ordinal=ordinal, actual=obj))
    for name, values in features.items():
        items.extend(dict(category=name, ordinal=i, actual=value) for i, value in enumerate(values))
    comparison = _compare(layout, windows, features, items) if layout else dict(status="not-requested")
    status = "mismatch" if comparison["status"] == "mismatch" else "partial" if problems or comparison["status"] == "partial" else "decoded" if not layout else "matched"
    filtered = [item for item in items if query.casefold() in json.dumps(item, ensure_ascii=False).casefold()]
    return dict(schema="weintek-runtime-inspection/1", ok=status in ("decoded", "matched"), status=status,
                **metadata, layoutSha256=layout_sha, sections=sections, comparison=comparison,
                layoutAuthenticityVerified=False,
                scope="reviewed windows only" if layout else "all recognized runtime windows",
                problems=problems, totalItems=len(items), totalMatches=len(filtered), offset=offset, limit=limit,
                nextOffset=offset + limit if offset + limit < len(filtered) else None,
                items=filtered[offset:offset + limit], guiUsed=False, deviceActions=False,
                limitations=["supported public record profile only; not a universal CXOB decoder",
                             "source identifiers under expected are not decoded runtime facts",
                             "decoded configuration is not live machine or UI behavior verification"])


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("runtime")
    parser.add_argument("--layout")
    parser.add_argument("--query", default="")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    try:
        report = inspect(vars(args))
    except (ValueError, OSError) as error:
        parser.exit(2, str(error) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    if not report["ok"]:
        parser.exit(1)
