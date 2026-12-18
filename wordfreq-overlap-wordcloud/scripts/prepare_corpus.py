#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 1: crop and clean two raw Chinese texts using a JSON config."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from common import article_pair, load_config, output_dir, resolve_path, write_json


def crop_text(text: str, start_marker: str | None, end_marker: str | None, label: str) -> tuple[str, dict]:
    info = {"start_marker": start_marker or "", "end_marker": end_marker or "", "cropped": False}
    start_idx = 0
    if start_marker:
        pos = text.find(start_marker)
        if pos < 0:
            raise ValueError(f"[{label}] start_marker not found: {start_marker!r}")
        start_idx = pos
        info["cropped"] = True
    end_idx = len(text)
    if end_marker:
        pos = text.find(end_marker, start_idx + (len(start_marker) if start_marker else 0))
        if pos < 0:
            raise ValueError(f"[{label}] end_marker not found after start: {end_marker!r}")
        end_idx = pos
        info["cropped"] = True
    return text[start_idx:end_idx], info


def clean_text(text: str, cleaning: dict) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\u3000]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    if cleaning.get("strip_urls", True):
        text = re.sub(r"https?://\S+|www\.\S+", " ", text, flags=re.IGNORECASE)
    if cleaning.get("strip_citation_brackets", True):
        text = re.sub(r"\[\s*\d+(?:\s*[,，、\-–]\s*\d+)*\s*\]", "", text)
    if cleaning.get("strip_markdown", False):
        text = re.sub(r"```.*?```", " ", text, flags=re.S)
        text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)
        text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    if cleaning.get("strip_html_tags", False):
        text = re.sub(r"<[^>]+>", " ", text)
    if isinstance(cleaning.get("extra_regex"), list):
        for pattern in cleaning["extra_regex"]:
            text = re.sub(str(pattern), " ", text)
    return text.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Crop and clean two article texts.")
    parser.add_argument("--config", required=True, help="Path to config.json")
    args = parser.parse_args()

    cfg, base = load_config(args.config)
    out = output_dir(cfg, base)
    cleaning = cfg.get("cleaning", {}) or {}
    a, b = article_pair(cfg)

    stats = {"articles": {}}
    for art in (a, b):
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
        stats["articles"][art["id"]] = {
            "source_file": str(src),
            "raw_chars": len(raw),
            "cleaned_chars": len(cleaned),
            "cjk_chars": cjk,
            "cleaned_file": str(dst),
            **crop_info,
        }
    write_json(out / "corpus_stats.json", stats)
    for art in (a, b):
        s = stats["articles"][art["id"]]
        print(f"[{art['id']}] cleaned_chars={s['cleaned_chars']} cjk={s['cjk_chars']} -> {s['cleaned_file']}")


if __name__ == "__main__":
    main()