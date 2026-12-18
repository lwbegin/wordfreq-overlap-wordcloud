#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 3: list mechanically nested term candidates for the LLM audit.

This script only finds string-containment candidates. It never decides whether
two expressions are the same concept and never changes frequency counts.
"""

from __future__ import annotations

import argparse
import csv

from common import load_config, output_dir, read_json, write_json


def main() -> None:
    parser = argparse.ArgumentParser(description="List nested-word candidates for semantic review.")
    parser.add_argument("--config", required=True, help="Path to config.json")
    args = parser.parse_args()

    cfg, base = load_config(args.config)
    out = output_dir(cfg, base)
    if (out / "unified_candidates.json").is_file():
        rows = read_json(out / "unified_candidates.json").get("candidates", [])
        candidate_words = {r["word"] for r in rows}
    else:
        freq = read_json(out / "mechanical_frequency.json")
        cand = read_json(out / "mechanical_candidates.json")
        rows = freq["rows"]
        candidate_words = {c["word"] for c in cand["candidates"]}
    # Default 0 = keep every containment pair (quality first); a positive value is an explicit user cap.
    limit = int((cfg.get("audit", {}) or {}).get("variant_pool_size", 0))

    by_word = {r["word"]: r for r in rows}
    pairs = []
    seen = set()
    # Enumerate substrings of every longer original word; O(total word length^2), not O(vocab^2).
    for long in rows:
        w_long = long["word"]
        if len(w_long) < 3:
            continue
        n = len(w_long)
        substrings = {w_long[i:j] for i in range(n) for j in range(i + 2, n + 1)}
        for w_short in substrings:
            if w_short == w_long or w_short not in candidate_words or w_short not in by_word:
                continue
            key = (w_short, w_long)
            if key in seen:
                continue
            seen.add(key)
            short = by_word[w_short]
            pairs.append({
                "short_word": w_short,
                "long_word": w_long,
                "long_count_a": long["count_a"],
                "long_count_b": long["count_b"],
                "short_count_a": short["count_a"],
                "short_count_b": short["count_b"],
                "long_per1000_a": long["per1000_a"],
                "long_per1000_b": long["per1000_b"],
                "relation_hint": "string_containment_only",
                "score": max(long["total"], short["total"]),
            })
    pairs.sort(key=lambda p: (-p["score"], -(len(p["long_word"]) - len(p["short_word"])), p["short_word"], p["long_word"]))
    if limit > 0:
        pairs = pairs[:limit]
    fields = ["short_word", "long_word", "long_count_a", "long_count_b", "short_count_a", "short_count_b",
              "long_per1000_a", "long_per1000_b", "relation_hint", "score"]
    csv_path = out / "variant_candidates.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(pairs)
    write_json(out / "variant_candidates.json", {
        "note": "String-containment candidates only. LLM/human review must decide whether they are the same concept; do not merge automatically.",
        "count": len(pairs),
        "pairs": pairs,
    })
    print(f"wrote: {csv_path} ({len(pairs)} containment candidates)")


if __name__ == "__main__":
    main()