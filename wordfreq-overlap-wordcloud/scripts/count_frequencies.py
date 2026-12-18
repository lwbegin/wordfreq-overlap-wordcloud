#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 2: deterministic mechanical word-frequency count for two cleaned texts."""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from pathlib import Path

from common import article_pair, load_config, output_dir, read_json, resolve_path, write_json

DEFAULT_STOPWORDS = {
    "我们", "你们", "他们", "她们", "它们", "自己", "这个", "那个", "这些", "那些",
    "以及", "等等", "但是", "然而", "因此", "所以", "如果", "虽然", "同时", "此外",
    "另外", "其中", "对于", "关于", "根据", "按照", "为了", "一个", "一种", "一类",
    "一批", "一些", "进行", "通过", "本文", "文章", "作者",
}


def load_word_list(value, base: Path) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        p = resolve_path(base, value)
        if not p.is_file():
            raise SystemExit(f"ERROR: word list file not found: {p}")
        return [line.strip() for line in p.read_text(encoding="utf-8-sig").splitlines() if line.strip() and not line.startswith("#")]
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    raise SystemExit("ERROR: word list must be an array or a file path")


def tokenize(text: str, jieba_mod, stopwords: set[str], min_length: int = 2) -> list[str]:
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
    parser = argparse.ArgumentParser(description="Count word frequencies deterministically.")
    parser.add_argument("--config", required=True, help="Path to config.json")
    args = parser.parse_args()

    try:
        import jieba
    except ImportError:
        raise SystemExit("ERROR: jieba is required. Install with: pip install jieba")

    cfg, base = load_config(args.config)
    out = output_dir(cfg, base)
    tok_cfg = cfg.get("tokenization", {}) or {}
    a, b = article_pair(cfg)

    texts = {}
    for art in (a, b):
        p = out / f"cleaned_{art['id']}.txt"
        if not p.is_file():
            raise SystemExit(f"ERROR: cleaned corpus missing for {art['id']}; run prepare_corpus.py first")
        texts[art["id"]] = p.read_text(encoding="utf-8")

    for word in load_word_list(tok_cfg.get("user_dict"), base) + load_word_list(tok_cfg.get("user_dict_file"), base):
        jieba.add_word(word)

    stopwords = set(DEFAULT_STOPWORDS)
    stopwords.update(load_word_list(tok_cfg.get("stopwords"), base))
    stopwords.update(load_word_list(tok_cfg.get("stopwords_file"), base))
    min_length = int(tok_cfg.get("min_length", 2))

    counters: dict[str, Counter] = {}
    token_lists: dict[str, list[str]] = {}
    for art in (a, b):
        toks = tokenize(texts[art["id"]], jieba, stopwords, min_length)
        token_lists[art["id"]] = toks
        counters[art["id"]] = Counter(toks)

    ca, cb = counters[a["id"]], counters[b["id"]]
    na, nb = len(token_lists[a["id"]]), len(token_lists[b["id"]])
    if na == 0 or nb == 0:
        raise SystemExit("ERROR: effective token count is zero for at least one article; check cleaning and stopwords")

    rows = []
    for word in set(ca) | set(cb):
        count_a, count_b = ca.get(word, 0), cb.get(word, 0)
        rate_a = round(count_a / na * 1000, 3)
        rate_b = round(count_b / nb * 1000, 3)
        rows.append({
            "word": word,
            "count_a": count_a,
            "count_b": count_b,
            "per1000_a": rate_a,
            "per1000_b": rate_b,
            "avg_per1000": round((rate_a + rate_b) / 2, 4),
            "total": count_a + count_b,
            "overlap": count_a > 0 and count_b > 0,
        })
    rows.sort(key=lambda r: (-r["total"], -max(r["per1000_a"], r["per1000_b"]), r["word"]))

    inter = len(set(ca) & set(cb))
    union = len(set(ca) | set(cb))
    summary = {
        "tokens_a": na,
        "tokens_b": nb,
        "vocab_a": len(ca),
        "vocab_b": len(cb),
        "intersection": inter,
        "union": union,
        "jaccard": round(inter / union, 4) if union else 0.0,
        "articles": {
            a["id"]: {"short_name": a.get("short_name", a["id"]), "title": a["title"], "tokens": na, "vocab": len(ca)},
            b["id"]: {"short_name": b.get("short_name", b["id"]), "title": b["title"], "tokens": nb, "vocab": len(cb)},
        },
        "tokenization": {
            "method": "jieba exact lcut; CJK/alnum only; punctuation/whitespace excluded; stopwords and tokens shorter than min_length removed",
            "min_length": min_length,
            "stopword_count": len(stopwords),
            "user_dict_size": len(load_word_list(tok_cfg.get("user_dict"), base) + load_word_list(tok_cfg.get("user_dict_file"), base)),
        },
    }
    result = {"summary": summary, "rows": rows}
    write_json(out / "mechanical_frequency.json", result)

    csv_path = out / "mechanical_frequency_all.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["word", "count_a", "count_b", "per1000_a", "per1000_b", "avg_per1000", "total", "overlap"])
        writer.writeheader()
        writer.writerows(rows)

    # Candidate pool for the LLM semantic audit.
    # Default 0 = keep every mechanically counted word (quality first; no frequency cutoff).
    pool_size = int((cfg.get("audit", {}) or {}).get("candidate_pool_size", 0))
    ranked = sorted(rows, key=lambda r: (-max(r["per1000_a"], r["per1000_b"]), -r["total"], r["word"]))
    if pool_size > 0:
        ranked = ranked[:pool_size]
    candidates = {
        "note": "Candidate pool for semantic review. Counts are deterministic and must not be changed by the LLM.",
        "articles": summary["articles"],
        "tokens": {"a": na, "b": nb},
        "candidate_count": len(ranked),
        "candidates": ranked,
    }
    write_json(out / "mechanical_candidates.json", candidates)

    print(f"effective tokens: {a['id']}={na}, {b['id']}={nb}")
    print(f"vocab: {a['id']}={len(ca)}, {b['id']}={len(cb)}; overlap={inter}; union={union}; Jaccard={summary['jaccard']:.3f}")
    print(f"wrote: {out / 'mechanical_frequency.json'}")
    print(f"wrote: {csv_path}")
    print(f"wrote: {out / 'mechanical_candidates.json'} ({len(ranked)} candidates)")


if __name__ == "__main__":
    main()