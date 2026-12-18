#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Per-article combination + concept structure analysis for the single-article pipeline.

Reads one article's single-wordcloud chart data (`chart_data_single_*.json`) and its
cleaned text; never mixes articles and never changes counts/audit decisions.
Outputs `<output_dir>/structure_<id>/...` and `<output_dir>/structure_manifest.json`.
"""

from __future__ import annotations

import argparse
import csv

from analyze_structure import analyze_article, split_sentences
from single_common import load_single_config, read_json, resolve_path, single_article, single_output_dir, write_json


def find_chart(out, cfg):
    mode = (cfg.get("selection", {}) or {}).get("count_mode", "concept")
    candidates = [
        out / f"chart_data_single_{mode}.json",
        out / f"chart_data_single_{'surface' if mode == 'concept' else 'concept'}.json",
        out / "chart_data_single_no_audit.json",
    ]
    for p in candidates:
        if p.is_file():
            return p
    raise SystemExit("ERROR: no chart_data_single_*.json found; build chart data first")


def main() -> None:
    parser = argparse.ArgumentParser(description="Per-article structure analysis for one article.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--data", default=None)
    args = parser.parse_args()

    cfg, base = load_single_config(args.config)
    out = single_output_dir(cfg, base)
    if args.data:
        chart_path = resolve_path(base, args.data)
        if not chart_path.is_file():
            raise SystemExit(f"ERROR: chart data not found: {chart_path}")
    else:
        chart_path = find_chart(out, cfg)
    chart = read_json(chart_path)
    words = chart.get("words", [])
    term_map = {}
    for row in words:
        w = str(row.get("word", "")).strip()
        if not w or w in term_map:
            continue
        term_map[w] = {"word": w, "zone": "single", "count": int(row.get("count", row.get("rate", 0)) or 0)}
    if not term_map:
        raise SystemExit("ERROR: chart data contains no selected terms")

    art = single_article(cfg)
    aid = str(art["id"])
    name = str(art.get("short_name") or art.get("author") or aid)
    text_path = out / f"cleaned_{aid}.txt"
    if not text_path.is_file():
        raise SystemExit(f"ERROR: cleaned text missing: {text_path}")
    sentences = split_sentences(text_path.read_text(encoding="utf-8"))
    if not sentences:
        raise SystemExit(f"ERROR: no sentences found for article {aid}")

    sc = cfg.get("structure", {}) or {}
    min_pair_count = max(1, int(sc.get("min_pair_count", 2)))
    min_edge_weight = max(1, int(sc.get("min_edge_weight", 2)))
    source_mode = chart.get("meta", {}).get("count_mode", "")

    result, fields = analyze_article(aid, name, term_map, sentences, min_pair_count, min_edge_weight)
    result["meta"]["source_mode"] = source_mode

    art_out = out / f"structure_{aid}"
    art_out.mkdir(parents=True, exist_ok=True)
    with (art_out / "combination_pairs.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields["pair_fields"])
        writer.writeheader()
        writer.writerows([{k: p.get(k, "") for k in fields["pair_fields"]} for p in result["combination_pairs"]])
    concept = result["concept_structure"]
    with (art_out / "concept_nodes.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields["node_fields"])
        writer.writeheader()
        writer.writerows([{k: n.get(k, "") for k in fields["node_fields"]} for n in concept["nodes"]])
    with (art_out / "concept_edges.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields["edge_fields"])
        writer.writeheader()
        writer.writerows([{k: e.get(k, "") for k in fields["edge_fields"]} for e in concept["edges"]])
    with (art_out / "concept_clusters.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields["cluster_fields"])
        writer.writeheader()
        writer.writerows([{k: c.get(k, "") for k in fields["cluster_fields"]} for c in concept["clusters"]])
    write_json(art_out / "structure_analysis.json", result)

    sm = result["meta"]
    manifest = {
        "source_data": str(chart_path),
        "source_mode": source_mode,
        "analysis_scope": "per_article_separate",
        "articles": [{
            "article_id": aid,
            "article_name": name,
            "directory": art_out.name,
            "source_terms": sm["source_terms"],
            "total_sentences": sm["total_sentences"],
            "pair_count": sm["pair_count"],
            "graph_edge_count": sm["graph_edge_count"],
            "cluster_count": sm["cluster_count"],
            "multiword_cluster_count": sm["multiword_cluster_count"],
            "singleton_cluster_count": sm["singleton_cluster_count"],
            "modularity": sm["modularity"],
        }],
    }
    write_json(out / "structure_manifest.json", manifest)
    print(f"article={aid} terms={sm['source_terms']} sentences={sm['total_sentences']} "
          f"pairs={sm['pair_count']} edges={sm['graph_edge_count']} clusters={sm['cluster_count']} Q={sm['modularity']}")
    print(f"wrote: {art_out}")
    print(f"wrote: {out / 'structure_manifest.json'}")


if __name__ == "__main__":
    main()