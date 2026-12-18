#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 7: render the three-region ellipse word cloud (HTML + PNG)."""

from __future__ import annotations

import argparse
import json
import math
import os
import random
from html import escape
from pathlib import Path

from common import load_config, output_dir, read_json, resolve_path, write_json

W, H = 1600, 1000
E_LEFT = (600.0, 532.0, 500.0, 368.0)
E_RIGHT = (1000.0, 532.0, 500.0, 368.0)

# High / mid / low tiers: font, count, weight, box height
TIER_BASE = [
    {"font": 22.1, "count": 8.1, "weight": 665, "h": 24.1},
    {"font": 20.3, "count": 7.7, "weight": 600, "h": 22.3},
    {"font": 18.6, "count": 7.4, "weight": 552, "h": 20.6},
]
COLORS = {
    "left": ["#206DA2", "#3689BE", "#549BC8"],
    "overlap": ["#7E36B1", "#8D50BE", "#A474CC"],
    "right": ["#B5521C", "#BF6C2E", "#CC8950"],
}


def norm_inside(x, y, e, k=1.0):
    cx, cy, rx, ry = e
    return ((x - cx) / (rx * k)) ** 2 + ((y - cy) / (ry * k)) ** 2 <= 1.0


def region_ok(x, y, w, h, region, margin=7.0):
    """The label rectangle must sit completely inside the chosen region."""
    x0, x1 = x - w / 2, x + w / 2
    y0, y1 = y - h / 2, y + h / 2
    if region in ("left", "overlap"):
        k = 1.0 - margin / E_LEFT[2]
        for px in (x0, x1):
            for py in (y0, y1):
                if not norm_inside(px, py, E_LEFT, k):
                    return False
    if region in ("right", "overlap"):
        k = 1.0 - margin / E_RIGHT[2]
        for px in (x0, x1):
            for py in (y0, y1):
                if not norm_inside(px, py, E_RIGHT, k):
                    return False
    if region == "left":
        k = 1.0 + margin / E_RIGHT[2]
        for t in [i / 8 for i in range(9)]:
            px = x0 + (x1 - x0) * t
            for py in (y0, y1):
                if norm_inside(px, py, E_RIGHT, k):
                    return False
            py = y0 + (y1 - y0) * t
            for px in (x0, x1):
                if norm_inside(px, py, E_RIGHT, k):
                    return False
        if norm_inside(x, y, E_RIGHT, 1.0):
            return False
    if region == "right":
        k = 1.0 + margin / E_LEFT[2]
        for t in [i / 8 for i in range(9)]:
            px = x0 + (x1 - x0) * t
            for py in (y0, y1):
                if norm_inside(px, py, E_LEFT, k):
                    return False
            py = y0 + (y1 - y0) * t
            for px in (x0, x1):
                if norm_inside(px, py, E_LEFT, k):
                    return False
        if norm_inside(x, y, E_LEFT, 1.0):
            return False
    return True


def estimate_width(word, count_text, fs, cs):
    cjk = sum(1 for c in word if ord(c) > 127)
    latin = len(word) - cjk
    w_word = cjk * fs + latin * fs * 0.56
    w_count = sum(cs * (0.58 if c in "0123456789/." else 0.35) for c in count_text)
    return w_word + (6 if count_text else 0) + w_count + 4


def overlaps(a, b, gap_x=10.0, gap_y=5.0):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return abs(ax - bx) < (aw + bw) / 2 + gap_x and abs(ay - by) < (ah + bh) / 2 + gap_y


def region_center(region):
    if region == "overlap":
        return 800.0, 532.0
    if region == "left":
        return 396.0, 532.0
    return 1204.0, 532.0


