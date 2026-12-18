#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 6: merge mechanical counts with LLM audit / human overrides, then select chart words.

The program owns all numbers. LLM output only supplies semantic decisions and
optional canonical mapping; human overrides take precedence.

Hard integrity rules enforced here:
- an LLM audit may only judge words already present in mechanical_candidates.json;
- every word, canonical target and evidence quote must appear verbatim in the source text;
- a violation aborts the build instead of silently accepting a fabricated word or quote.
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

from common import article_pair, load_config, output_dir, read_json, write_json

DECISIONS = {"keep", "exclude", "review"}


def norm(text: str) -> str:
    """Remove whitespace only; keep punctuation so evidence must be an exact contiguous quote."""
    return re.sub(r"\s+", "", str(text or ""))


def read_audit(path: Path, candidate_words: set[str],
               text_a_norm: str, text_b_norm: str) -> dict[str, dict]:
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
        if norm(word).lower() not in text_a_norm.lower() and norm(word).lower() not in text_b_norm.lower():
            errors.append(f"word {word!r} does not occur verbatim in either cleaned article")
            continue
        decision = str(item.get("decision", "")).strip().lower()
        if decision not in DECISIONS:
            errors.append(f"invalid decision for {word!r}: {decision!r} (use keep/exclude/review)")
            continue
        canonical = str(item.get("canonical", "") or "").strip()
        if canonical and canonical != word:
            if norm(canonical).lower() not in text_a_norm.lower() and norm(canonical).lower() not in text_b_norm.lower():
                errors.append(f"canonical {canonical!r} for {word!r} is not an original expression in either article")
        evidence_a = str(item.get("evidence_a", "") or "").strip()
        evidence_b = str(item.get("evidence_b", "") or "").strip()
        if evidence_a and norm(evidence_a) not in text_a_norm:
            errors.append(f"evidence_a for {word!r} is not an exact quote from article A")
        if evidence_b and norm(evidence_b) not in text_b_norm:
            errors.append(f"evidence_b for {word!r} is not an exact quote from article B")
        audit[word] = {
            "decision": decision,
            "category": str(item.get("category", "")).strip(),
            "reason": str(item.get("reason", "")).strip(),
            "canonical": canonical,
            "relation": str(item.get("relation", "") or "").strip(),
            "evidence_a": evidence_a,
            "evidence_b": evidence_b,
        }
    if errors:
        preview = "\n - ".join(errors[:12])
        more = f"\n ... and {len(errors) - 12} more" if len(errors) > 12 else ""
        raise SystemExit(f"ERROR: audit integrity validation failed:\n - {preview}{more}")
    return audit


