#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Optional Step 11: combination structure and concept structure analysis.

This module is deliberately independent from the existing chart pipeline:
- it only reads chart_data_selected.json (or the explicit --data file);
- it never changes word counts, audit decisions, or chart data;
- it never adds words outside the selected chart vocabulary;
- all co-occurrence evidence is extracted deterministically from the cleaned texts.

Outputs:
- combination_pairs.csv
- concept_nodes.csv
- concept_edges.csv
- concept_clusters.csv
- structure_analysis.json
"""

from __future__ import annotations

import argparse
import csv
import math
import re
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from common import article_pair, load_config, output_dir, read_json, resolve_path, write_json


def split_sentences(text: str) -> list[str]:
    """Split cleaned Chinese text into sentence-like units."""
    parts = re.split(r"(?<=[。！？!?；;])|\n+", text)
    return [p.strip() for p in parts if len(p.strip()) >= 2]


def find_terms(sentence: str, sorted_terms: list[str]) -> list[tuple[int, str]]:
    """Find selected terms in one sentence using longest non-overlapping match.

    This prevents a shorter nested term (e.g. '培养') from being counted again
    when a longer selected term (e.g. '人才培养') occupies the same span.
    """
    occurrences = []
    for word in sorted_terms:
        start = 0
        while True:
            pos = sentence.find(word, start)
            if pos < 0:
                break
            occurrences.append((pos, pos + len(word), word))
            start = pos + max(1, len(word))
    occurrences.sort(key=lambda x: (x[0], -(x[1] - x[0]), x[2]))
    chosen = []
    last_end = -1
    seen = set()
    for start, end, word in occurrences:
        if start < last_end:
            continue
        chosen.append((start, word))
        last_end = end
        seen.add(word)
    return chosen


def load_chart_path(cfg: dict, base: Path, out: Path, explicit: str | None) -> Path:
    if explicit:
        p = resolve_path(base, explicit)
        if not p.is_file():
            raise SystemExit(f"ERROR: chart data not found: {p}")
        return p
    sel_cfg = cfg.get("selection", {}) or {}
    mode = sel_cfg.get("count_mode", "concept")
    candidates = [
        out / f"chart_data_{mode}.json",
        out / "chart_data_concept.json",
        out / "chart_data_no_audit.json",
        out / "chart_data_surface.json",
    ]
    for p in candidates:
        if p.is_file():
            return p
    raise SystemExit("ERROR: no chart_data_*.json found; run build_chart_data.py first")


def load_terms(chart: dict) -> dict[str, dict]:
    terms: dict[str, dict] = {}
    for zone in ("left", "overlap", "right"):
        for row in chart.get(zone, []):
            word = str(row.get("word", "")).strip()
            if not word:
                continue
            # A selected word should occur in only one zone; if duplicated, keep the richer row.
            if word in terms:
                continue
            terms[word] = {
                "word": word,
                "zone": zone,
                "count_a": int(row.get("count_a", 0)),
                "count_b": int(row.get("count_b", 0)),
                "per1000_a": float(row.get("per1000_a", 0)),
                "per1000_b": float(row.get("per1000_b", 0)),
                "rate": float(row.get("rate", 0)),
                "total": int(row.get("total", 0)),
            }
    return terms


def pair_stats(co: int, sf_i: int, sf_j: int, total_sentences: int) -> tuple[float, float, float]:
    """Return (pmi, npmi, dice) using sentence co-occurrence."""
    if co <= 0 or sf_i <= 0 or sf_j <= 0 or total_sentences <= 0:
        return 0.0, 0.0, 0.0
    p_ij = co / total_sentences
    p_i = sf_i / total_sentences
    p_j = sf_j / total_sentences
    pmi = math.log2(p_ij / (p_i * p_j))
    if p_ij >= 1.0:
        npmi = 1.0
    else:
        npmi = pmi / (-math.log2(p_ij))
    dice = 2 * co / (sf_i + sf_j)
    return round(pmi, 4), round(npmi, 4), round(dice, 4)


def greedy_modularity(nodes: list[str], edges: list[dict]) -> tuple[dict[str, str], list[dict]]:
    """Deterministic greedy modularity clustering on a weighted undirected graph."""
    if not nodes:
        return {}, []
    members: dict[str, list[str]] = {n: [n] for n in nodes}
    com_deg: dict[str, float] = {n: 0.0 for n in nodes}
    com_edges: dict[str, dict[str, float]] = {n: {} for n in nodes}
    total_weight = 0.0
    for e in edges:
        u, v, w = str(e["source"]), str(e["target"]), float(e["weight"])
        if u == v or w <= 0:
            continue
        com_edges[u][v] = com_edges[u].get(v, 0.0) + w
        com_edges[v][u] = com_edges[v].get(u, 0.0) + w
        com_deg[u] += w
        com_deg[v] += w
        total_weight += w
    if total_weight <= 0:
        return {n: "C1" for n in nodes}, [
            {"cluster_id": "C1", "size": len(nodes), "terms": sorted(nodes)}
        ]

    active = set(nodes)
    while True:
        best_delta = 1e-12
        best_pair = None
        seen = set()
        for c in list(active):
            for d, w in com_edges.get(c, {}).items():
                if d not in active or d == c:
                    continue
                key = (c, d) if c < d else (d, c)
                if key in seen:
                    continue
                seen.add(key)
                c1, c2 = key
                delta = w / total_weight - (com_deg[c1] * com_deg[c2]) / (2.0 * total_weight * total_weight)
                if delta > best_delta or (
                    abs(delta - best_delta) <= 1e-12 and (best_pair is None or key < best_pair)
                ):
                    best_delta = delta
                    best_pair = key
        if best_pair is None:
            break
        keep, drop = best_pair
        # merge drop into keep (keep is deterministic: the lexicographically smaller id)
        members[keep].extend(members.pop(drop))
        active.remove(drop)
        for nb, w in list(com_edges.get(drop, {}).items()):
            if nb == keep or nb not in active:
                continue
            com_edges[keep][nb] = com_edges[keep].get(nb, 0.0) + w
            com_edges[nb][keep] = com_edges[nb].get(keep, 0.0) + w
        for nb in list(com_edges.get(keep, {}).keys()):
            if nb == drop:
                com_edges[keep].pop(nb, None)
            else:
                com_edges[nb].pop(drop, None)
        com_edges.pop(drop, None)
        com_deg[keep] += com_deg.pop(drop)

    # Sort clusters by member count, then total degree, then first term.
    raw = []
    for cid, ms in members.items():
        raw.append({
            "members": sorted(ms),
            "weight": com_deg.get(cid, 0.0),
        })
    raw.sort(key=lambda x: (-len(x["members"]), -x["weight"], x["members"][0]))
    mapping = {}
    clusters = []
    for idx, item in enumerate(raw, 1):
        cid = f"C{idx}"
        for word in item["members"]:
            mapping[word] = cid
        clusters.append({"cluster_id": cid, "size": len(item["members"]), "terms": item["members"]})
    return mapping, clusters


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze combination and concept structure from selected chart words.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--data", default=None, help="chart_data JSON; defaults to selection.count_mode output")
    parser.add_argument("--output-name", default="structure_analysis.json")
    args = parser.parse_args()

    cfg, base = load_config(args.config)
    out = output_dir(cfg, base)
    chart_path = load_chart_path(cfg, base, out, args.data)
    chart = read_json(chart_path)
    terms = load_terms(chart)
    if not terms:
        raise SystemExit("ERROR: chart_data contains no selected terms")

    structure_cfg = cfg.get("structure", {}) or {}
    min_pair_count = int(structure_cfg.get("min_pair_count", 2))
    min_edge_weight = int(structure_cfg.get("min_edge_weight", 2))
    if min_pair_count < 1:
        min_pair_count = 1
    if min_edge_weight < 1:
        min_edge_weight = 1

    a, b = article_pair(cfg)
    ida, idb = a["id"], b["id"]
    text_a_path = out / f"cleaned_{ida}.txt"
    text_b_path = out / f"cleaned_{idb}.txt"
    if not text_a_path.is_file() or not text_b_path.is_file():
        raise SystemExit("ERROR: cleaned text missing; run prepare_corpus.py first")

    sentences_a = split_sentences(text_a_path.read_text(encoding="utf-8"))
    sentences_b = split_sentences(text_b_path.read_text(encoding="utf-8"))
    n_sent_a, n_sent_b = len(sentences_a), len(sentences_b)
    total_sentences = n_sent_a + n_sent_b
    if total_sentences == 0:
        raise SystemExit("ERROR: no sentences found in cleaned texts")

    sorted_terms = sorted(terms.keys(), key=lambda w: (-len(w), w))
    sentence_freq_a = defaultdict(int)
    sentence_freq_b = defaultdict(int)
    pair_counts = defaultdict(int)
    pair_counts_a = defaultdict(int)
    pair_counts_b = defaultdict(int)
    order_ab = defaultdict(int)
    order_ba = defaultdict(int)
    examples: dict[tuple[str, str], str] = {}

    def key_pair(x: str, y: str) -> tuple[str, str]:
        return (x, y) if x <= y else (y, x)

    for sentences, sf, pc, tag in (
        (sentences_a, sentence_freq_a, pair_counts_a, "a"),
        (sentences_b, sentence_freq_b, pair_counts_b, "b"),
    ):
        for sent in sentences:
            found = find_terms(sent, sorted_terms)
            if not found:
                continue
            present = []
            for _, word in found:
                if word not in present:
                    present.append(word)
                    sf[word] += 1
            if len(present) < 2:
                continue
            for w1, w2 in combinations(present, 2):
                p = key_pair(w1, w2)
                pc[p] += 1
                pair_counts[p] += 1
                if present.index(w1) < present.index(w2):
                    if p[0] == w1:
                        order_ab[p] += 1
                    else:
                        order_ba[p] += 1
                else:
                    if p[0] == w2:
                        order_ba[p] += 1
                    else:
                        order_ab[p] += 1
                if p not in examples:
                    examples[p] = sent[:180]

    # Pair table: sentence-level co-occurrence, PMI/NPMI and Dice.
    pairs = []
    for (w1, w2), co in pair_counts.items():
        if co < min_pair_count:
            continue
        sf1 = sentence_freq_a.get(w1, 0) + sentence_freq_b.get(w1, 0)
        sf2 = sentence_freq_a.get(w2, 0) + sentence_freq_b.get(w2, 0)
        pmi, npmi, dice = pair_stats(co, sf1, sf2, total_sentences)
        pairs.append({
            "word_a": w1,
            "word_b": w2,
            "cooccur_count": co,
            "cooccur_a": pair_counts_a.get((w1, w2), 0),
            "cooccur_b": pair_counts_b.get((w1, w2), 0),
            "order_a_before_b": order_ab.get((w1, w2), 0),
            "order_b_before_a": order_ba.get((w1, w2), 0),
            "sf_word_a": sf1,
            "sf_word_b": sf2,
            "pmi": pmi,
            "npmi": npmi,
            "dice": dice,
            "example_sentence": examples.get((w1, w2), ""),
        })
    pairs.sort(key=lambda r: (-r["cooccur_count"], -r["npmi"], r["word_a"], r["word_b"]))

    # Edges for concept graph: use graph threshold; if too sparse, fall back to all pairs.
    edge_pool = [p for p in pairs if p["cooccur_count"] >= min_edge_weight]
    used_threshold = min_edge_weight
    if not edge_pool and pairs:
        edge_pool = list(pairs)
        used_threshold = 1

    edges = []
    for p in edge_pool:
        edges.append({
            "source": p["word_a"],
            "target": p["word_b"],
            "weight": p["cooccur_count"],
            "cooccur_count": p["cooccur_count"],
            "cooccur_a": p["cooccur_a"],
            "cooccur_b": p["cooccur_b"],
            "pmi": p["pmi"],
            "npmi": p["npmi"],
            "dice": p["dice"],
            "example_sentence": p["example_sentence"],
        })
    edges.sort(key=lambda r: (-r["weight"], -r["npmi"], r["source"], r["target"]))

    mapping, raw_clusters = greedy_modularity(list(terms.keys()), edges)
    # Add graph metrics and cluster summaries.
    degree = defaultdict(int)
    weighted_degree = defaultdict(float)
    for e in edges:
        degree[e["source"]] += 1
        degree[e["target"]] += 1
        weighted_degree[e["source"]] += e["weight"]
        weighted_degree[e["target"]] += e["weight"]
    max_wd = max(weighted_degree.values()) if weighted_degree else 0.0

    nodes = []
    for word in sorted(terms.keys(), key=lambda w: (-weighted_degree.get(w, 0), -terms[w]["total"], w)):
        t = terms[word]
        sf = sentence_freq_a.get(word, 0) + sentence_freq_b.get(word, 0)
        wd = weighted_degree.get(word, 0)
        nodes.append({
            "word": word,
            "cluster_id": mapping.get(word, ""),
            "zone": t["zone"],
            "count_a": t["count_a"],
            "count_b": t["count_b"],
            "total_count": t["count_a"] + t["count_b"],
            "sentence_freq": sf,
            "sentence_freq_a": sentence_freq_a.get(word, 0),
            "sentence_freq_b": sentence_freq_b.get(word, 0),
            "degree": degree.get(word, 0),
            "weighted_degree": round(wd, 3),
            "centrality": round(wd / max_wd, 4) if max_wd else 0.0,
        })

    # Cluster summary with top terms by weighted degree then count.
    cluster_rows = []
    for c in raw_clusters:
        ms = c["terms"]
        ms_sorted = sorted(ms, key=lambda w: (-weighted_degree.get(w, 0), -terms[w]["total"], w))
        top_terms = ms_sorted[:8]
        zone_mix = defaultdict(int)
        for w in ms:
            zone_mix[terms[w]["zone"]] += 1
        cluster_rows.append({
            "cluster_id": c["cluster_id"],
            "size": len(ms),
            "top_terms": " / ".join(top_terms),
            "top_terms_list": top_terms,
            "zone_mix": ", ".join(f"{z}:{zone_mix.get(z, 0)}" for z in ("left", "overlap", "right") if zone_mix.get(z, 0)),
            "total_weighted_degree": round(sum(weighted_degree.get(w, 0) for w in ms), 3),
        })

    # CSV outputs.
    pair_fields = ["word_a", "word_b", "cooccur_count", "cooccur_a", "cooccur_b",
                   "order_a_before_b", "order_b_before_a", "sf_word_a", "sf_word_b",
                   "pmi", "npmi", "dice", "example_sentence"]
    with (out / "combination_pairs.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=pair_fields)
        writer.writeheader()
        writer.writerows([{k: p.get(k, "") for k in pair_fields} for p in pairs])

    node_fields = ["word", "cluster_id", "zone", "count_a", "count_b", "total_count",
                   "sentence_freq", "sentence_freq_a", "sentence_freq_b",
                   "degree", "weighted_degree", "centrality"]
    with (out / "concept_nodes.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=node_fields)
        writer.writeheader()
        writer.writerows([{k: n.get(k, "") for k in node_fields} for n in nodes])

    edge_fields = ["source", "target", "weight", "cooccur_count", "cooccur_a", "cooccur_b",
                   "pmi", "npmi", "dice", "example_sentence"]
    with (out / "concept_edges.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=edge_fields)
        writer.writeheader()
        writer.writerows([{k: e.get(k, "") for k in edge_fields} for e in edges])

    cluster_fields = ["cluster_id", "size", "top_terms", "zone_mix", "total_weighted_degree"]
    with (out / "concept_clusters.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=cluster_fields)
        writer.writeheader()
        writer.writerows([{k: c.get(k, "") for k in cluster_fields} for c in cluster_rows])

    meta = {
        "source_data": str(chart_path),
        "source_mode": chart.get("meta", {}).get("count_mode", ""),
        "source_terms": len(terms),
        "total_sentences": total_sentences,
        "sentences_a": n_sent_a,
        "sentences_b": n_sent_b,
        "pair_count": len(pairs),
        "graph_edge_count": len(edges),
        "cluster_count": len(cluster_rows),
        "parameters": {
            "min_pair_count": min_pair_count,
            "min_edge_weight": min_edge_weight,
            "used_edge_threshold": used_threshold,
            "cooccurrence_unit": "same_sentence",
            "matching": "longest_non_overlapping_term_match",
        },
        "method_note": "共现单位=同一句；组合结构=同句词对+PMI/NPMI/Dice；概念结构=加权共现网络+贪心模块度聚类。全部基于已入图词汇与清洗原文，程序确定计算，不新增词语、不修改既有计数。",
    }
    result = {
        "meta": meta,
        "combination_pairs": pairs,
        "concept_structure": {
            "nodes": nodes,
            "edges": edges,
            "clusters": cluster_rows,
        },
    }
    write_json(out / args.output_name, result)

    print(f"structure terms={len(terms)} sentences={total_sentences} pairs={len(pairs)} edges={len(edges)} clusters={len(cluster_rows)}")
    print(f"wrote: {out / 'combination_pairs.csv'}")
    print(f"wrote: {out / 'concept_nodes.csv'}")
    print(f"wrote: {out / 'concept_edges.csv'}")
    print(f"wrote: {out / 'concept_clusters.csv'}")
    print(f"wrote: {out / args.output_name}")


if __name__ == "__main__":
    main()