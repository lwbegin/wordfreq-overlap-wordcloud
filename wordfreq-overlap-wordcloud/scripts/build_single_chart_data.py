#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-article Step 6: merge counts with LLM audit / human overrides, select cloud words.

The program owns all numbers. LLM output only supplies semantic decisions and
optional canonical mapping; human overrides take precedence.

Hard integrity rules enforced here:
- an LLM audit may only judge words present in unified_candidates.json;
- every word, canonical target and evidence quote must appear verbatim in the cleaned text;
- a violation aborts the build instead of silently accepting a fabricated word or quote.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from single_common import load_single_config, read_json, single_article, single_output_dir, write_json

DECISIONS = {"keep", "exclude", "review"}


def norm(text: str) -> str:
    """Remove whitespace only; keep punctuation so evidence must be an exact contiguous quote."""
    import re

    return re.sub(r"\s+", "", str(text or ""))


def read_audit(path: Path, candidate_words: set[str], text_norm: str) -> dict[str, dict]:
    data = read_json(path)
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise SystemExit("ERROR: llm_audit.json must contain an 'items' array")
    audit = {}
    errors: list[str] = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict) or not item.get("word"):
            errors.append(f"items[{idx}] missing word")
            continue
        word = str(item["word"]).strip()
        if word in audit:
            errors.append(f"duplicate audit word: {word!r}")
            continue
        if word not in candidate_words:
            errors.append(f"word {word!r} is not in unified_candidates.json (LLM/agent may not add or replace words)")
            continue
        if norm(word).lower() not in text_norm.lower():
            errors.append(f"word {word!r} does not occur verbatim in the cleaned article")
            continue
        decision = str(item.get("decision", "")).strip().lower()
        if decision not in DECISIONS:
            errors.append(f"invalid decision for {word!r}: {decision!r} (use keep/exclude/review)")
            continue
        canonical = str(item.get("canonical", "") or "").strip()
        if canonical and canonical != word and norm(canonical).lower() not in text_norm.lower():
            errors.append(f"canonical {canonical!r} for {word!r} is not an original expression in the article")
        evidence = str(item.get("evidence", "") or "").strip()
        if evidence and norm(evidence) not in text_norm:
            errors.append(f"evidence for {word!r} is not an exact quote from the article")
        audit[word] = {
            "decision": decision,
            "category": str(item.get("category", "")).strip(),
            "reason": str(item.get("reason", "")).strip(),
            "canonical": canonical,
            "relation": str(item.get("relation", "") or "").strip(),
            "evidence": evidence,
        }
    if errors:
        preview = "\n - ".join(errors[:12])
        more = f"\n ... and {len(errors) - 12} more" if len(errors) > 12 else ""
        raise SystemExit(f"ERROR: audit integrity validation failed:\n - {preview}{more}")
    return audit