def prepare(rows, side, scale=1.0):
    items = [{"word": str(r["word"]), "count_text": str(r["count_text"]), "rate": float(r["rate"])} for r in rows]
    n = len(items)
    if n == 0:
        return []
    cut1, cut2 = n // 3, (2 * n) // 3
    ranked = sorted(range(n), key=lambda i: (-items[i]["rate"], items[i]["word"]))
    for rank, i in enumerate(ranked):
        tier = 0 if rank < cut1 else (1 if rank < cut2 else 2)
        base = TIER_BASE[tier]
        fs = round(base["font"] * scale, 1)
        cs = round(base["count"] * scale, 1)
        h = round(base["h"] * scale, 1)
        item = items[i]
        item.update({"tier": tier, "fs": fs, "cs": cs, "fw": base["weight"], "h": h})
        if side == "overlap":
            item["h"] = round(fs + cs + 3, 1)
            item["w"] = estimate_width(item["word"], "", fs, cs)
        else:
            item["w"] = estimate_width(item["word"], item["count_text"], fs, cs)
    return items


def pack(words, region, seed):
    if not words:
        return []
    rng = random.Random(seed)
    items = [dict(it) for it in words]
    order = sorted(items, key=lambda it: (-it["rate"], -it["w"], it["word"]))
    rank_of = {id(it): r for r, it in enumerate(order)}
    n = len(order)
    cx0, cy0 = region_center(region)
    placed = []
    nang = 144
    step = 6.0
    rmax = 564.0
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
                if region_ok(cx0 + r * ca, cy0 + r * sa, w, h, region, margin=9.0):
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
            raise RuntimeError(f"region center cannot fit word box: {it['word']} / {region}")
        rays = [rr for rr in rays if rr[3] >= 0.50 * rmax_word]
        if not rays:
            raise RuntimeError(f"no usable long ray: {it['word']} / {region}")
        target_rho = min(0.985, 0.985 * math.sqrt((rank + 0.5) / n))
        want = (rank * 2.399963229728653 + seed * 0.618) % (2 * math.pi)
        deltas = [0.0]
        for dd in range(2, 102, 2):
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
                if best_r is None or best_err > max(9.0, 0.045 * rdir):
                    continue
                x = cx0 + best_r * ca
                y = cy0 + best_r * sa
                if not region_ok(x, y, w, h, region, margin=8.0):
                    continue
                cand = (x, y, w, h)
                if any(overlaps(cand, p["box"], 6, 3) for p in placed):
                    continue
                ring.append((math.atan2(sa, ca), cand))
            if ring:
                def adiff(a):
                    return abs((a - want + math.pi) % (2 * math.pi) - math.pi)
                found = min(ring, key=lambda t: adiff(t[0]))[1]
                break
        if found is None:
            raise RuntimeError(f"cannot place word: {it['word']} / {region} rank={rank}")
        it["box"] = found
        placed.append(it)
    return placed


def layout(data):
    last_exc = None
    for scale in (1.0, 0.9, 0.8, 0.7, 0.6):
        try:
            left = pack(prepare(data.get("left", []), "left", scale), "left", 202612181)
            overlap = pack(prepare(data.get("overlap", []), "overlap", scale), "overlap", 202612201)
            right = pack(prepare(data.get("right", []), "right", scale), "right", 202612191)
            return left, overlap, right, scale
        except RuntimeError as exc:
            last_exc = exc
    raise SystemExit(f"ERROR: chart layout failed after retries: {last_exc}")


def bounds(items):
    if not items:
        return None
    xs0 = min(it["box"][0] - it["box"][2] / 2 for it in items)
    xs1 = max(it["box"][0] + it["box"][2] / 2 for it in items)
    ys0 = min(it["box"][1] - it["h"] / 2 for it in items)
    ys1 = max(it["box"][1] + it["h"] / 2 for it in items)
    return [round(xs0, 1), round(xs1, 1), round(ys0, 1), round(ys1, 1)]


