#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for the unified 1-or-2-article workflow."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from common import die, resolve_path


def load_unified_config(path: str | Path) -> tuple[dict[str, Any], Path]:
    cfg_path = Path(path).expanduser().resolve()
    if not cfg_path.is_file():
        die(f"config file not found: {cfg_path}")
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"invalid JSON in config {cfg_path}: {exc}")
    articles = cfg.get("articles")
    if articles is None and cfg.get("article"):
        articles = [cfg["article"]]
    if not isinstance(articles, list) or len(articles) not in (1, 2):
        die("config.articles must contain exactly one or two article objects (or provide a single config.article)")
    ids = []
    for idx, art in enumerate(articles):
        if not isinstance(art, dict):
            die(f"config.articles[{idx}] must be an object")
        for key in ("id", "file", "title"):
            if not art.get(key):
                die(f"config.articles[{idx}].{key} is required")
        ids.append(str(art["id"]))
    if len(set(ids)) != len(ids):
        die("article ids must be different")
    if not cfg.get("output_dir"):
        die("config.output_dir is required")
    cfg = dict(cfg)
    cfg["articles"] = articles
    return cfg, cfg_path.parent


def output_root(cfg: dict[str, Any], base: Path) -> Path:
    out = resolve_path(base, cfg["output_dir"])
    out.mkdir(parents=True, exist_ok=True)
    return out


def article_dir(out: Path, article_id: str) -> Path:
    p = out / "articles" / str(article_id)
    p.mkdir(parents=True, exist_ok=True)
    return p


def overlap_dir(out: Path) -> Path:
    p = out / "overlap"
    p.mkdir(parents=True, exist_ok=True)
    return p