def read_overrides(path: Path, candidate_words: set[str], text_norm: str) -> dict[str, dict]:
    if not path.is_file():
        return {}
    out = {}
    errors: list[str] = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            word = (row.get("word") or "").strip()
            if not word:
                continue
            if word not in candidate_words or norm(word).lower() not in text_norm.lower():
                errors.append(f"override word {word!r} is not an original candidate word")
                continue
            decision = (row.get("decision") or "").strip().lower()
            if decision and decision not in DECISIONS:
                errors.append(f"invalid override decision for {word!r}: {decision!r}")
                continue
            canonical = (row.get("canonical") or "").strip()
            if canonical and canonical != word and norm(canonical).lower() not in text_norm.lower():
                errors.append(f"override canonical {canonical!r} for {word!r} is not an original expression in the article")
                continue
            out[word] = {
                "decision": decision,
                "canonical": canonical,
                "note": (row.get("note") or "").strip(),
            }
    if errors:
        preview = "\n - ".join(errors[:12])
        raise SystemExit(f"ERROR: human override validation failed:\n - {preview}")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Build selected single-article cloud data.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--mode", choices=["surface", "concept"], default=None,
                        help="surface=raw token counts; concept=merge rows whose audit canonical points to another word")
    parser.add_argument("--no-audit", action="store_true", help="Mechanical fallback: include all words without semantic audit")
    parser.add_argument("--output-name", default=None, help="Output JSON filename")
    args = parser.parse_args()

    cfg, base = load_single_config(args.config)
    out = single_output_dir(cfg, base)
    freq = read_json(out / "mechanical_frequency.json")
    summary = freq["summary"]
    art = single_article(cfg)
    aid = art["id"]
    n = int(summary["tokens"])

    text_path = out / f"cleaned_{aid}.txt"
    if not text_path.is_file():
        raise SystemExit("ERROR: cleaned text missing; run prepare_single_corpus.py first")
    text_norm = norm(text_path.read_text(encoding="utf-8"))

    sel_cfg = cfg.get("selection", {}) or {}
    mode = args.mode or sel_cfg.get("count_mode", "concept")
    max_words = int(sel_cfg.get("max_words", 80))

    if args.no_audit:
        data_rows = freq["rows"]
        audit, overrides = {}, {}
        candidate_words: set[str] = set()
    else:
        unified_path = out / "unified_candidates.json"
        if not unified_path.is_file():
            raise SystemExit("ERROR: unified_candidates.json missing; run merge_single_channels.py after the independent LLM extraction step")
        unified_candidates = read_json(unified_path).get("candidates", [])
        data_rows = unified_candidates
        candidate_words = {r["word"] for r in data_rows}
        audit = read_audit(out / "llm_audit.json", candidate_words, text_norm)
        overrides = read_overrides(out / "human_overrides.csv", candidate_words, text_norm)

    stats = defaultdict(int)
    merged_rows = []
    bucket: dict[str, dict] = {}

    for row in data_rows:
        word = row["word"]
        override = overrides.get(word)
        item = audit.get(word, {})
        decision = (override or {}).get("decision") or item.get("decision") or ("keep" if args.no_audit else "unreviewed")
        canonical = (override or {}).get("canonical") or item.get("canonical") or ""
        reason = item.get("reason", "")
        category = item.get("category", "")
        if override and override.get("note"):
            reason = override["note"]
        stats[decision] += 1
        included = decision == "keep"
        target = word
        if included and mode == "concept" and canonical and canonical != word:
            target = canonical
        if included:
            slot = bucket.setdefault(target, {"word": target, "count": 0})
            slot["count"] += int(row["count"])
        merged_rows.append({
            "word": word,
            "count": int(row["count"]),
            "per1000": row["per1000"],
            "source_mechanical": row.get("source_mechanical", True),
            "source_llm": row.get("source_llm", False),
            "count_method": row.get("count_method", "mechanical_token"),
            "decision": decision,
            "canonical": canonical,
            "category": category,
            "reason": reason,
            "selected": "",
        })

    counted = []
    for row in bucket.values():
        counted.append({
            "word": row["word"],
            "count": row["count"],
            "per1000": round(row["count"] / n * 1000, 3),
        })
    counted.sort(key=lambda r: (-r["count"], r["word"]))
    selected = counted[:max_words]

    sel_words = {r["word"] for r in selected}
    for row in merged_rows:
        if row["decision"] == "keep" and (row["word"] in sel_words or (mode == "concept" and row.get("canonical") in sel_words)):
            row["selected"] = "yes"

    chart_rows = []
    for r in selected:
        chart_rows.append({
            **r,
            "count_text": str(r["count"]),
            "rate": float(r["count"]),
            "zone": "single",
        })

    audit_fields = ["word", "count", "per1000", "source_mechanical", "source_llm", "count_method",
                    "decision", "canonical", "category", "reason", "selected"]
    with (out / "audit_merged.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=audit_fields)
        writer.writeheader()
        writer.writerows([{k: r.get(k, "") for k in audit_fields} for r in merged_rows])

    chart_cfg = cfg.get("chart", {}) or {}
    method = chart_cfg.get("method_note") or {
        "heading": "方法｜机械词频 + LLM分词 + LLM校验",
        "lines": ["机械词频与LLM独立分词形成候选池", "LLM复核价值、过滤噪声，程序计数"],
    }
    if args.no_audit:
        method = {
            "heading": "方法｜机械词频（未做语义校验）",
            "lines": ["程序统计词频与每千有效词次", "未启用LLM语义过滤，结果仅作机械基线"],
        }

    footer = chart_cfg.get("footer_note")
    if not footer:
        footer = "仅取正文；字号与色深越大表示词频越高；词旁小字为出现次数（次）。"
        if mode == "concept" and not args.no_audit:
            footer += "同概念变体按审计表归并计数。"
        if args.no_audit:
            footer += "本图未做语义校验。"

    meta = {
        "title": chart_cfg.get("title") or "单篇文章核心用语词云",
        "method_note": method,
        "article": {
            "id": aid,
            "short_name": art.get("short_name", aid),
            "author": art.get("author", ""),
            "title": art["title"],
        },
        "selection": {"max_words": max_words, "selected": len(chart_rows), "kept_before_limit": len(counted)},
        "count_mode": "no_audit" if args.no_audit else mode,
        "semantic_audit": not args.no_audit,
        "summary": {
            "tokens": n,
            "vocab": int(summary["vocab"]),
            "audit_stats": dict(stats),
        },
        "footer_note": footer,
    }
    chart = {"meta": meta, "words": chart_rows}
    name = args.output_name or ("chart_data_single_no_audit.json" if args.no_audit else f"chart_data_single_{mode}.json")
    write_json(out / name, chart)
    print(f"mode={meta['count_mode']} selected={len(chart_rows)} kept_before_limit={len(counted)}")
    print(f"audit stats: {dict(stats)}")
    print(f"wrote: {out / name}")


if __name__ == "__main__":
    main()