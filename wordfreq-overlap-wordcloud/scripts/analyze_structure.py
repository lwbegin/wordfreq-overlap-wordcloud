#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Optional Step 11: per-article combination structure and concept structure analysis.

Important design rule:
- each article is analyzed SEPARATELY; counts, co-occurrence, clustering and metrics are never mixed;
- the module only reads selected chart vocabulary (chart_data_*.json) and cleaned article text;
- it never adds words, changes word counts/audit decisions, or modifies the main Venn chart.

For each article (a, b), writes to <output_dir>/structure_<id>/:
- combination_pairs.csv
- concept_nodes.csv
- concept_edges.csv
- concept_clusters.csv
- structure_analysis.json
And a small root index: <output_dir>/structure_manifest.json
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

    Prevents a shorter nested term (e.g. '培养') from being counted again when a
    longer selected term (e.g. '人才培养') occupies the same span.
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
    for start, end, word in occurrences:
        if start < last_end:
            continue
        chosen.append((start, word))
        last_end = end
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
            if not word or word in terms:
                continue
            terms[word] = {
                "word": word,
                "zone": zone,
                "count_a": int(row.get("count_a", 0) or 0),
                "count_b": int(row.get("count_b", 0) or 0),
            }
    return terms


def pair_stats(co: int, sf_i: int, sf_j: int, total_sentences: int) -> tuple[float, float, float]:
    """Return (pmi, npmi, dice) using same-sentence co-occurrence within one article."""
    if co <= 0 or sf_i <= 0 or sf_j <= 0 or total_sentences <= 0:
        return 0.0, 0.0, 0.0
    p_ij = co / total_sentences
    p_i = sf_i / total_sentences
    p_j = sf_j / total_sentences
    pmi = math.log2(p_ij / (p_i * p_j))
    npmi = 1.0 if p_ij >= 1.0 else pmi / (-math.log2(p_ij))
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
        return {n: "C1" for n in nodes}, [{"cluster_id": "C1", "size": len(nodes), "terms": sorted(nodes)}]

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

    raw = []
    for cid, ms in members.items():
        raw.append({"members": sorted(ms), "weight": com_deg.get(cid, 0.0)})
    raw.sort(key=lambda x: (-len(x["members"]), -x["weight"], x["members"][0]))
    mapping = {}
    clusters = []
    for idx, item in enumerate(raw, 1):
        cid = f"C{idx}"
        for word in item["members"]:
            mapping[word] = cid
        clusters.append({"cluster_id": cid, "size": len(item["members"]), "terms": item["members"]})
    return mapping, clusters


def modularity_score(edges: list[dict], mapping: dict[str, str]) -> float:
    """Weighted modularity Q for the resulting partition."""
    total_weight = sum(float(e["weight"]) for e in edges if float(e.get("weight", 0)) > 0)
    if total_weight <= 0:
        return 0.0
    deg = defaultdict(float)
    internal = defaultdict(float)
    for e in edges:
        w = float(e["weight"])
        if w <= 0:
            continue
        u, v = str(e["source"]), str(e["target"])
        deg[u] += w
        deg[v] += w
        if mapping.get(u) == mapping.get(v):
            internal[mapping.get(u, "")] += w
    q = 0.0
    for cid in set(mapping.values()):
        q += internal.get(cid, 0.0) / total_weight - (deg.get(cid, 0.0) / (2.0 * total_weight)) ** 2
    return round(q, 4)


