#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unified Step 2: merge mechanical + LLM extraction for every article and for overlap.

Before running this, place one `llm_extracted_terms.json` (single-format, with
`term` + `evidence`) in each `<output_dir>/articles/<id>/` directory.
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge channels for per-article and optional overlap workspaces.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--no-audit", action="store_true", help="Skip LLM extraction merge and use mechanical baseline only")
    args = parser.parse_args()

    cfg, base = load_unified_config(args.config)
    out = output_root(cfg, base)
    if args.no_audit:
        print("no-audit mode: skipped channel merge")
        return

    articles = cfg["articles"]
    article_terms: dict[str, dict[str, dict]] = {}
    for art in articles:
        aid = str(art["id"])
        adir = out / "articles" / aid
        llm_path = adir / "llm_extracted_terms.json"
        if not llm_path.is_file():
            raise SystemExit(f"ERROR: missing {llm_path}; write LLM extraction for article {aid} first")
        data = json.loads(llm_path.read_text(encoding="utf-8"))
        terms = data.get("terms") if isinstance(data, dict) else None
        if not isinstance(terms, list):
            raise SystemExit(f"ERROR: {llm_path} must contain a terms array")
        article_terms[aid] = {str(x.get("term", "")).strip(): x for x in terms if isinstance(x, dict) and x.get("term")}
        run([sys.executable, str(SCRIPT_DIR / "merge_single_channels.py"), "--config", str(adir / "config_single.json")], adir)

    if len(articles) == 2:
        odir = out / "overlap"
        a, b = articles[0], articles[1]
        ida, idb = str(a["id"]), str(b["id"])
        ta = (out / "articles" / ida / f"cleaned_{ida}.txt").read_text(encoding="utf-8")
        tb = (out / "articles" / idb / f"cleaned_{idb}.txt").read_text(encoding="utf-8")
        union_terms = []
        seen = set()
        for aid in (ida, idb):
            for term in article_terms[aid]:
                if term in seen:
                    continue
                seen.add(term)
                nt = norm(term)
                in_a, in_b = nt in norm(ta), nt in norm(tb)
                ea = ""
                eb = ""
                if in_a:
                    cand = str(article_terms[ida].get(term, {}).get("evidence", "") or "").strip()
                    ea = cand if cand and norm(cand) in norm(ta) else sentence_evidence(ta, term)
                if in_b:
                    cand = str(article_terms[idb].get(term, {}).get("evidence", "") or "").strip()
                    eb = cand if cand and norm(cand) in norm(tb) else sentence_evidence(tb, term)
                base_item = article_terms[ida].get(term) or article_terms[idb].get(term) or {}
                union_terms.append({
                    "term": term,
                    "evidence_a": ea,
                    "evidence_b": eb,
                    "category": base_item.get("category", ""),
                    "reason": base_item.get("reason", ""),
                })
        (odir / "llm_extracted_terms.json").write_text(
            json.dumps({"note": "由两篇各自的独立 LLM 分词结果合并；不在某篇出现的词，该侧证据留空。", "terms": union_terms},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        run([sys.executable, str(SCRIPT_DIR / "merge_channels.py"), "--config", str(odir / "config.json")], odir)

    print("channel merge done. next: write llm_audit.json in each article dir, then run finalize_unified.py")


if __name__ == "__main__":
    main()