def render_words(items, cls):
    out = []
    for it in items:
        x, y, _, _ = it["box"]
        color = COLORS[cls][it["tier"]]
        out.append(
            f'<div class="word {cls}" style="left:{x:.1f}px;top:{y:.1f}px;color:{color};font-size:{it["fs"]}px;font-weight:{it["fw"]};">'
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


def build_html(data, cfg, seed_label=""):
    meta = data["meta"]
    left_items, overlap_items, right_items, scale = layout(data)
    left_meta, right_meta = meta["left"], meta["right"]
    title = str(meta.get("title", "两篇文章用语分布与重叠比较"))
    title_fs = 40 if len(title) <= 20 else max(22.0, min(40.0, 760.0 / max(1, len(title))))
    method_txt = method_html(meta.get("method_note"))
    summary = meta.get("summary", {})
    jaccard = float(summary.get("jaccard", 0)) * 100
    overlap_count = len(overlap_items)
    tokens_a, tokens_b = int(summary.get("tokens_a", left_meta.get("tokens", 0))), int(summary.get("tokens_b", right_meta.get("tokens", 0)))

    left_label = escape(str(left_meta.get("unique_label", f"{left_meta.get('short_name', '文章A')}独有")))
    right_label = escape(str(right_meta.get("unique_label", f"{right_meta.get('short_name', '文章B')}独有")))
    overlap_label = escape(str(meta.get("overlap_label", "重叠")))
    overlap_sub = f"两侧均出现 · 前{overlap_count}词" if overlap_count else "暂无重叠词"
    title_a = escape(str(left_meta.get("title", "")))
    title_b = escape(str(right_meta.get("title", "")))
    if not title_a:
        title_a = "正文"
    else:
        title_a = f"《{title_a}》"
    if not title_b:
        title_b = "正文"
    else:
        title_b = f"《{title_b}》"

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
main {{
  position: relative; width: {W}px; height: {H}px; overflow: hidden;
  background: #FAF9F6;
}}
.method {{
  position: absolute; left: 64px; top: 27px; width: 318px;
  font-size: 12px; line-height: 1.6; color: #6F6B65; font-weight: 440;
}}
.method b {{
  display: block; margin-bottom: 2px; font-size: 13px; font-weight: 650;
  letter-spacing: .2px; color: #34373D;
}}
h1 {{
  position: absolute; left: 50%; top: 25px; transform: translateX(-50%);
  margin: 0; width: 760px; text-align: center; white-space: nowrap;
  font-size: {title_fs:.1f}px; line-height: 1.2; font-weight: 760; letter-spacing: -.3px;
  color: #202328;
}}
.meta {{
  position: absolute; right: 64px; top: 29px; text-align: right; width: 300px;
  font-size: 12px; line-height: 1.62; color: #7E7A72; font-weight: 450;
}}
.meta b {{ color: #2A2D33; font-weight: 650; font-size: 15px; font-variant-numeric: tabular-nums; }}
.stage {{ position: absolute; inset: 0; width: {W}px; height: {H}px; }}
svg {{ position: absolute; left: 0; top: 0; width: {W}px; height: 900px; }}
.shape-label {{
  position: absolute; font-size: 16px; line-height: 1.25; font-weight: 700;
  letter-spacing: .4px;
}}
.shape-label small {{
  display: block; margin-top: 4px; font-size: 11.5px; line-height: 1.36;
  font-weight: 450; letter-spacing: 0; opacity: .78;
}}
.label-left {{ left: 64px; top: 106px; width: 470px; color: #206DA2; }}
.label-overlap {{ left: 50%; top: 112px; transform: translateX(-50%); width: auto; white-space: nowrap; text-align: center; color: #7E36B1; }}
.label-right {{ right: 64px; top: 106px; width: 470px; text-align: right; color: #B5521C; }}
.word {{
  position: absolute; transform: translate(-50%, -50%);
  white-space: nowrap; line-height: 1; letter-spacing: -.15px;
  display: flex; align-items: baseline; gap: 4px;
}}
.word .c {{
  color: #625E58; font-weight: 500; opacity: .78;
  letter-spacing: -.2px; font-variant-numeric: tabular-nums;
}}
.word.overlap {{ flex-direction: column; align-items: center; gap: 1px; }}
.word.overlap .c {{ opacity: .68; font-weight: 480; letter-spacing: 0; }}
.footer {{
  position: absolute; left: 64px; right: 64px; bottom: 22px;
  display: flex; align-items: flex-start; justify-content: space-between; gap: 48px;
  font-size: 12px; line-height: 1.55; color: #78746C; font-weight: 420;
}}
.legend {{ display: flex; align-items: center; gap: 20px; white-space: nowrap; color: #635F59; }}
.dot {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 7px; vertical-align: 1px; }}
.dot.left {{ background: #3689BE; }}
.dot.overlap {{ background: #8D50BE; }}
.dot.right {{ background: #BF6C2E; }}
.note {{ text-align: right; max-width: 960px; }}
.bottom-safe {{ flex: 0 0 18px; height: 18px; margin-top: auto; }}
</style>
</head>
<body style="width:{W}px;height:{H}px;">
<main data-canvas-root style="width:{W}px;height:{H}px;">
  <div class="method">{method_txt}</div>
  <h1>{escape(title)}</h1>
  <div class="meta"><b>{overlap_count}</b> 重叠词型 · <b>{jaccard:.1f}%</b> 词型 Jaccard<br>有效词 {escape(str(left_meta.get('short_name', 'A')))} <b>{tokens_a:,}</b> / {escape(str(right_meta.get('short_name', 'B')))} <b>{tokens_b:,}</b></div>

  <div class="stage">
    <svg viewBox="0 0 1600 900" aria-hidden="true">
      <defs>
        <clipPath id="clipRight"><ellipse cx="{E_RIGHT[0]}" cy="{E_RIGHT[1]}" rx="{E_RIGHT[2]}" ry="{E_RIGHT[3]}"/></clipPath>
      </defs>
      <ellipse cx="{E_LEFT[0]}" cy="{E_LEFT[1]}" rx="{E_LEFT[2]}" ry="{E_LEFT[3]}" fill="#CFE3D8" fill-opacity=".48"/>
      <ellipse cx="{E_RIGHT[0]}" cy="{E_RIGHT[1]}" rx="{E_RIGHT[2]}" ry="{E_RIGHT[3]}" fill="#D4D2EA" fill-opacity=".48"/>
      <ellipse cx="{E_LEFT[0]}" cy="{E_LEFT[1]}" rx="{E_LEFT[2]}" ry="{E_LEFT[3]}" fill="#F0DFC6" fill-opacity=".60" clip-path="url(#clipRight)"/>
      <ellipse cx="{E_LEFT[0]}" cy="{E_LEFT[1]}" rx="{E_LEFT[2]}" ry="{E_LEFT[3]}" fill="none" stroke="#9FB9AD" stroke-opacity=".46" stroke-width="1.4"/>
      <ellipse cx="{E_RIGHT[0]}" cy="{E_RIGHT[1]}" rx="{E_RIGHT[2]}" ry="{E_RIGHT[3]}" fill="none" stroke="#A9A4C4" stroke-opacity=".44" stroke-width="1.4"/>
    </svg>

    <div class="shape-label label-left">{left_label}<small>{title_a}</small></div>
    <div class="shape-label label-overlap">{overlap_label}<small>{overlap_sub}</small></div>
    <div class="shape-label label-right">{right_label}<small>{title_b}</small></div>

    {render_words(left_items, "left")}
    {render_words(overlap_items, "overlap")}
    {render_words(right_items, "right")}
  </div>

  <div class="footer">
    <div class="legend">
      <span><i class="dot left"></i>{left_label}</span>
      <span><i class="dot overlap"></i>{overlap_label}</span>
      <span><i class="dot right"></i>{right_label}</span>
    </div>
    <div class="note">{escape(str(meta.get('footer_note', '独有词为原始次数，重叠词为每千有效词次。')))}</div>
  </div>
  <div class="bottom-safe" data-canvas-bottom-safe-area="18"></div>
</main>
</body>
</html>
"""
    report = {
        "status": "ok",
        "scale": scale,
        "region_counts": {"left": len(left_items), "overlap": len(overlap_items), "right": len(right_items)},
        "bounds": {"left": bounds(left_items), "overlap": bounds(overlap_items), "right": bounds(right_items)},
    }
    return html, report


def find_chromium():
    roots = []
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        roots.append(Path(os.environ["PLAYWRIGHT_BROWSERS_PATH"]).expanduser())
    roots += [Path.home() / ".cache/ms-playwright", Path("/ms-playwright"), Path("/opt/ms-playwright"),
              Path("/home/user/.cache/ms-playwright"), Path("/root/.cache/ms-playwright")]
    for root in roots:
        try:
            revisions = sorted([d for d in root.iterdir() if d.is_dir() and d.name.startswith("chromium-")], key=lambda d: d.name, reverse=True)
        except OSError:
            continue
        for revision in revisions:
            for suffix in ("chrome-linux/chrome", "chrome-linux64/chrome", "chrome-mac/Chromium.app/Contents/MacOS/Chromium",
                           "chrome-mac-arm64/Chromium.app/Contents/MacOS/Chromium", "chrome-win/chrome.exe"):
                candidate = revision / suffix
                if candidate.is_file() and (os.name == "nt" or os.access(candidate, os.X_OK)):
                    return str(candidate)
    return None


def screenshot(html_path: Path, png_path: Path):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit("ERROR: playwright is required for PNG output. Install with: pip install playwright && playwright install chromium")
    exe = find_chromium()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=exe) if exe else playwright.chromium.launch()
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        page.goto(html_path.as_uri(), wait_until="load", timeout=60000)
        page.evaluate("() => document.fonts.ready")
        page.wait_for_timeout(800)
        info = page.evaluate("""() => {
          const words = [...document.querySelectorAll('.word')];
          const boxes = words.map((e, i) => { const r = e.getBoundingClientRect(); return {i, text: e.querySelector('.w')?.textContent || '', x:r.x, y:r.y, w:r.width, h:r.height}; });
          const overlaps = [];
          for (let i=0;i<boxes.length;i++) for (let j=i+1;j<boxes.length;j++) {
            const a=boxes[i], b=boxes[j];
            if (a.x < b.x+b.w && b.x < a.x+a.w && a.y < b.y+b.h && b.y < a.y+a.h) overlaps.push([a.text,b.text]);
          }
          return {wordCount: words.length, domOverlaps: overlaps.slice(0,20), domOverlapCount: overlaps.length,
                  fontReady: document.fonts.status};
        }""")
        png_path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(png_path), full_page=False)
        browser.close()
    return info


def main() -> None:
    parser = argparse.ArgumentParser(description="Render ellipse word cloud HTML and PNG.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--data", default=None, help="chart_data JSON (default: <output_dir>/chart_data_<count_mode or concept>.json)")
    parser.add_argument("--html", default=None)
    parser.add_argument("--png", default=None)
    parser.add_argument("--no-png", action="store_true")
    args = parser.parse_args()

    cfg, base = load_config(args.config)
    out = output_dir(cfg, base)
    chart_cfg = cfg.get("chart", {}) or {}
    data_path = resolve_path(base, args.data) if args.data else None
    if data_path is None:
        sel_cfg = cfg.get("selection", {}) or {}
        mode = sel_cfg.get("count_mode", "concept")
        data_path = out / f"chart_data_{mode}.json"
    data = read_json(data_path)
    html, report = build_html(data, cfg)
    html_path = resolve_path(base, args.html) if args.html else out / (chart_cfg.get("html_name", "venn_wordcloud.html"))
    png_path = resolve_path(base, args.png) if args.png else out / (chart_cfg.get("png_name", "venn_wordcloud.png"))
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
    print(f"layout scale={report['scale']} regions={report['region_counts']} status={report['status']}")
    if "screenshot" in report:
        print(f"DOM words={report['screenshot'].get('wordCount')} overlaps={report['screenshot'].get('domOverlapCount')}")
    if report["status"] != "ok":
        raise SystemExit("ERROR: render validation warning; inspect render_report.json")


if __name__ == "__main__":
    main()