def analyze_article(
    article_id: str,
    article_name: str,
    term_map: dict[str, dict],
    sentences: list[str],
    min_pair_count: int,
    min_edge_weight: int,
) -> tuple[dict, dict]:
    """Run combination + concept structure for ONE article only."""
    sorted_terms = sorted(term_map.keys(), key=lambda w: (-len(w), w))
    total_sentences = len(sentences)
    sf = defaultdict(int)
    pair_counts = defaultdict(int)
    order_ab = defaultdict(int)
    order_ba = defaultdict(int)
    examples: dict[tuple[str, str], str] = {}

    def key_pair(x: str, y: str) -> tuple[str, str]:
        return (x, y) if x <= y else (y, x)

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

    pairs = []
    for (w1, w2), co in pair_counts.items():
        if co < min_pair_count:
            continue
        sf1, sf2 = sf.get(w1, 0), sf.get(w2, 0)
        pmi, npmi, dice = pair_stats(co, sf1, sf2, total_sentences)
        pairs.append({
            "word_a": w1,
            "word_b": w2,
            "cooccur_count": co,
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
            "pmi": p["pmi"],
            "npmi": p["npmi"],
            "dice": p["dice"],
            "example_sentence": p["example_sentence"],
        })
    edges.sort(key=lambda r: (-r["weight"], -r["npmi"], r["source"], r["target"]))

    mapping, raw_clusters = greedy_modularity(list(term_map.keys()), edges)
    q_value = modularity_score(edges, mapping)

    degree = defaultdict(int)
    weighted_degree = defaultdict(float)
    for e in edges:
        degree[e["source"]] += 1
        degree[e["target"]] += 1
        weighted_degree[e["source"]] += e["weight"]
        weighted_degree[e["target"]] += e["weight"]
    max_wd = max(weighted_degree.values()) if weighted_degree else 0.0

    nodes = []
    for word in sorted(term_map.keys(), key=lambda w: (-weighted_degree.get(w, 0), -term_map[w].get("count", 0), w)):
        t = term_map[word]
        wd = weighted_degree.get(word, 0)
        nodes.append({
            "word": word,
            "cluster_id": mapping.get(word, ""),
            "zone": t.get("zone", ""),
            "count": int(t.get("count", 0)),
            "sentence_freq": sf.get(word, 0),
            "degree": degree.get(word, 0),
            "weighted_degree": round(wd, 3),
            "centrality": round(wd / max_wd, 4) if max_wd else 0.0,
        })

    cluster_rows = []
    for c in raw_clusters:
        ms = c["terms"]
        ms_sorted = sorted(ms, key=lambda w: (-weighted_degree.get(w, 0), -term_map[w].get("count", 0), w))
        top_terms = ms_sorted[:8]
        zone_mix = defaultdict(int)
        for w in ms:
            zone_mix[term_map[w].get("zone", "")] += 1
        cluster_rows.append({
            "cluster_id": c["cluster_id"],
            "size": len(ms),
            "top_terms": " / ".join(top_terms),
            "top_terms_list": top_terms,
            "zone_mix": ", ".join(f"{z}:{zone_mix.get(z, 0)}" for z in ("left", "overlap", "right") if zone_mix.get(z, 0)),
            "total_weighted_degree": round(sum(weighted_degree.get(w, 0) for w in ms), 3),
        })

    meta = {
        "article_id": article_id,
        "article_name": article_name,
        "source_mode": "",
        "source_terms": len(term_map),
        "total_sentences": total_sentences,
        "pair_count": len(pairs),
        "graph_edge_count": len(edges),
        "cluster_count": len(cluster_rows),
        "multiword_cluster_count": sum(1 for c in cluster_rows if c["size"] >= 2),
        "singleton_cluster_count": sum(1 for c in cluster_rows if c["size"] == 1),
        "modularity": q_value,
        "parameters": {
            "min_pair_count": min_pair_count,
            "min_edge_weight": min_edge_weight,
            "used_edge_threshold": used_threshold,
            "cooccurrence_unit": "same_sentence_within_one_article",
            "matching": "longest_non_overlapping_term_match",
        },
        "method_note": "每篇文章单独计算：组合结构=同句词对+PMI/NPMI/Dice+先后顺序；概念结构=同句共现加权网络+贪心模块度聚类。只基于该篇已入图词汇与该篇清洗正文，不跨篇合并、不新增词语、不修改既有计数。",
    }
    result = {
        "meta": meta,
        "combination_pairs": pairs,
        "concept_structure": {"nodes": nodes, "edges": edges, "clusters": cluster_rows},
    }
    return result, {
        "pair_fields": ["word_a", "word_b", "cooccur_count", "order_a_before_b", "order_b_before_a",
                        "sf_word_a", "sf_word_b", "pmi", "npmi", "dice", "example_sentence"],
        "node_fields": ["word", "cluster_id", "zone", "count", "sentence_freq", "degree", "weighted_degree", "centrality"],
        "edge_fields": ["source", "target", "weight", "pmi", "npmi", "dice", "example_sentence"],
        "cluster_fields": ["cluster_id", "size", "top_terms", "zone_mix", "total_weighted_degree"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Per-article combination and concept structure analysis from selected chart words.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--data", default=None, help="chart_data JSON; defaults to selection.count_mode output")
    args = parser.parse_args()

    cfg, base = load_config(args.config)
    out = output_dir(cfg, base)
    chart_path = load_chart_path(cfg, base, out, args.data)
    chart = read_json(chart_path)
    all_terms = load_terms(chart)
    if not all_terms:
        raise SystemExit("ERROR: chart_data contains no selected terms")

    structure_cfg = cfg.get("structure", {}) or {}
    min_pair_count = max(1, int(structure_cfg.get("min_pair_count", 2)))
    min_edge_weight = max(1, int(structure_cfg.get("min_edge_weight", 2)))
    source_mode = chart.get("meta", {}).get("count_mode", "")

    manifest_articles = []
    for article, count_key in zip(article_pair(cfg), ("count_a", "count_b")):
        aid = str(article.get("id", ""))
        name = str(article.get("short_name") or article.get("author") or aid)
        text_path = out / f"cleaned_{aid}.txt"
        if not text_path.is_file():
            raise SystemExit(f"ERROR: cleaned text missing: {text_path}; run prepare_corpus.py first")
        article_terms: dict[str, dict] = {}
        for w, t in all_terms.items():
            c = int(t.get(count_key, 0) or 0)
            if c > 0:
                article_terms[w] = {"word": w, "zone": t.get("zone", ""), "count": c}
        if not article_terms:
            print(f"WARN: article {aid} has no selected chart terms; skipped")
            continue
        sentences = split_sentences(text_path.read_text(encoding="utf-8"))
        if not sentences:
            raise SystemExit(f"ERROR: no sentences found in cleaned text for article {aid}")

        result, fields = analyze_article(aid, name, article_terms, sentences, min_pair_count, min_edge_weight)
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
        manifest_articles.append({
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
        })
        print(f"article={aid} terms={sm['source_terms']} sentences={sm['total_sentences']} "
              f"pairs={sm['pair_count']} edges={sm['graph_edge_count']} clusters={sm['cluster_count']} "
              f"(multiword={sm['multiword_cluster_count']}, singleton={sm['singleton_cluster_count']}) Q={sm['modularity']}")
        print(f"wrote: {art_out}")

    manifest = {
        "source_data": str(chart_path),
        "source_mode": source_mode,
        "analysis_scope": "per_article_separate",
        "articles": manifest_articles,
    }
    write_json(out / "structure_manifest.json", manifest)
    print(f"wrote: {out / 'structure_manifest.json'}")


if __name__ == "__main__":
    main()
