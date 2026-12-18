#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-article Step 2: deterministic mechanical word-frequency count."""

from __future__ import annotations

import argparse
import csv
from collections import Counter

from count_frequencies import DEFAULT_STOPWORDS, load_word_list
from single_common import load_single_config, single_article, single_output_dir, write_json


def tokenize(text: str, jieba_mod, stopwords: set[str], min_length: int = 2) -> list[str]:
    import re

    normalized = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", " ", text)
    tokens: list[str] = []
    for raw in jieba_mod.lcut(normalized):
        word = raw.strip().lower()
        if len(word) < min_length or word in stopwords:
            continue
        if not re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9]+", word):
            continue
        if not re.search(r"[\u4e00-\u9fffA-Za-z]", word):
            continue
        tokens.append(word)
    return tokens


def main() -> None:
    parser = argparse.ArgumentParser(description="Count word frequencies for one cleaned article.")
    parser.add_argument("--config", required=True, help="Path to single-article config.json")
    args = parser.parse_args()

    try:
        import jieba
    except ImportError:
        raise SystemExit("ERROR: jieba is required. Install with: pip install jieba")

    cfg, base = load_single_config(args.config)
    out = single_output_dir(cfg, base)
    tok_cfg = cfg.get("tokenization", {}) or {}
    art = single_article(cfg)
    aid = art["id"]

    p = out / f"cleaned_{aid}.txt"
    if not p.is_file():
        raise SystemExit(f"ERROR: cleaned corpus missing for {aid}; run prepare_single_corpus.py first")
    text = p.read_text(encoding="utf-8")

    user_words = load_word_list(tok_cfg.get("user_dict"), base) + load_word_list(tok_cfg.get("user_dict_file"), base)
    for word in user_words:
        jieba.add_word(word)

    stopwords = set(DEFAULT_STOPWORDS)
    stopwords.update(load_word_list(tok_cfg.get("stopwords"), base))
    stopwords.update(load_word_list(tok_cfg.get("stopwords_file"), base))
    min_length = int(tok_cfg.get("min_length", 2))

    tokens = tokenize(text, jieba, stopwords, min_length)
    if not tokens:
        raise SystemExit("ERROR: effective token count is zero; check cleaning and stopwords")
    counter = Counter(tokens)
    n = len(tokens)

    rows = []
    for word, count in counter.items():
        rows.append({
            "word": word,
            "count": count,
            "per1000": round(count / n * 1000, 3),
        })
    rows.sort(key=lambda r: (-r["count"], -r["per1000"], r["word"]))

    summary = {
        "article": {
            "id": aid,
            "short_name": art.get("short_name", aid),
            "author": art.get("author", ""),
            "title": art["title"],
        },
        "tokens": n,
        "vocab": len(counter),
        "tokenization": {
            "method": "jieba exact lcut; CJK/alnum only; punctuation/whitespace excluded; stopwords and tokens shorter than min_length removed",
            "min_length": min_length,
            "stopword_count": len(stopwords),
            "user_dict_size": len(user_words),
        },
    }
    write_json(out / "mechanical_frequency.json", {"summary": summary, "rows": rows})

    csv_path = out / "mechanical_frequency_all.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["word", "count", "per1000"])
        writer.writeheader()
        writer.writerows(rows)

    # Candidate pool for the LLM semantic audit.
    # Default 0 = keep every mechanically counted word (quality first; no frequency cutoff).
    pool_size = int((cfg.get("audit", {}) or {}).get("candidate_pool_size", 0))
    ranked = rows if pool_size <= 0 else rows[:pool_size]
    candidates = {
        "note": "Candidate pool for semantic review. Counts are deterministic and must not be changed by the LLM.",
        "article": summary["article"],
        "tokens": n,
        "candidate_count": len(ranked),
        "candidates": ranked,
    }
    write_json(out / "mechanical_candidates.json", candidates)

    print(f"effective tokens: {aid}={n}; vocab={len(counter)}")
    print(f"wrote: {out / 'mechanical_frequency.json'}")
    print(f"wrote: {csv_path}")
    print(f"wrote: {out / 'mechanical_candidates.json'} ({len(ranked)} candidates)")


if __name__ == "__main__":
    main()