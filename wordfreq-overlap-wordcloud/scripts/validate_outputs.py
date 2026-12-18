#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 8: validate outputs and write validation_report.json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import load_config, output_dir, read_json, resolve_path, write_json


def check(cond, msg, errors):
    if not cond:
        errors.append(msg)


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate pipeline outputs.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--data", default=None)
    args = parser.parse_args()

    cfg, base = load_config(args.config)
    out = output_dir(cfg, base)
    errors, warnings = [], []

    freq_path = out / "mechanical_frequency.json"
    check(freq_path.is_file(), f"missing {freq_path}", errors)
    valid = {"status": "ok", "errors": errors, "warnings": warnings}
    if freq_path.is_file():
        freq = read_json(freq_path)
        s = freq["summary"]
        check(s["tokens_a"] > 0 and s["tokens_b"] > 0, "effective token count is zero", errors)
        check(len(freq.get("rows", [])) > 0, "mechanical_frequency.json has no rows", errors)
        for r in freq.get("rows", [])[:2000]:
            check(r["count_a"] >= 0 and r["count_b"] >= 0, f"negative count for {r.get('word')}", errors)
            if r["count_a"] and r["count_b"]:
                check(r["overlap"] is True, f"overlap flag mismatch for {r['word']}", errors)
        valid["mechanical_summary"] = {k: s[k] for k in ("tokens_a", "tokens_b", "vocab_a", "vocab_b", "intersection", "union", "jaccard")}

    candidates_path = out / "mechanical_candidates.json"
    if candidates_path.is_file():
        cand = read_json(candidates_path)
        valid["candidates"] = cand.get("candidate_count")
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
        candidates = [out / f"chart_data_{sel_cfg.get('count_mode', 'concept')}.json", out / "chart_data_concept.json", out / "chart_data_no_audit.json", out / "chart_data_surface.json"]
        chart_path = next((p for p in candidates if p.is_file()), None)
    if chart_path is None or not chart_path.is_file():
        errors.append("no chart_data_*.json found")
    else:
        chart = read_json(chart_path)
        meta = chart.get("meta", {})
        valid["chart_data"] = str(chart_path)
        valid["count_mode"] = meta.get("count_mode")
        valid["semantic_audit"] = meta.get("semantic_audit")
        sel_cfg = cfg.get("selection", {}) or {}
        lim = {"left": int(sel_cfg.get("unique_each", 50)), "overlap": int(sel_cfg.get("overlap", 40)), "right": int(sel_cfg.get("unique_each_b", sel_cfg.get("unique_each", 50)))}
        for region in ("left", "overlap", "right"):
            rows = chart.get(region, [])
            check(len(rows) <= lim[region], f"{region} exceeds selection limit {lim[region]}", errors)
            words = [r["word"] for r in rows]
            check(len(words) == len(set(words)), f"duplicate words in {region}", errors)
            rates = [float(r["rate"]) for r in rows]
            check(rates == sorted(rates, reverse=True), f"{region} is not sorted by rate descending", errors)
            if region == "left":
                check(all(r["count_a"] > 0 and r["count_b"] == 0 for r in rows), "left region contains non-unique counts", errors)
            if region == "right":
                check(all(r["count_b"] > 0 and r["count_a"] == 0 for r in rows), "right region contains non-unique counts", errors)
            if region == "overlap":
                check(all(r["count_a"] > 0 and r["count_b"] > 0 for r in rows), "overlap region contains non-overlap words", errors)
                check(all("/" in str(r["count_text"]) for r in rows), "overlap count_text must be a/b per-1000 ratio", errors)
            check(all(r.get("count_text") not in (None, "") for r in rows), f"{region} row missing count_text", errors)
        valid["regions"] = {k: len(chart.get(k, [])) for k in ("left", "overlap", "right")}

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
        warnings.append("render_report.json missing (run render_venn_cloud.py)")

    manifest_path = out / "structure_manifest.json"
    if manifest_path.is_file():
        manifest = read_json(manifest_path)
        check(manifest.get("analysis_scope") == "per_article_separate",
              "structure manifest is not marked per_article_separate", errors)
        valid["structure_manifest"] = manifest.get("articles", [])
        art_list = manifest.get("articles", [])
        check(isinstance(art_list, list) and len(art_list) >= 1, "structure manifest has no articles", errors)
        for art in art_list:
            aid = art.get("article_id", "")
            art_dir = out / str(art.get("directory", f"structure_{aid}"))
            st_path = art_dir / "structure_analysis.json"
            check(st_path.is_file(), f"missing per-article structure analysis: {st_path}", errors)
            if not st_path.is_file():
                continue
            st = read_json(st_path)
            sm = st.get("meta", {})
            check(sm.get("article_id") == aid, f"structure article_id mismatch for {aid}", errors)
            check(sm.get("source_terms", 0) > 0, f"structure analysis has no source terms for {aid}", errors)
            check(sm.get("source_mode") == manifest.get("source_mode", ""), f"structure source_mode mismatch for {aid}", errors)
            check(isinstance(st.get("combination_pairs"), list), f"structure missing combination_pairs for {aid}", errors)
            concept = st.get("concept_structure", {})
            check(isinstance(concept.get("nodes"), list) and len(concept.get("nodes", [])) == sm.get("source_terms", -1),
                  f"structure concept nodes do not match source terms for {aid}", errors)
            check(isinstance(concept.get("edges"), list), f"structure missing concept edges for {aid}", errors)
            check(isinstance(concept.get("clusters"), list), f"structure missing concept clusters for {aid}", errors)

    if errors:
        valid["status"] = "failed"
    write_json(out / "validation_report.json", valid)
    print(json.dumps(valid, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()