# Source: pcyamzguy12138/weintek-hmi-mcp
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PIL import Image


def _record_score(record: dict[str, Any]) -> tuple[int, int, int, int, int]:
    screenshot = Path(str(record.get("screenshot_path", "")))
    return (
        int(bool(record.get("ok"))),
        int(screenshot.is_file()),
        int(bool(record.get("ocr"))),
        int(record.get("object_inventory_status") == "exact_object_list"),
        int(record.get("object_count", 0)),
    )


def _box_bounds(box: list[list[float]]) -> tuple[float, float, float, float]:
    xs = [float(point[0]) for point in box]
    ys = [float(point[1]) for point in box]
    return min(xs), min(ys), max(xs), max(ys)


def _overlap_ratio(
    left: tuple[float, float, float, float],
    right: tuple[float, float, float, float],
) -> float:
    intersection_width = max(0.0, min(left[2], right[2]) - max(left[0], right[0]))
    intersection_height = max(0.0, min(left[3], right[3]) - max(left[1], right[1]))
    intersection = intersection_width * intersection_height
    if intersection <= 0:
        return 0.0
    left_area = max(1.0, (left[2] - left[0]) * (left[3] - left[1]))
    right_area = max(1.0, (right[2] - right[0]) * (right[3] - right[1]))
    return intersection / min(left_area, right_area)


