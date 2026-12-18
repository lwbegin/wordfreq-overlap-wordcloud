#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unified Step 1: prepare per-article single-mode dirs and optional overlap dir.

Accepts a config with 1 or 2 articles. For each article it creates:
  <output_dir>/articles/<id>/config_single.json
  <output_dir>/articles/<id>/cleaned_<id>.txt
  <output_dir>/articles/<id>/mechanical_frequency*.json/csv

If there are 2 articles it also creates <output_dir>/overlap/config.json and copies the
cleaned texts there, ready for the overlap-only pipeline.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from unified_common import article_dir, load_unified_config, output_root, overlap_dir

SCRIPT_DIR = Path(__file__).resolve().parent


def abs_optional(base: Path, value) -> str:
    if isinstance(value, str) and value.strip():
        p = Path(value).expanduser()
        if not p.is_absolute():
            p = base / p
        return str(p.resolve())
    return value


def run(cmd: list[str], cwd: Path) -> None:
    proc = subprocess.run(cmd, cwd=str(cwd), text=True)
    if proc.returncode != 0:
        raise SystemExit(proc.returncode)


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare unified 1-or-2-article workspace.")
    parser.add_argument("--config", required=True, help="Unified config.json (1 or 2 articles)")
    args = parser.parse_args()

    cfg, base = load_unified_config(args.config)
    out = output_root(cfg, base)
    articles = cfg["articles"]
    tok_cfg = dict(cfg.get("tokenization", {}) or {})
    if tok_cfg.get("user_dict_file"):
        tok_cfg["user_dict_file"] = abs_optional(base, tok_cfg["user_dict_file"])
    if tok_cfg.get("stopwords_file"):
        tok_cfg["stopwords_file"] = abs_optional(base, tok_cfg["stopwords_file"])

    cleaning = cfg.get("cleaning", {}) or {}
    audit_cfg = cfg.get("audit", {}) or {}
    selection = cfg.get("selection", {}) or {}
    structure_cfg = cfg.get("structure", {}) or {}
    single_chart_cfg = cfg.get("single_chart", {}) or {}
    max_words = int(selection.get("max_words", 80))
    count_mode = selection.get("count_mode", "concept")

    manifest = {
        "mode": "pair" if len(articles) == 2 else "single",
        "article_count": len(articles),
        "output_dir": str(out),
        "articles": [],
        "overlap": None,
    }

    resolved_articles = []
    for art in articles:
        aid = str(art["id"])
        art_src = dict(art)
        art_src["file"] = str((base / art["file"]).resolve()) if not Path(art["file"]).is_absolute() else art["file"]
        resolved_articles.append(art_src)

        adir = article_dir(out, aid)
        short = art_src.get("short_name") or aid
        title_tpl = single_chart_cfg.get("title_template") or "{short_name}｜核心用语词云"
        try:
            single_title = title_tpl.format(short_name=short, title=art_src["title"], author=art_src.get("author", ""), id=aid)
        except Exception:
            single_title = f"{short}｜核心用语词云"

        method_note = single_chart_cfg.get("method_note") or {
            "heading": "方法｜机械词频 + LLM分词 + LLM校验",
            "lines": ["机械词频与LLM独立分词形成候选池", "LLM复核价值、过滤噪声，程序计数"],
        }
        single_cfg = {
            "output_dir": ".",
            "article": art_src,
            "cleaning": cleaning,
            "tokenization": tok_cfg,
            "audit": {"candidate_pool_size": int(audit_cfg.get("candidate_pool_size", 0))},
            "selection": {"max_words": max_words, "count_mode": count_mode},
            "structure": structure_cfg,
            "chart": {
                "title": single_title,
                "html_name": single_chart_cfg.get("html_name", "single_wordcloud.html"),
                "png_name": single_chart_cfg.get("png_name", "single_wordcloud.png"),
                "method_note": method_note,
                "footer_note": single_chart_cfg.get("footer_note", ""),
            },
        }
        cfg_single_path = adir / "config_single.json"
        cfg_single_path.write_text(json.dumps(single_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        run([sys.executable, str(SCRIPT_DIR / "prepare_single_corpus.py"), "--config", str(cfg_single_path)], adir)
        run([sys.executable, str(SCRIPT_DIR / "count_single_frequencies.py"), "--config", str(cfg_single_path)], adir)
        manifest["articles"].append({
            "article_id": aid,
            "article_name": short,
            "article_title": art_src["title"],
            "single_dir": str(adir),
            "single_config": str(cfg_single_path),
            "cleaned_file": str(adir / f"cleaned_{aid}.txt"),
        })

    if len(articles) == 2:
        odir = overlap_dir(out)
        a, b = resolved_articles
        overlap_cfg = {
            "output_dir": ".",
            "articles": [a, b],
            "cleaning": cleaning,
            "tokenization": tok_cfg,
            "audit": audit_cfg,
            "selection": {
                "unique_each": int(selection.get("unique_each", 50)),
                "unique_each_b": int(selection.get("unique_each_b", selection.get("unique_each", 50))),
                "overlap": int(selection.get("overlap", 40)),
                "count_mode": count_mode,
            },
            "structure": structure_cfg,
            "chart": cfg.get("chart", {}) or {},
        }
        (odir / "config.json").write_text(json.dumps(overlap_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        for art in (a, b):
            aid = str(art["id"])
            src = out / "articles" / aid / f"cleaned_{aid}.txt"
            dst = odir / f"cleaned_{aid}.txt"
            shutil.copyfile(src, dst)
        run([sys.executable, str(SCRIPT_DIR / "count_frequencies.py"), "--config", str(odir / "config.json")], odir)
        manifest["overlap"] = {"dir": str(odir), "config": str(odir / "config.json")}

    (out / "unified_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"unified workspace ready: mode={manifest['mode']} articles={len(articles)} -> {out}")
    for item in manifest["articles"]:
        print(f"  - [{item['article_id']}] cleaned/mechanical ready: {item['single_dir']}")
    if manifest["overlap"]:
        print(f"  - overlap workspace ready: {manifest['overlap']['dir']}")
    print("next: write llm_extracted_terms.json in each article dir, then run merge_unified_articles.py")


if __name__ == "__main__":
    main()