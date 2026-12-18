#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-article Step 1: crop and clean one raw Chinese text using a JSON config."""

from __future__ import annotations

import argparse
import re

from prepare_corpus import clean_text, crop_text
from single_common import load_single_config, resolve_path, single_article, single_output_dir, write_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Crop and clean one article text.")
    parser.add_argument("--config", required=True, help="Path to single-article config.json")
    args = parser.parse_args()

    cfg, base = load_single_config(args.config)
    out = single_output_dir(cfg, base)
    cleaning = cfg.get("cleaning", {}) or {}
    art = single_article(cfg)

    src = resolve_path(base, art["file"])
    if not src.is_file():
        raise SystemExit(f"ERROR: corpus file not found for {art['id']}: {src}")
    raw = src.read_text(encoding="utf-8", errors="ignore")
    cropped, crop_info = crop_text(raw, art.get("start_marker"), art.get("end_marker"), art["id"])
    cleaned = clean_text(cropped, cleaning)
    if not cleaned.strip():
        raise SystemExit(f"ERROR: cleaned text is empty for {art['id']}")
    dst = out / f"cleaned_{art['id']}.txt"
    dst.write_text(cleaned, encoding="utf-8")
    cjk = len(re.findall(r"[\u4e00-\u9fff]", cleaned))
    stats = {
        "article": {
            "id": art["id"],
            "short_name": art.get("short_name", art["id"]),
            "author": art.get("author", ""),
            "title": art["title"],
            "source_file": str(src),
            "raw_chars": len(raw),
            "cleaned_chars": len(cleaned),
            "cjk_chars": cjk,
            "cleaned_file": str(dst),
            **crop_info,
        }
    }
    write_json(out / "corpus_stats.json", stats)
    print(f"[{art['id']}] cleaned_chars={len(cleaned)} cjk={cjk} -> {dst}")


if __name__ == "__main__":
    main()