def analyze_easybuilder_window_layout(
    audit_paths: list[Path],
    out_dir: Path,
    *,
    business_window_ids: list[int] | None = None,
    edge_margin_px: int = 8,
    overlap_ratio: float = 0.2,
) -> dict[str, Any]:
    """Merge EasyBuilder window audits and flag measurable layout risks."""
    if not audit_paths:
        raise ValueError("audit_paths must not be empty")
    if not 0 <= edge_margin_px <= 100:
        raise ValueError("edge_margin_px must be between 0 and 100")
    if not 0.05 <= overlap_ratio <= 1.0:
        raise ValueError("overlap_ratio must be between 0.05 and 1.0")

    resolved_paths = [Path(path).resolve() for path in audit_paths]
    for path in resolved_paths:
        if not path.is_file():
            raise FileNotFoundError(path)
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    merged: dict[int, dict[str, Any]] = {}
    source_projects: set[str] = set()
    all_sources_unchanged = True
    for path in resolved_paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("source_project"):
            source_projects.add(str(data["source_project"]))
        all_sources_unchanged = all_sources_unchanged and bool(data.get("source_unchanged"))
        for raw_record in data.get("windows", []):
            record = dict(raw_record)
            window_id = int(record["window_id"])
            record["audit_source"] = str(path)
            existing = merged.get(window_id)
            if existing is None or _record_score(record) > _record_score(existing):
                merged[window_id] = record

    if business_window_ids is None:
        if __package__:from . import engine,native
        else:import engine,native
        available={wid for p in engine.profiles().values() for wid in native.window_ids(p,p["maxPages"])}
        business_ids = set(merged) & available
    else:
        business_ids = {int(window_id) for window_id in business_window_ids}

    windows = []
    for window_id in sorted(merged):
        record = merged[window_id]
        screenshot_path = Path(str(record.get("screenshot_path", "")))
        metrics: dict[str, Any] = {
            "window_id": window_id,
            "display_id": f"{window_id:04d}",
            "title": record.get("title", ""),
            "business_window": window_id in business_ids,
            "screenshot_path": str(screenshot_path) if screenshot_path else "",
            "object_count": int(record.get("object_count", 0)),
            "object_inventory_status": record.get("object_inventory_status", "not_collected"),
            "type_counts": record.get("type_counts", {}),
            "source_audit": record.get("audit_source"),
        }
        issues = []
        if not screenshot_path.is_file():
            issues.append("missing_screenshot")
            metrics.update(
                {
                    "image_size": None,
                    "ocr_text_count": 0,
                    "edge_text_count": 0,
                    "overlap_pair_count": 0,
                }
            )
        else:
            with Image.open(screenshot_path) as image:
                width, height = image.size
            ocr = record.get("ocr") or {}
            texts = [str(item) for item in ocr.get("texts", [])]
            boxes = ocr.get("boxes", [])
            bounded = []
            edge_texts = []
            for index, box in enumerate(boxes):
                if not box:
                    continue
                bounds = _box_bounds(box)
                bounded.append((index, bounds))
                if (
                    bounds[0] <= edge_margin_px
                    or bounds[1] <= edge_margin_px
                    or bounds[2] >= width - edge_margin_px
                    or bounds[3] >= height - edge_margin_px
                ):
                    edge_texts.append(texts[index] if index < len(texts) else "")
            overlap_pairs = []
            for left_index in range(len(bounded)):
                for right_index in range(left_index + 1, len(bounded)):
                    ratio = _overlap_ratio(bounded[left_index][1], bounded[right_index][1])
                    if ratio >= overlap_ratio:
                        left_text = texts[bounded[left_index][0]] if bounded[left_index][0] < len(texts) else ""
                        right_text = texts[bounded[right_index][0]] if bounded[right_index][0] < len(texts) else ""
                        overlap_pairs.append(
                            {
                                "left": left_text,
                                "right": right_text,
                                "ratio": round(ratio, 3),
                            }
                        )
            metrics.update(
                {
                    "image_size": [width, height],
                    "ocr_text_count": len(texts),
                    "edge_text_count": len(edge_texts),
                    "edge_texts": edge_texts[:20],
                    "overlap_pair_count": len(overlap_pairs),
                    "overlap_pairs": overlap_pairs[:20],
                }
            )
            if edge_texts:
                issues.append("text_near_canvas_edge")
            if overlap_pairs:
                issues.append("ocr_box_overlap")

        object_count = metrics["object_count"]
        if object_count >= 150:
            issues.append("very_high_object_density")
        elif object_count >= 80:
            issues.append("high_object_density")
        elif object_count >= 60:
            issues.append("elevated_object_density")
        if metrics["object_inventory_status"] == "not_collected":
            issues.append("object_inventory_not_collected")

        risk_score = 0
        risk_score += 3 if object_count >= 150 else 2 if object_count >= 100 else 1 if object_count >= 60 else 0
        risk_score += min(3, int(metrics.get("edge_text_count", 0)))
        risk_score += min(3, int(metrics.get("overlap_pair_count", 0)))
        if "missing_screenshot" in issues:
            risk_score += 5
        metrics["risk_score"] = risk_score
        metrics["severity"] = (
            "high"
            if risk_score >= 6 or object_count >= 150
            else "medium"
            if risk_score >= 3
            else "low"
        )
        metrics["issues"] = issues
        windows.append(metrics)

    business_windows = [item for item in windows if item["business_window"]]
    high_risk = [item["window_id"] for item in business_windows if item["severity"] == "high"]
    medium_risk = [item["window_id"] for item in business_windows if item["severity"] == "medium"]
    result = {
        "ok": bool(windows) and all(item["image_size"] for item in windows),
        "audit_paths": [str(path) for path in resolved_paths],
        "source_projects": sorted(source_projects),
        "all_sources_unchanged": all_sources_unchanged,
        "window_count": len(windows),
        "business_window_count": len(business_windows),
        "high_risk_business_window_ids": high_risk,
        "medium_risk_business_window_ids": medium_risk,
        "exact_object_total": sum(item["object_count"] for item in windows),
        "windows": windows,
    }
    result_path = out_dir / "easybuilder_window_layout_audit.json"
    report_path = out_dir / "easybuilder_window_layout_audit.md"
    result["result_path"] = str(result_path)
    result["report_path"] = str(report_path)
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# EasyBuilder Window Layout Audit",
        "",
        f"- Windows: `{result['window_count']}`",
        f"- Business windows: `{result['business_window_count']}`",
        f"- Exact object IDs: `{result['exact_object_total']}`",
        f"- Source hashes unchanged: `{result['all_sources_unchanged']}`",
        "",
        "| Window | Title | Objects | OCR | Edge | Overlap | Risk | Issues |",
        "|---:|---|---:|---:|---:|---:|---|---|",
    ]
    for item in windows:
        if not item["business_window"]:
            continue
        lines.append(
            "| {display_id} | {title} | {objects} | {ocr} | {edge} | {overlap} | {severity} | {issues} |".format(
                display_id=item["display_id"],
                title=str(item["title"]).replace("|", "\\|"),
                objects=item["object_count"],
                ocr=item["ocr_text_count"],
                edge=item["edge_text_count"],
                overlap=item["overlap_pair_count"],
                severity=item["severity"],
                issues=", ".join(item["issues"]),
            )
        )
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        key: result[key]
        for key in (
            "ok",
            "window_count",
            "business_window_count",
            "high_risk_business_window_ids",
            "medium_risk_business_window_ids",
            "exact_object_total",
            "all_sources_unchanged",
            "result_path",
            "report_path",
        )
    }
