#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unified Step 3: finalize all per-article outputs, then add the overlap chart if 2 articles.

Per-article outputs (single wordcloud + structure analysis + figures) are produced by the
exact same single-article scripts whether the config has 1 or 2 articles. For 2 articles,
the overlap chart is built in a separate `overlap/` directory on top; it never changes the
per-article results.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from unified_common import load_unified_config, output_root

SCRIPT_DIR = Path(__file__).resolve().parent


def norm(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def sentence_evidence(text: str, term: str) -> str:
    parts = [p.strip() for p in re.split(r"(?<=[。！？!?；;\n])", text) if p.strip()]
    nt = norm(term)
    hits = [p for p in parts if nt in norm(p)]
    return min(hits, key=len) if hits else ""


def run(cmd: list[str], cwd: Path) -> None:
    proc = subprocess.run(cmd, cwd=str(cwd), text=True)
    if proc.returncode != 0:
        raise SystemExit(proc.returncode)


def combine_overlap_audit(cfg, out, odir) -> None:
    articles = cfg["articles"]
    ida, idb = str(articles[0]["id"]), str(articles[1]["id"])
    ta = (out / "articles" / ida / f"cleaned_{ida}.txt").read_text(encoding="utf-8")
    tb = (out / "articles" / idb / f"cleaned_{idb}.txt").read_text(encoding="utf-8")
    nta, ntb = norm(ta), norm(tb)

    audits = {}
    for aid in (ida, idb):
        p = out / "articles" / aid / "llm_audit.json"
        if not p.is_file():
            raise SystemExit(f"ERROR: missing {p}; write LLM audit for article {aid} first")
        data = json.loads(p.read_text(encoding="utf-8"))
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise SystemExit(f"ERROR: {p} must contain an items array")
        audits[aid] = {str(x.get("word", "")).strip(): x for x in items if isinstance(x, dict) and x.get("word")}

    unified_path = odir / "unified_candidates.json"
    if not unified_path.is_file():
        raise SystemExit("ERROR: overlap/unified_candidates.json missing; run merge_unified_articles.py first")
    unified = json.loads(unified_path.read_text(encoding="utf-8")).get("candidates", [])

    merged_items = []
    for row in unified:
        word = str(row["word"])
        a_item = audits[ida].get(word, {})
        b_item = audits[idb].get(word, {})
        decs = [x.get("decision") for x in (a_item, b_item) if x.get("decision")]
        if "keep" in decs:
            decision = "keep"
        elif any(d in ("review", "unreviewed") for d in decs) or not decs:
            decision = "review" if decs else "unreviewed"
        else:
            decision = "exclude"
        if decision not in ("keep", "exclude", "review"):
            decision = "review"

        def evidence_for(item, text, ntext):
            if norm(word) not in ntext:
                return ""
            ev = str(item.get("evidence", "") or "").strip()
            if ev and norm(ev) in ntext:
                return ev
            return sentence_evidence(text, word)

        canonical = ""
        for item in (a_item, b_item):
            c = str(item.get("canonical", "") or "").strip()
            if c and (norm(c) in nta or norm(c) in ntb):
                canonical = c
                break
        category = next((str(x.get("category", "")) for x in (a_item, b_item) if x.get("category")), "")
        reason = next((str(x.get("reason", "")) for x in (a_item, b_item) if x.get("reason")), "")
        relation = next((str(x.get("relation", "")) for x in (a_item, b_item) if x.get("relation")), "none") or "none"
        merged_items.append({
            "word": word,
            "decision": decision,
            "category": category,
            "reason": reason,
            "evidence_a": evidence_for(a_item, ta, nta),
            "evidence_b": evidence_for(b_item, tb, ntb),
            "canonical": canonical,
            "relation": relation,
        })

    (odir / "llm_audit.json").write_text(
        json.dumps({"note": "由两篇各自审计结果合并；任一篇保留则保留，两篇均剔除则剔除，证据分别取对应文章。",
                    "items": merged_items}, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Finalize unified single/pair outputs.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--no-audit", action="store_true", help="Use mechanical baseline without semantic audit")
    args = parser.parse_args()

    cfg, base = load_unified_config(args.config)
    out = output_root(cfg, base)
    mode = (cfg.get("selection", {}) or {}).get("count_mode", "concept")
    articles = cfg["articles"]
    summary = {"mode": "pair" if len(articles) == 2 else "single", "semantic_audit": not args.no_audit, "articles": [], "overlap": None}

    for art in articles:
        aid = str(art["id"])
        adir = out / "articles" / aid
        cfg_single = str(adir / "config_single.json")
        if args.no_audit:
            run([sys.executable, str(SCRIPT_DIR / "build_single_chart_data.py"), "--config", cfg_single, "--no-audit"], adir)
        else:
            run([sys.executable, str(SCRIPT_DIR / "build_single_chart_data.py"), "--config", cfg_single, "--mode", mode], adir)
        run([sys.executable, str(SCRIPT_DIR / "render_single_cloud.py"), "--config", cfg_single], adir)
        run([sys.executable, str(SCRIPT_DIR / "analyze_single_structure.py"), "--config", cfg_single], adir)
        run([sys.executable, str(SCRIPT_DIR / "render_structure_figures.py"), "--config", cfg_single], adir)
        run([sys.executable, str(SCRIPT_DIR / "validate_single_outputs.py"), "--config", cfg_single], adir)
        chart_name = "chart_data_single_no_audit.json" if args.no_audit else f"chart_data_single_{mode}.json"
        chart = json.loads((adir / chart_name).read_text(encoding="utf-8"))
        summary["articles"].append({
            "article_id": aid,
            "dir": str(adir),
            "single_wordcloud_png": str(adir / "single_wordcloud.png"),
            "single_wordcloud_html": str(adir / "single_wordcloud.html"),
            "structure_dir": str(adir / f"structure_{aid}"),
            "selected_words": len(chart.get("words", [])),
            "audit_stats": chart.get("meta", {}).get("summary", {}).get("audit_stats", {}),
            "structure_figures": [
                str(adir / f"structure_{aid}" / name)
                for name in ("structure_concept_map.png", "structure_cooccurrence_matrix.png",
                             "structure_core_periphery.png", "structure_combinations.png")
            ],
        })

    if len(articles) == 2:
        odir = out / "overlap"
        cfg_overlap = str(odir / "config.json")
        if args.no_audit:
            run([sys.executable, str(SCRIPT_DIR / "build_chart_data.py"), "--config", cfg_overlap, "--no-audit"], odir)
        else:
            combine_overlap_audit(cfg, out, odir)
            run([sys.executable, str(SCRIPT_DIR / "build_chart_data.py"), "--config", cfg_overlap, "--mode", mode], odir)
        run([sys.executable, str(SCRIPT_DIR / "render_venn_cloud.py"), "--config", cfg_overlap], odir)
        run([sys.executable, str(SCRIPT_DIR / "validate_outputs.py"), "--config", cfg_overlap], odir)
        summary["overlap"] = {
            "dir": str(odir),
            "venn_wordcloud_png": str(odir / "venn_wordcloud.png"),
            "venn_wordcloud_html": str(odir / "venn_wordcloud.html"),
        }

    (out / "unified_report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"unified finalize done: mode={summary['mode']} articles={len(articles)}")
    for item in summary["articles"]:
        print(f"  - [{item['article_id']}] words={item['selected_words']} -> {item['dir']}")
    if summary["overlap"]:
        print(f"  - overlap -> {summary['overlap']['dir']}")
    print(f"wrote: {out / 'unified_report.json'}")


if __name__ == "__main__":
    main()