def read_overrides(path: Path, source_words: set[str], text_a_norm: str, text_b_norm: str) -> dict[str, dict]:
    if not path.is_file():
        return {}
    out = {}
    errors: list[str] = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            word = (row.get("word") or "").strip()
            if not word:
                continue
            if word not in source_words or (norm(word).lower() not in text_a_norm.lower() and norm(word).lower() not in text_b_norm.lower()):
                errors.append(f"override word {word!r} is not an original mechanical word in either article")
                continue
            decision = (row.get("decision") or "").strip().lower()
            if decision and decision not in DECISIONS:
                errors.append(f"invalid override decision for {word!r}: {decision!r}")
                continue
            canonical = (row.get("canonical") or "").strip()
            if canonical and canonical != word and norm(canonical).lower() not in text_a_norm.lower() and norm(canonical).lower() not in text_b_norm.lower():
                errors.append(f"override canonical {canonical!r} for {word!r} is not an original expression in either article")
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
    parser = argparse.ArgumentParser(description="Build selected chart data with audit decisions applied.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--mode", choices=["surface", "concept"], default=None,
                        help="surface=raw token counts; concept=merge rows whose audit canonical points to another word")
    parser.add_argument("--no-audit", action="store_true", help="Mechanical fallback: include all words without semantic audit")
    parser.add_argument("--output-name", default=None, help="Output JSON filename (default chart_data_<mode>.json)")
    args = parser.parse_args()

    cfg, base = load_config(args.config)
    out = output_dir(cfg, base)
    freq = read_json(out / "mechanical_frequency.json")
    summary = freq["summary"]
    a, b = article_pair(cfg)
    ida, idb = a["id"], b["id"]
    na, nb = summary["tokens_a"], summary["tokens_b"]
    mechanical_words = {r["word"] for r in freq["rows"]}

    text_a_path = out / f"cleaned_{ida}.txt"
    text_b_path = out / f"cleaned_{idb}.txt"
    if not text_a_path.is_file() or not text_b_path.is_file():
        raise SystemExit("ERROR: cleaned text missing; run prepare_corpus.py first")
    text_a_norm = norm(text_a_path.read_text(encoding="utf-8"))
    text_b_norm = norm(text_b_path.read_text(encoding="utf-8"))

    sel_cfg = cfg.get("selection", {}) or {}
    mode = args.mode or sel_cfg.get("count_mode", "concept")
    n_unique_a = int(sel_cfg.get("unique_each", 50))
    n_unique_b = int(sel_cfg.get("unique_each_b", n_unique_a))
    n_overlap = int(sel_cfg.get("overlap", 40))

    if args.no_audit:
        # Pure mechanical fallback: no LLM extraction and no semantic audit.
        data_rows = freq["rows"]
        audit, overrides = {}, {}
    else:
        unified_path = out / "unified_candidates.json"
        if not unified_path.is_file():
            raise SystemExit("ERROR: unified_candidates.json missing; run merge_channels.py after the independent LLM extraction step")
        unified_candidates = read_json(unified_path).get("candidates", [])
        data_rows = unified_candidates
        candidate_words = {r["word"] for r in data_rows}
        allowed_override_words = mechanical_words | candidate_words
        audit = read_audit(out / "llm_audit.json", candidate_words, text_a_norm, text_b_norm)
        overrides = read_overrides(out / "human_overrides.csv", allowed_override_words, text_a_norm, text_b_norm)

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
            slot = bucket.setdefault(target, {"word": target, "count_a": 0, "count_b": 0})
            slot["count_a"] += row["count_a"]
            slot["count_b"] += row["count_b"]
        merged_rows.append({
            "word": word,
            "count_a": row["count_a"],
            "count_b": row["count_b"],
            "per1000_a": row["per1000_a"],
            "per1000_b": row["per1000_b"],
            "source_mechanical": row.get("source_mechanical", True),
            "source_llm": row.get("source_llm", False),
            "count_method": row.get("count_method", "mechanical_token"),
            "decision": decision,
            "canonical": canonical,
            "category": category,
            "reason": reason,
            "selected_zone": "",
        })

    counted = []
    for row in bucket.values():
        ca, cb = row["count_a"], row["count_b"]
        pa = round(ca / na * 1000, 3)
        pb = round(cb / nb * 1000, 3)
        counted.append({
            "word": row["word"], "count_a": ca, "count_b": cb,
            "per1000_a": pa, "per1000_b": pb,
            "avg_per1000": round((pa + pb) / 2, 4),
            "total": ca + cb,
        })

    left_pool = sorted([r for r in counted if r["count_a"] > 0 and r["count_b"] == 0], key=lambda r: (-r["count_a"], r["word"]))
    right_pool = sorted([r for r in counted if r["count_b"] > 0 and r["count_a"] == 0], key=lambda r: (-r["count_b"], r["word"]))
    overlap_pool = sorted([r for r in counted if r["count_a"] > 0 and r["count_b"] > 0], key=lambda r: (-r["avg_per1000"], r["word"]))

    def chart_row(r: dict, zone: str) -> dict:
        if zone == "overlap":
            count_text = f"{r['per1000_a']:.1f}/{r['per1000_b']:.1f}"
            rate = r["avg_per1000"]
        elif zone == "left":
            count_text = str(r["count_a"])
            rate = r["count_a"]
        else:
            count_text = str(r["count_b"])
            rate = r["count_b"]
        return {**r, "count_text": count_text, "rate": rate, "zone": zone}

    left = [chart_row(r, "left") for r in left_pool[:n_unique_a]]
    overlap = [chart_row(r, "overlap") for r in overlap_pool[:n_overlap]]
    right = [chart_row(r, "right") for r in right_pool[:n_unique_b]]

    zone_map = {}
    for zname, rows_sel in (("left", left), ("overlap", overlap), ("right", right)):
        for r in rows_sel:
            zone_map[r["word"]] = zname
    for row in merged_rows:
        row["selected_zone"] = zone_map.get(row["word"], "") if row["decision"] == "keep" else ""

    # Audit table for traceability (all mechanical words, not just selected).
    audit_fields = ["word", "count_a", "count_b", "per1000_a", "per1000_b", "source_mechanical", "source_llm", "count_method", "decision", "canonical", "category", "reason", "selected_zone"]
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
        method = {"heading": "方法｜机械词频（未做语义校验）", "lines": ["程序统计词频与每千有效词次", "未启用LLM语义过滤，结果仅作机械基线"]}

    left_meta = {
        "id": ida,
        "short_name": a.get("short_name", ida),
        "author": a.get("author", ""),
        "title": a["title"],
        "unique_label": a.get("unique_label") or f"{a.get('short_name', ida)}独有",
        "tokens": na, "vocab": summary["vocab_a"],
    }
    right_meta = {
        "id": idb,
        "short_name": b.get("short_name", idb),
        "author": b.get("author", ""),
        "title": b["title"],
        "unique_label": b.get("unique_label") or f"{b.get('short_name', idb)}独有",
        "tokens": nb, "vocab": summary["vocab_b"],
    }
    footer = chart_cfg.get("footer_note")
    if not footer:
        footer = ("两篇均取正文。独有词为原始次数，重叠词为每千有效词次（‰，"
                  f"{left_meta['short_name']}/{right_meta['short_name']}）。")
        if mode == "concept" and not args.no_audit:
            footer += "同概念变体按审计表归并计数。"
        if args.no_audit:
            footer += "本图未做语义校验。"
    meta = {
        "title": chart_cfg.get("title") or "两篇文章用语分布与重叠比较",
        "method_note": method,
        "left": left_meta,
        "right": right_meta,
        "overlap_label": chart_cfg.get("overlap_label") or "重叠",
        "selection": {"left": len(left), "overlap": len(overlap), "right": len(right)},
        "count_mode": "no_audit" if args.no_audit else mode,
        "semantic_audit": not args.no_audit,
        "summary": {
            "tokens_a": na, "tokens_b": nb,
            "vocab_a": summary["vocab_a"], "vocab_b": summary["vocab_b"],
            "intersection": summary["intersection"], "union": summary["union"], "jaccard": summary["jaccard"],
            "audit_stats": dict(stats),
        },
        "footer_note": footer,
    }
    chart = {"meta": meta, "left": left, "overlap": overlap, "right": right}
    name = args.output_name or ("chart_data_no_audit.json" if args.no_audit else f"chart_data_{mode}.json")
    write_json(out / name, chart)
    print(f"mode={meta['count_mode']} selected: left={len(left)}, overlap={len(overlap)}, right={len(right)}")
    print(f"audit stats: {dict(stats)}")
    print(f"wrote: {out / name}")
    print(f"wrote: {out / 'audit_merged.csv'}")


if __name__ == "__main__":
    main()