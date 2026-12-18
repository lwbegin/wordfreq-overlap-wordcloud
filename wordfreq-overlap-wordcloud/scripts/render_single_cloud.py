#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-article Step 7: render a one-article ellipse word cloud (HTML + PNG)."""

from __future__ import annotations

import argparse
import math
import random
from html import escape

from render_venn_cloud import W, H, find_chromium, screenshot
from single_common import load_single_config, read_json, resolve_path, single_output_dir, write_json

# One large soft ellipse: keeps the same canvas rhythm as the two-article chart.
E = (800.0, 512.0, 580.0, 340.0)

# High / mid / low tiers: same locked font ladder as the overlap chart.
TIER_BASE = [
    {"font": 22.1, "count": 8.1, "weight": 665, "h": 24.1},
    {"font": 20.3, "count": 7.7, "weight": 600, "h": 22.3},
    {"font": 18.6, "count": 7.4, "weight": 552, "h": 20.6},
]
COLORS = ["#206DA2", "#3689BE", "#549BC8"]


def inside_ellipse(x: float, y: float, e=E, k: float = 1.0) -> bool:
    cx, cy, rx, ry = e
    return ((x - cx) / (rx * k)) ** 2 + ((y - cy) / (ry * k)) ** 2 <= 1.0


def region_ok(x: float, y: float, w: float, h: float, margin: float = 18.0) -> bool:
    """The word's bounding rectangle must sit completely inside the ellipse."""
    k = 1.0 - margin / E[2]
    x0, x1 = x - w / 2, x + w / 2
    y0, y1 = y - h / 2, y + h / 2
    pts = [(x0, y0), (x1, y0), (x0, y1), (x1, y1),
           ((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1),
           (x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)]
    return all(inside_ellipse(px, py, E, k) for px, py in pts)


def estimate_width(word: str, count_text: str, fs: float, cs: float) -> float:
    cjk = sum(1 for c in word if ord(c) > 127)
    latin = len(word) - cjk
    w_word = cjk * fs * 1.02 + latin * fs * 0.58
    w_count = sum(cs * (0.62 if c in "0123456789" else 0.35) for c in count_text)
    return w_word + (6 if count_text else 0) + w_count + 6


def overlaps(a, b, gap_x: float = 10.0, gap_y: float = 5.0) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return abs(ax - bx) < (aw + bw) / 2 + gap_x and abs(ay - by) < (ah + bh) / 2 + gap_y


def prepare(rows, scale: float = 1.0):
    items = [{"word": str(r["word"]), "count_text": str(r.get("count_text", r.get("count", ""))),
              "rate": float(r.get("rate", r.get("count", 0)))} for r in rows]
    n = len(items)
    if n == 0:
        return []
    cut1 = max(1, n // 3)
    cut2 = max(cut1, (2 * n) // 3)
    ranked = sorted(range(n), key=lambda i: (-items[i]["rate"], items[i]["word"]))
    for rank, i in enumerate(ranked):
        tier = 0 if rank < cut1 else (1 if rank < cut2 else 2)
        base = TIER_BASE[tier]
        fs = round(base["font"] * scale, 1)
        cs = round(base["count"] * scale, 1)
        item = items[i]
        item.update({
            "tier": tier,
            "fs": fs,
            "cs": cs,
            "fw": base["weight"],
            "h": round(max(base["h"] * scale, fs * 1.06), 1),
            "w": estimate_width(item["word"], item["count_text"], fs, cs),
        })
    return items


def pack(words, seed: int):
    if not words:
        return []
    rng = random.Random(seed)
    items = [dict(it) for it in words]
    order = sorted(items, key=lambda it: (-it["rate"], -it["w"], it["word"]))
    rank_of = {id(it): r for r, it in enumerate(order)}
    n = len(order)
    cx0, cy0, rx, ry = E
    placed = []
    nang = 144
    step = 6.0
    rmax = max(rx, ry) * 1.12

    for it in order:
        rank = rank_of[id(it)]
        w, h = it["w"], it["h"]
        offset = rng.random() * 2 * math.pi / nang
        rays = []
        rmax_word = 0.0
        for k in range(nang):
            ang = offset + 2 * math.pi * k / nang
            ca, sa = math.cos(ang), math.sin(ang)
            runs = []
            cur = None
            for j in range(int(rmax / step) + 1):
                r = j * step
                if region_ok(cx0 + r * ca, cy0 + r * sa, w, h, margin=18.0):
                    if cur is None:
                        cur = [r, r]
                    else:
                        cur[1] = r
                elif cur is not None:
                    runs.append((cur[0], cur[1]))
                    cur = None
            if cur is not None:
                runs.append((cur[0], cur[1]))
            if runs:
                rdir = max(b for _, b in runs)
                rays.append((ca, sa, runs, rdir))
                rmax_word = max(rmax_word, rdir)
        if not rays:
            raise RuntimeError(f"ellipse cannot fit word box: {it['word']}")
        rays = [rr for rr in rays if rr[3] >= 0.45 * rmax_word]
        if not rays:
            raise RuntimeError(f"no usable ray for word: {it['word']}")

        # High-frequency words sit near the centre; lower-frequency words fill outward.
        target_rho = min(0.985, 0.985 * math.sqrt((rank + 0.5) / n))
        want = (rank * 2.399963229728653 + seed * 0.618) % (2 * math.pi)
        deltas = [0.0]
        for dd in range(2, 104, 2):
            deltas += [dd / 100.0, -dd / 100.0]
        found = None
        for dd in deltas:
            rho = target_rho + dd
            if rho < 0 or rho > 1.0:
                continue
            ring = []
            for ca, sa, runs, rdir in rays:
                desired = rho * rdir
                best_r, best_err = None, 1e9
                for lo, hi in runs:
                    rr = min(max(desired, lo), hi)
                    err = abs(rr - desired)
                    if err < best_err:
                        best_r, best_err = rr, err
                if best_r is None or best_err > max(10.0, 0.05 * rdir):
                    continue
                x = cx0 + best_r * ca
                y = cy0 + best_r * sa
                if not region_ok(x, y, w, h, margin=16.0):
                    continue
                cand = (x, y, w, h)
                if any(overlaps(cand, p["box"], 8, 4) for p in placed):
                    continue
                ring.append((math.atan2(sa, ca), cand))
            if ring:
                def adiff(a):
                    return abs((a - want + math.pi) % (2 * math.pi) - math.pi)
                found = min(ring, key=lambda t: adiff(t[0]))[1]
                break
        if found is None:
            raise RuntimeError(f"cannot place word: {it['word']} rank={rank}")
        it["box"] = found
        placed.append(it)
    return placed


def layout(data):
    last_exc = None
    for scale in (1.0, 0.92, 0.84, 0.76, 0.68, 0.60, 0.52):
        try:
            return pack(prepare(data.get("words", []), scale), 202612181), scale
        except RuntimeError as exc:
            last_exc = exc
    raise SystemExit(f"ERROR: single-cloud layout failed after retries: {last_exc}")


def bounds(items):
    if not items:
        return None
    xs0 = min(it["box"][0] - it["box"][2] / 2 for it in items)
    xs1 = max(it["box"][0] + it["box"][2] / 2 for it in items)
    ys0 = min(it["box"][1] - it["h"] / 2 for it in items)
    ys1 = max(it["box"][1] + it["h"] / 2 for it in items)
    return [round(xs0, 1), round(xs1, 1), round(ys0, 1), round(ys1, 1)]


def render_words(items):
    out = []
    for it in items:
        x, y, _, _ = it["box"]
        color = COLORS[it["tier"]]
        out.append(
            f'<div class="word" style="left:{x:.1f}px;top:{y:.1f}px;color:{color};font-size:{it["fs"]}px;font-weight:{it["fw"]};">'
            f'<span class="w">{escape(it["word"])}</span>'
            f'<span class="c" style="font-size:{it["cs"]}px;">{escape(it["count_text"])}</span></div>'
        )
    return "\n".join(out)


def method_html(method):
    if isinstance(method, dict):
        heading = escape(str(method.get("heading", "")))
        lines = [escape(str(x)) for x in method.get("lines", []) if str(x).strip()]
        return f"<b>{heading}</b>" + "<br>".join(lines)
    parts = [escape(str(x)) for x in str(method or "").splitlines() if str(x).strip()]
    if not parts:
        return ""
    return f"<b>{parts[0]}</b>" + "<br>".join(parts[1:])


def build_html(data, cfg):
    meta = data["meta"]
    items, scale = layout(data)
    art = meta.get("article", {})
    summary = meta.get("summary", {})
    title = str(meta.get("title", "单篇文章核心用语词云"))
    title_fs = 40 if len(title) <= 20 else max(22.0, min(40.0, 760.0 / max(1, len(title))))
    method_txt = method_html(meta.get("method_note"))
    selected = len(items)
    tokens = int(summary.get("tokens", 0))
    vocab = int(summary.get("vocab", 0))
    short_name = escape(str(art.get("short_name", "文章")))
    art_title = escape(str(art.get("title", "")))

    html = f"""<!DOCTYPE html>
<html lang="zh-CN" data-canvas-width="{W}" data-canvas-height="{H}" style="width:{W}px;height:{H}px;">
<head>
<meta charset="UTF-8">
<title>{escape(title)}</title>
<style>
@font-face {{
  font-family: "Source Han Sans SC VF";
  src: url("https://lf-flow-web-cdn.doubao.com/obj/flow-doubao/doubao/infinite-canvas/fonts/v1/source-han-sans-sc-vf/source-han-sans-sc-vf.otf") format("opentype");
  font-weight: 250 900;
  font-style: normal;
  font-display: swap;
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0; padding: 0; width: {W}px; height: {H}px; overflow: hidden;
  background: #FAF9F6;
  font-family: "Source Han Sans SC VF", "PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
  color: #23242A;
}}
main {{ position: relative; width: {W}px; height: {H}px; overflow: hidden; background: #FAF9F6; }}
.method {{
  position: absolute; left: 64px; top: 27px; width: 330px;
  font-size: 12px; line-height: 1.6; color: #6F6B65; font-weight: 440;
}}
.method b {{ display: block; margin-bottom: 2px; font-size: 13px; font-weight: 650; letter-spacing: .2px; color: #34373D; }}
h1 {{
  position: absolute; left: 50%; top: 25px; transform: translateX(-50%);
  margin: 0; width: 760px; text-align: center; white-space: nowrap;
  font-size: {title_fs:.1f}px; line-height: 1.2; font-weight: 760; letter-spacing: -.3px;
  color: #202328;
}}
.meta {{
  position: absolute; right: 64px; top: 27px; text-align: right; width: 370px;
  font-size: 12px; line-height: 1.62; color: #7E7A72; font-weight: 450;
}}
.meta b {{ color: #2A2D33; font-weight: 650; font-size: 15px; font-variant-numeric: tabular-nums; }}
.meta .art-title {{
  display: block; margin-top: 2px; width: 370px; white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis; font-size: 11.5px; color: #8A857C;
}}
.stage {{ position: absolute; inset: 0; width: {W}px; height: {H}px; }}
svg {{ position: absolute; left: 0; top: 0; width: {W}px; height: 960px; }}
.word {{
  position: absolute; transform: translate(-50%, -50%);
  white-space: nowrap; line-height: 1; letter-spacing: -.15px;
  display: flex; align-items: baseline; gap: 4px;
}}
.word .c {{
  color: #625E58; font-weight: 500; opacity: .74;
  letter-spacing: -.2px; font-variant-numeric: tabular-nums;
}}
.footer {{
  position: absolute; left: 64px; right: 64px; bottom: 22px;
  display: flex; align-items: flex-start; justify-content: space-between; gap: 48px;
  font-size: 12px; line-height: 1.55; color: #78746C; font-weight: 420;
}}
.legend {{ display: flex; align-items: center; gap: 18px; white-space: nowrap; color: #635F59; }}
.dot {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 7px; vertical-align: 1px; }}
.dot.t0 {{ background: #206DA2; }}
.dot.t1 {{ background: #3689BE; }}
.dot.t2 {{ background: #549BC8; }}
.note {{ text-align: right; max-width: 1010px; }}
.bottom-safe {{ flex: 0 0 18px; height: 18px; margin-top: auto; }}
</style>
</head>
<body style="width:{W}px;height:{H}px;">
<main data-canvas-root style="width:{W}px;height:{H}px;">
  <div class="method">{method_txt}</div>
  <h1>{escape(title)}</h1>
  <div class="meta"><b>{selected}</b> 入图词型 · 有效词 <b>{tokens:,}</b> · 词型 <b>{vocab:,}</b><span class="art-title">{short_name} · 《{art_title}》</span></div>

  <div class="stage">
    <svg viewBox="0 0 1600 960" aria-hidden="true">
      <ellipse cx="{E[0]}" cy="{E[1]}" rx="{E[2]}" ry="{E[3]}" fill="#DCE8F0" fill-opacity=".58"/>
      <ellipse cx="{E[0]}" cy="{E[1]}" rx="{E[2]}" ry="{E[3]}" fill="none" stroke="#A7C3D4" stroke-opacity=".42" stroke-width="1.4"/>
    </svg>
    {render_words(items)}
  </div>

  <div class="footer">
    <div class="legend">
      <span><i class="dot t0"></i>高频词</span>
      <span><i class="dot t1"></i>中频词</span>
      <span><i class="dot t2"></i>低频词</span>
    </div>
    <div class="note">{escape(str(meta.get('footer_note', '字号与色深越大表示词频越高；词旁小字为出现次数。')))}</div>
  </div>
  <div class="bottom-safe" data-canvas-bottom-safe-area="18"></div>
</main>
</body>
</html>
"""
    report = {
        "status": "ok",
        "scale": scale,
        "region_counts": {"single": len(items)},
        "bounds": {"single": bounds(items)},
        "ellipse": list(E),
    }
    return html, report


def main() -> None:
    parser = argparse.ArgumentParser(description="Render a single-article word cloud HTML and PNG.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--data", default=None, help="chart data JSON (default: <output_dir>/chart_data_single_<mode>.json)")
    parser.add_argument("--html", default=None)
    parser.add_argument("--png", default=None)
    parser.add_argument("--no-png", action="store_true")
    args = parser.parse_args()

    cfg, base = load_single_config(args.config)
    out = single_output_dir(cfg, base)
    chart_cfg = cfg.get("chart", {}) or {}
    data_path = resolve_path(base, args.data) if args.data else None
    if data_path is None:
        sel_cfg = cfg.get("selection", {}) or {}
        mode = sel_cfg.get("count_mode", "concept")
        candidates = [
            out / f"chart_data_single_{mode}.json",
            out / f"chart_data_single_{'surface' if mode == 'concept' else 'concept'}.json",
            out / "chart_data_single_no_audit.json",
        ]
        data_path = next((p for p in candidates if p.is_file()), out / f"chart_data_single_{mode}.json")
    data = read_json(data_path)
    html, report = build_html(data, cfg)
    html_path = resolve_path(base, args.html) if args.html else out / (chart_cfg.get("html_name", "single_wordcloud.html"))
    png_path = resolve_path(base, args.png) if args.png else out / (chart_cfg.get("png_name", "single_wordcloud.png"))
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html, encoding="utf-8")
    report.update({"html": str(html_path), "png": None if args.no_png else str(png_path), "data": str(data_path)})
    if not args.no_png:
        shot = screenshot(html_path, png_path)
        report["screenshot"] = shot
        if shot.get("domOverlapCount", 0) > 0:
            report["status"] = "warning"
    write_json(out / "render_report.json", report)
    print(f"wrote: {html_path}")
    if report.get("png"):
        print(f"wrote: {report['png']}")
    print(f"layout scale={report['scale']} words={report['region_counts']['single']} status={report['status']}")
    if "screenshot" in report:
        print(f"DOM words={report['screenshot'].get('wordCount')} overlaps={report['screenshot'].get('domOverlapCount')}")
    if report["status"] != "ok":
        raise SystemExit("ERROR: render validation warning; inspect render_report.json")


if __name__ == "__main__":
    main()