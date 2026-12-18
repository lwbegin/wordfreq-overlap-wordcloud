#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-article Step 8: validate outputs and write validation_report.json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from single_common import load_single_config, read_json, resolve_path, single_output_dir, write_json


def check(cond, msg, errors):
    if not cond:
        errors.append(msg)


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate single-article pipeline outputs.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--data", default=None)
    args = parser.parse_args()

    cfg, base = load_single_config(args.config)
    out = single_output_dir(cfg, base)
    errors, warnings = [], []

    freq_path = out / "mechanical_frequency.json"
    check(freq_path.is_file(), f"missing {freq_path}", errors)
    valid = {"status": "ok", "errors": errors, "warnings": warnings}
    if freq_path.is_file():
        freq = read_json(freq_path)
        s = freq["summary"]
        check(s["tokens"] > 0, "effective token count is zero", errors)
        check(len(freq.get("rows", [])) > 0, "mechanical_frequency.json has no rows", errors)
        for r in freq.get("rows", [])[:2000]:
            check(r["count"] >= 0, f"negative count for {r.get('word')}", errors)
        valid["mechanical_summary"] = {k: s[k] for k in ("tokens", "vocab")}

    candidates_path = out / "mechanical_candidates.json"
    if candidates_path.is_file():
        valid["candidates"] = read_json(candidates_path).get("candidate_count")
    else:
        warnings.append("mechanical_candidates.json missing")

    unified_path = out / "unified_candidates.json"
    if unified_path.is_file():
        unified = read_json(unified_path)
        meta_u = unified.get("meta", {})
        valid["unified_candidates"] = meta_u
        check(meta_u.get("candidate_count", 0) > 0, "unified_candidates.json has no candidates", errors)
        rows_u = unified.get("candidates", [])
        check(any(r.get("source_llm") for r in rows_u), "unified candidates contain no LLM-channel terms", errors)
        check(any(r.get("source_mechanical") for r in rows_u), "unified candidates contain no mechanical-channel terms", errors)

    chart_path = resolve_path(base, args.data) if args.data else None
    if chart_path is None:
        sel_cfg = cfg.get("selection", {}) or {}
        mode = sel_cfg.get("count_mode", "concept")
        candidates = [out / f"chart_data_single_{mode}.json", out / "chart_data_single_concept.json",
                      out / "chart_data_single_no_audit.json", out / "chart_data_single_surface.json"]
        chart_path = next((p for p in candidates if p.is_file()), None)
    if chart_path is None or not chart_path.is_file():
        errors.append("no chart_data_single_*.json found")
    else:
        chart = read_json(chart_path)
        meta = chart.get("meta", {})
        valid["chart_data"] = str(chart_path)
        valid["count_mode"] = meta.get("count_mode")
        valid["semantic_audit"] = meta.get("semantic_audit")
        lim = int((cfg.get("selection", {}) or {}).get("max_words", 80))
        rows = chart.get("words", [])
        check(len(rows) <= lim, f"words exceed selection limit {lim}", errors)
        words = [r["word"] for r in rows]
        check(len(words) == len(set(words)), "duplicate words in single cloud", errors)
        rates = [float(r["rate"]) for r in rows]
        check(rates == sorted(rates, reverse=True), "single cloud is not sorted by frequency descending", errors)
        check(all(r.get("count_text") not in (None, "") for r in rows), "single cloud row missing count_text", errors)
        valid["words_count"] = len(rows)

    report_path = out / "render_report.json"
    if report_path.is_file():
        rep = read_json(report_path)
        valid["render"] = rep
        check(rep.get("status") == "ok", f"render_report status={rep.get('status')}", errors)
        shot = rep.get("screenshot") or {}
        if shot:
            check(shot.get("domOverlapCount", 0) == 0, f"DOM text overlaps detected: {shot.get('domOverlapCount')}", errors)
            check(shot.get("wordCount", 0) > 0, "no word elements rendered", errors)
        png = rep.get("png")
        if png:
            check(Path(png).is_file(), f"PNG missing: {png}", errors)
    else:
        warnings.append("render_report.json missing (run render_single_cloud.py)")

    if errors:
        valid["status"] = "failed"
    write_json(out / "validation_report.json", valid)
    print(json.dumps(valid, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()