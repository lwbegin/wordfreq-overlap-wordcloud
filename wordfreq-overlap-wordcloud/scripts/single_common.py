#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for the single-article word cloud mode."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from common import die, read_json, resolve_path, write_json


def validate_single_config(cfg: dict[str, Any]) -> None:
    art = cfg.get("article")
    if not isinstance(art, dict):
        die("config.article must be a single article object for single-article mode")
    for key in ("id", "file", "title"):
        if not art.get(key):
            die(f"config.article.{key} is required")
    if not cfg.get("output_dir"):
        die("config.output_dir is required")


def load_single_config(path: str | Path) -> tuple[dict[str, Any], Path]:
    cfg_path = Path(path).expanduser().resolve()
    if not cfg_path.is_file():
        die(f"config file not found: {cfg_path}")
    import json

    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"invalid JSON in config {cfg_path}: {exc}")
    validate_single_config(cfg)
    return cfg, cfg_path.parent


def single_article(cfg: dict[str, Any]) -> dict[str, Any]:
    return cfg["article"]


def single_output_dir(cfg: dict[str, Any], base: Path) -> Path:
    out = resolve_path(base, cfg["output_dir"])
    out.mkdir(parents=True, exist_ok=True)
    return out


__all__ = [
    "die",
    "load_single_config",
    "read_json",
    "resolve_path",
    "single_article",
    "single_output_dir",
    "validate_single_config",
    "write_json",
]