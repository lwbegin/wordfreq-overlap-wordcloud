#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 4: merge the mechanical word channel and the independent LLM extraction channel.

Both channels must use original expressions only:
- mechanical channel: jieba tokens and counts from mechanical_frequency.json;
- LLM channel: terms + exact quotes from llm_extracted_terms.json, checked against
  the cleaned texts; terms not tokenized by jieba are counted deterministically
  as exact non-overlapping substring occurrences in the cleaned text.
"""

from __future__ import annotations

import argparse
import csv
import re

from common import article_pair, load_config, output_dir, read_json, write_json


def norm(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge mechanical and LLM-extracted candidates.")
    parser.add_argument("--config", required=True)
    args = parser.parse_args()

    cfg, base = load_config(args.config)
    out = output_dir(cfg, base)
    freq = read_json(out / "mechanical_frequency.json")
    summary = freq["summary"]
    a, b = article_pair(cfg)
    ida, idb = a["id"], b["id"]
    na, nb = summary["tokens_a"], summary["tokens_b"]
    text_a = norm((out / f"cleaned_{ida}.txt").read_text(encoding="utf-8"))
    text_b = norm((out / f"cleaned_{idb}.txt").read_text(encoding="utf-8"))
    mech_rows = {r["word"]: r for r in freq["rows"]}

    mech_cand_data = read_json(out / "mechanical_candidates.json")
    mech_candidates = mech_cand_data.get("candidates", [])

    llm_path = out / "llm_extracted_terms.json"
    if not llm_path.is_file():
        raise SystemExit("ERROR: llm_extracted_terms.json not found; run the independent LLM extraction step first")
    llm_data = read_json(llm_path)
    terms = llm_data.get("terms") if isinstance(llm_data, dict) else None
    if not isinstance(terms, list):
        raise SystemExit("ERROR: llm_extracted_terms.json must contain a 'terms' array")

    errors: list[str] = []
    llm_items: dict[str, dict] = {}
    for idx, item in enumerate(terms):
        if not isinstance(item, dict) or not item.get("term"):
            errors.append(f"terms[{idx}] missing term")
            continue
        term = str(item["term"]).strip()
        if term in llm_items:
            errors.append(f"duplicate LLM term: {term!r}")
            continue
        nterm = norm(term)
        in_a, in_b = nterm in text_a, nterm in text_b
        if not (in_a or in_b):
            errors.append(f"LLM term {term!r} does not occur verbatim in either cleaned article")
            continue
        ev_a = str(item.get("evidence_a", "") or "").strip()
        ev_b = str(item.get("evidence_b", "") or "").strip()
        if in_a and (not ev_a or norm(ev_a) not in text_a):
            errors.append(f"LLM term {term!r}: evidence_a missing or not an exact quote from article A")
        if in_b and (not ev_b or norm(ev_b) not in text_b):
            errors.append(f"LLM term {term!r}: evidence_b missing or not an exact quote from article B")
        if not in_a and ev_a:
            errors.append(f"LLM term {term!r}: evidence_a given but term does not occur in article A")
        if not in_b and ev_b:
            errors.append(f"LLM term {term!r}: evidence_b given but term does not occur in article B")
        llm_items[term] = {
            "term": term,
            "evidence_a": ev_a,
            "evidence_b": ev_b,
            "category": str(item.get("category", "")).strip(),
            "reason": str(item.get("reason", "")).strip(),
        }
    if errors:
        preview = "\n - ".join(errors[:12])
        more = f"\n ... and {len(errors) - 12} more" if len(errors) > 12 else ""
        raise SystemExit(f"ERROR: LLM extraction integrity validation failed:\n - {preview}{more}")

    unified: dict[str, dict] = {}

    def make_row(word: str, count_a: int, count_b: int, source_mech: bool, source_llm: bool,
                 count_method: str, evidence_a: str = "", evidence_b: str = "", llm_category: str = "", llm_reason: str = "") -> dict:
        pa = round(count_a / na * 1000, 3)
        pb = round(count_b / nb * 1000, 3)
        return {
            "word": word,
            "count_a": count_a,
            "count_b": count_b,
            "per1000_a": pa,
            "per1000_b": pb,
            "avg_per1000": round((pa + pb) / 2, 4),
            "total": count_a + count_b,
            "overlap": count_a > 0 and count_b > 0,
            "source_mechanical": source_mech,
            "source_llm": source_llm,
            "count_method": count_method,
            "evidence_a": evidence_a,
            "evidence_b": evidence_b,
            "llm_category": llm_category,
            "llm_reason": llm_reason,
        }

    for r in mech_candidates:
        w = r["word"]
        unified[w] = make_row(w, int(r["count_a"]), int(r["count_b"]), True, False, "mechanical_token")

    llm_only_count = 0
    both_count = 0
    for term, item in llm_items.items():
        if term in unified:
            unified[term].update({
                "source_llm": True,
                "evidence_a": item["evidence_a"],
                "evidence_b": item["evidence_b"],
                "llm_category": item["category"],
                "llm_reason": item["reason"],
            })
            both_count += 1
        elif term in mech_rows:
            r = mech_rows[term]
            unified[term] = make_row(term, int(r["count_a"]), int(r["count_b"]), True, True, "mechanical_token",
                                     item["evidence_a"], item["evidence_b"], item["category"], item["reason"])
            both_count += 1
        else:
            ca = text_a.count(norm(term))
            cb = text_b.count(norm(term))
            unified[term] = make_row(term, ca, cb, False, True, "llm_phrase_substring",
                                     item["evidence_a"], item["evidence_b"], item["category"], item["reason"])
            llm_only_count += 1

    rows = sorted(unified.values(), key=lambda r: (-max(r["per1000_a"], r["per1000_b"]), -r["total"], r["word"]))
    meta = {
        "candidate_count": len(rows),
        "mechanical_candidate_count": len(mech_candidates),
        "llm_extracted_count": len(llm_items),
        "both_channel_count": both_count,
        "llm_only_count": llm_only_count,
        "count_method_note": "mechanical tokens use jieba token counts; LLM-only phrases use exact non-overlapping substring occurrences in cleaned text",
        "validation": "all LLM terms and evidence verified verbatim against cleaned texts",
    }
    write_json(out / "unified_candidates.json", {"meta": meta, "candidates": rows})

    fields = ["word", "source_mechanical", "source_llm", "count_method", "count_a", "count_b",
              "per1000_a", "per1000_b", "avg_per1000", "total", "overlap"]
    with (out / "channel_comparison.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows([{k: r.get(k, "") for k in fields} for r in rows])

    print(f"unified candidates: {len(rows)} (mechanical={len(mech_candidates)}, LLM extracted={len(llm_items)}, both={both_count}, LLM-only={llm_only_count})")
    print(f"wrote: {out / 'unified_candidates.json'}")
    print(f"wrote: {out / 'channel_comparison.csv'}")


if __name__ == "__main__":
    main()