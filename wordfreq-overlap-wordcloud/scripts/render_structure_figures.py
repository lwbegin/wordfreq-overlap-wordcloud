#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Optional Step 11b: render per-article overview figures for the structure module.

Reads each article's own structure_<id>/structure_analysis.json and writes inside that folder:
- structure_concept_map.png   : segmented circular map of the article's main concept clusters
- structure_network.png       : core-periphery co-occurrence network (true node-link view)
- structure_combinations.png  : collocation map (support x NPMI, dominant word order)

Each article is rendered independently; nothing is merged across articles.
Requires matplotlib (optional; skipped with a clear message if absent).
"""

from __future__ import annotations

import argparse
import math
from collections import defaultdict
from pathlib import Path

from common import read_json
from unified_common import load_unified_config, output_root

CLUSTER_COLORS = ["#4E79A7", "#E18727", "#59A14F", "#9C6FAF"]
TIER_COLORS = {"core": "#D97706", "middle": "#4E79A7", "edge": "#9AA5B1"}
BG = "#FBF9F4"
INK = "#1F2937"
MUTED = "#5B6470"
GRID = "#DED8CC"


def _setup_matplotlib():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patheffects as pe

    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Microsoft YaHei", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    return plt, pe


def _xy(angle_deg: float, radius: float) -> tuple[float, float]:
    a = math.radians(angle_deg)
    return radius * math.cos(a), radius * math.sin(a)


def _cluster_short_name(cluster: dict) -> str:
    terms = cluster.get("top_terms_list")
    if not terms:
        terms = [t.strip() for t in str(cluster.get("top_terms", "")).split("/")]
    terms = [t for t in terms if t]
    return "·".join(terms[:3]) if terms else str(cluster.get("cluster_id", ""))


def _dominant_order(p: dict) -> str:
    a, b = str(p.get("word_a", "")), str(p.get("word_b", ""))
    n_ab = int(p.get("order_a_before_b", 0) or 0)
    n_ba = int(p.get("order_b_before_a", 0) or 0)
    if n_ab > n_ba:
        return f"{a}→{b}"
    if n_ba > n_ab:
        return f"{b}→{a}"
    return f"{a}·{b}"

def _reading_box(fig, lines: list[str], x: float = 0.035, y: float = 0.012,
                 w: float = 0.93, h: float = 0.074) -> None:
    """Draw a soft explanatory box at the bottom of a figure."""
    from matplotlib.patches import FancyBboxPatch

    fig.patches.append(FancyBboxPatch((x, y), w, h, transform=fig.transFigure,
                                      facecolor="#F2EEE5", edgecolor="none", zorder=-10,
                                      boxstyle="round,pad=0.002,rounding_size=0.012"))
    fig.text(x + 0.012, y + h / 2, "\n".join(lines), ha="left", va="center",
             fontsize=10.6, color="#4B4540", linespacing=1.55)



# ---------------------------------------------------------------------------
# 1) concept cluster map
# ---------------------------------------------------------------------------
def render_concept_map(structure: dict, out_png: Path, article_name: str) -> None:
    plt, pe = _setup_matplotlib()
    from matplotlib.patches import Circle, PathPatch, Patch, Wedge
    from matplotlib.path import Path as MplPath

    concept = structure.get("concept_structure", {}) or {}
    nodes = concept.get("nodes", []) or []
    edges = concept.get("edges", []) or []
    clusters = sorted(concept.get("clusters", []) or [],
                      key=lambda c: (-int(c.get("size", 0)), str(c.get("cluster_id", ""))))
    if not nodes or not clusters:
        raise ValueError("no concept nodes/clusters")

    top_clusters = clusters[:4]
    cids = [c["cluster_id"] for c in top_clusters]
    cluster_size = {c["cluster_id"]: int(c.get("size", 0)) for c in clusters}
    color_of = {cid: CLUSTER_COLORS[i % len(CLUSTER_COLORS)] for i, cid in enumerate(cids)}
    short_of = {c["cluster_id"]: _cluster_short_name(c) for c in top_clusters}

    selected: dict[str, list[dict]] = {}
    for cid in cids:
        members = [n for n in nodes if n.get("cluster_id") == cid]
        members.sort(key=lambda n: (-float(n.get("centrality", 0) or 0),
                                    -float(n.get("weighted_degree", 0) or 0), str(n.get("word", ""))))
        selected[cid] = members[:7]

    centers = {cids[i]: [90, 180, 270, 0][i % 4] for i in range(len(cids))}
    max_count = max(len(v) for v in selected.values())
    spacing = 66.0 / max(1, max_count - 1)
    slot_pattern = [0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6, -6]
    pos_info: dict[str, tuple[str, float, dict]] = {}
    for cid in cids:
        for i, n in enumerate(selected[cid]):
            pos_info[n["word"]] = (cid, centers[cid] + slot_pattern[i] * spacing, n)

    words = set(pos_info)
    sub_edges = []
    for e in edges:
        u, v = e.get("source"), e.get("target")
        if u not in words or v not in words:
            continue
        sub_edges.append({
            "source": u, "target": v,
            "weight": float(e.get("weight", 0) or 0),
            "npmi": float(e.get("npmi", 0) or 0),
            "same": pos_info[u][0] == pos_info[v][0],
            "cs": pos_info[u][0],
        })
    within_by_cluster: dict[str, list[dict]] = defaultdict(list)
    cross = []
    for e in sub_edges:
        (within_by_cluster[e["cs"]] if e["same"] else cross).append(e)
    keep_edges = []
    for cid in cids:
        within_by_cluster[cid].sort(key=lambda e: (-e["weight"], -e["npmi"]))
        keep_edges.extend(within_by_cluster[cid][:3])
    cross.sort(key=lambda e: (-e["weight"], -e["npmi"]))
    keep_edges.extend(cross[:34])

    fig = plt.figure(figsize=(18, 13.2), dpi=160)
    fig.patch.set_facecolor(BG)
    ax = fig.add_axes([0.03, 0.135, 0.94, 0.775])
    ax.set_facecolor(BG)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_xlim(-1.55, 1.55)
    ax.set_ylim(-1.36, 1.42)

    for cid in cids:
        half = max(0.0, (len(selected[cid]) - 1) / 2.0 * spacing) + spacing * 0.55
        ax.add_patch(Wedge((0, 0), 1.18, centers[cid] - half, centers[cid] + half, width=0.16,
                           facecolor=color_of[cid], alpha=0.14, edgecolor="none", zorder=0))
    ax.add_patch(Circle((0, 0), 1.0, fill=False, ec="#E3DCCF", lw=1.0, ls=(0, (3, 3)), zorder=0))

    for e in keep_edges:
        p1 = _xy(pos_info[e["source"]][1], 1.0)
        p2 = _xy(pos_info[e["target"]][1], 1.0)
        ctrl = ((p1[0] + p2[0]) / 2 * 0.36, (p1[1] + p2[1]) / 2 * 0.36)
        path = MplPath([p1, ctrl, p2], [MplPath.MOVETO, MplPath.CURVE3, MplPath.CURVE3])
        lw = 0.55 + (max(0.0, e["weight"]) ** 0.55) * 0.16
        if e["same"]:
            col, alpha = color_of[e["cs"]], 0.16 + min(0.12, e["weight"] / 180.0)
        else:
            col, alpha = "#7B6F86", 0.08 + min(0.18, e["weight"] / 150.0)
        ax.add_patch(PathPatch(path, fill=False, lw=lw, edgecolor=col, alpha=alpha, zorder=1, capstyle="round"))

    for word, (cid, angle, row) in pos_info.items():
        x, y = _xy(angle, 1.0)
        cent = float(row.get("centrality", 0) or 0)
        ax.scatter([x], [y], s=150 + 1550 * (max(0.0, cent) ** 1.15), color=color_of[cid],
                   edgecolors="white", linewidths=1.8, zorder=4)
        ca = math.cos(math.radians(angle))
        if abs(ca) <= 0.18:
            lx, ly = _xy(angle, 1.14)
            ha, va = "center", ("bottom" if math.sin(math.radians(angle)) > 0 else "top")
        else:
            lx, ly = _xy(angle, 1.105)
            ha, va = ("left" if ca > 0 else "right"), "center"
        txt = ax.text(lx, ly, word, ha=ha, va=va, fontsize=10.5 + 5.2 * (max(0.0, cent) ** 0.8),
                      color=INK, fontweight=("bold" if cent >= 0.45 else "medium"), zorder=6)
        txt.set_path_effects([pe.withStroke(linewidth=3.6, foreground=BG)])

    meta = structure.get("meta", {}) or {}
    cluster_count = len(clusters)
    shown_terms = sum(len(v) for v in selected.values())
    multi_count = int(meta.get("multiword_cluster_count", sum(1 for c in clusters if int(c.get("size", 0)) >= 2)))
    single_count = int(meta.get("singleton_cluster_count", sum(1 for c in clusters if int(c.get("size", 0)) == 1)))
    q = meta.get("modularity")
    q_text = f"；模块度 Q={float(q):.2f}" if isinstance(q, (int, float)) else ""

    fig.text(0.035, 0.968, f"概念簇：共现密集词群（{article_name}）", fontsize=24, fontweight="bold", color=INK, va="top")
    fig.text(0.035, 0.932,
             f"自动聚类得到 {multi_count} 个多词簇" +
             (f"（另有 {single_count} 个词未与其他入图词同句共现，单列）" if single_count else "") +
             f"{q_text}；本图只画规模前 {len(cids)} 的多词簇，环上为中心性前 7 的代表词",
             fontsize=11.8, color=MUTED, va="top")

    handles = [Patch(facecolor=color_of[cid], edgecolor="none",
                     label=f"{cid} {short_of[cid]}（{cluster_size[cid]}词）") for cid in cids]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.035, 0.108), ncol=min(4, len(handles)),
               frameon=False, fontsize=11.0, handlelength=1.0, columnspacing=1.5)

    _reading_box(fig, [
        "读图  ① 一种颜色＝一个概念簇：这些词常出现在同一句话里，由程序按共现自动归类，不是预设主题或价值判断。",
        f"② 节点越大＝该词在本篇共现越核心；③ 两簇间连线越密＝两组话题越常一起讨论；本图展示 {shown_terms} 个代表词，明细见 CSV。",
    ])
    fig.savefig(out_png, facecolor=BG)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2a) standalone co-occurrence network (node-link graph, no rings)
# ---------------------------------------------------------------------------
def _force_layout(words: list[str], edges: list[tuple[str, str, float]], seed: int = 27, iterations: int = 350) -> dict[str, tuple[float, float]]:
    """Small deterministic force-directed layout using only NumPy (no networkx dependency)."""
    import numpy as np

    n = len(words)
    if n == 1:
        return {words[0]: (0.0, 0.0)}
    idx = {w: i for i, w in enumerate(words)}
    rng = np.random.default_rng(seed)
    pos = rng.normal(0.0, 0.3, (n, 2))
    max_w = max([w for _, _, w in edges], default=1.0) or 1.0
    temp = 0.8
    for _ in range(iterations):
        disp = np.zeros((n, 2))
        # pairwise repulsion
        for i in range(n):
            for j in range(i + 1, n):
                diff = pos[i] - pos[j]
                dist = float(np.linalg.norm(diff)) + 1e-6
                force = 0.18 / (dist * dist)
                vec = diff / dist * force
                disp[i] += vec
                disp[j] -= vec
        # edge attraction
        for u, v, w in edges:
            i, j = idx[u], idx[v]
            diff = pos[j] - pos[i]
            dist = float(np.linalg.norm(diff)) + 1e-6
            force = (0.02 + 0.08 * (w / max_w)) * dist
            vec = diff / dist * force
            disp[i] += vec
            disp[j] -= vec
        for i in range(n):
            length = float(np.linalg.norm(disp[i])) + 1e-6
            pos[i] += disp[i] / length * min(length, temp)
        temp *= 0.985
    pos -= pos.mean(axis=0)
    scale = float(np.abs(pos).max()) + 1e-9
    pos /= scale
    return {w: (float(pos[i][0]), float(pos[i][1])) for i, w in enumerate(words)}


def render_network(structure: dict, out_png: Path, article_name: str) -> None:
    """Standalone co-occurrence network: nodes = words, lines = strong same-sentence links."""
    plt, pe = _setup_matplotlib()
    import numpy as np

    concept = structure.get("concept_structure", {}) or {}
    nodes = concept.get("nodes", []) or []
    edges = concept.get("edges", []) or []
    if not nodes or not edges:
        raise ValueError("no concept network edges")

    # Build a readable backbone: top edges -> top connected words -> edges among them
    top_pool = sorted(edges, key=lambda e: (-float(e.get("weight", 0) or 0),
                                            -float(e.get("npmi", 0) or 0),
                                            str(e.get("source", "")), str(e.get("target", ""))))[:42]
    wsum: dict[str, float] = {}
    for e in top_pool:
        w = float(e.get("weight", 0) or 0)
        wsum[e["source"]] = wsum.get(e["source"], 0.0) + w
        wsum[e["target"]] = wsum.get(e["target"], 0.0) + w
    top_words = set(sorted(wsum, key=lambda w: (-wsum[w], w))[:16])
    sub_edges = [e for e in top_pool if e["source"] in top_words and e["target"] in top_words][:30]
    if not sub_edges:
        sub_edges = list(top_pool[:20])
    words = sorted({e["source"] for e in sub_edges} | {e["target"] for e in sub_edges},
                   key=lambda w: (-wsum.get(w, 0), w))
    node_by_word = {n["word"]: n for n in nodes}
    max_cent = max([float(node_by_word[w].get("centrality", 0) or 0) for w in words], default=1.0) or 1.0

    layout_edges = [(e["source"], e["target"], float(e.get("weight", 0) or 0)) for e in sub_edges]
    pos = _force_layout(words, layout_edges, seed=27, iterations=350)
    max_w = max(layout_edges, key=lambda x: x[2])[2] or 1.0

    fig, ax = plt.subplots(figsize=(14, 11.4), dpi=160)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.axis("off")
    ax.set_aspect("equal")
    ax.set_xlim(-1.62, 1.62)
    ax.set_ylim(-1.48, 1.52)

    # edges
    for u, v, w in layout_edges:
        x1, y1 = pos[u]
        x2, y2 = pos[v]
        ratio = (w / max_w) ** 0.6
        ax.plot([x1, x2], [y1, y2], color="#4B5563", lw=0.8 + 2.2 * ratio,
                alpha=0.22 + 0.38 * ratio, zorder=1, solid_capstyle="round")

    # nodes + outward labels
    for word in words:
        x, y = pos[word]
        cent = float(node_by_word[word].get("centrality", 0) or 0)
        norm_cent = cent / max_cent if max_cent else 0.0
        size = 150 + 1300 * (max(0.0, norm_cent) ** 1.05)
        ax.scatter([x], [y], s=size, color="#2F6E9E", edgecolors="white", linewidths=1.8, zorder=3)
        length = math.hypot(x, y)
        if length < 0.16:
            ux, uy = 0.0, -1.0
        else:
            ux, uy = x / length, y / length
        off = 0.155 + 0.035 * (size / 1200.0)
        lx, ly = x + ux * off, y + uy * off
        ha = "left" if ux > 0.2 else ("right" if ux < -0.2 else "center")
        va = "bottom" if uy > 0.2 else ("top" if uy < -0.2 else "center")
        fs = 10.2 + 4.8 * (max(0.0, norm_cent) ** 0.75)
        txt = ax.text(lx, ly, word, fontsize=fs, ha=ha, va=va, color=INK,
                      fontweight=("bold" if norm_cent >= 0.55 else "medium"), zorder=5)
        txt.set_path_effects([pe.withStroke(linewidth=3.8, foreground=BG)])

    top_edges_desc = "、".join(
        f"{e['source']}—{e['target']}（{int(float(e.get('weight', 0) or 0))}）" for e in sub_edges[:3]
    )
    fig.text(0.04, 0.966, f"共现网络：词与词的连线关系（{article_name}）", fontsize=23, fontweight="bold", color=INK, va="top")
    fig.text(0.04, 0.925,
             f"展示最突出的 {len(words)} 个词与最强 {len(sub_edges)} 条同句共现边；本篇最强：{top_edges_desc}",
             fontsize=11.2, color=MUTED, va="top")

    fig.subplots_adjust(left=0.04, right=0.96, top=0.86, bottom=0.14)
    _reading_box(fig, [
        "读图  ① 每个圆点＝一个词，连线＝两个词在同一句中出现；本图只保留最强的词与边，避免整张网变成一团乱麻。",
        "② 线越粗＝同句共现越多；节点越大＝该词在本篇的共现加权度越高；共现只说明经常一起出现，不等于因果或同义。",
    ], x=0.025, y=0.015, w=0.95, h=0.072)
    fig.savefig(out_png, facecolor=BG)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2a-alt) co-occurrence matrix (static, occlusion-free alternative to 2D network)
# ---------------------------------------------------------------------------
def render_cooccurrence_matrix(structure: dict, out_png: Path, article_name: str) -> None:
    """Top-word co-occurrence matrix ordered by concept cluster: no edge crossing."""
    plt, pe = _setup_matplotlib()
    import numpy as np
    from matplotlib.colors import LinearSegmentedColormap
    from matplotlib.patches import Patch, Rectangle

    concept = structure.get("concept_structure", {}) or {}
    nodes = concept.get("nodes", []) or []
    edges = concept.get("edges", []) or []
    clusters = sorted(concept.get("clusters", []) or [],
                      key=lambda c: (-int(c.get("size", 0)), str(c.get("cluster_id", ""))))
    if not nodes or not edges or not clusters:
        raise ValueError("no concept matrix data")

    top_clusters = clusters[:4]
    cids = [c["cluster_id"] for c in top_clusters]
    color_of = {cid: CLUSTER_COLORS[i % len(CLUSTER_COLORS)] for i, cid in enumerate(cids)}
    short_of = {c["cluster_id"]: _cluster_short_name(c) for c in top_clusters}

    selected_words = []
    word_cluster = {}
    blocks = []
    for cid in cids:
        members = [n for n in nodes if n.get("cluster_id") == cid]
        members.sort(key=lambda n: (-float(n.get("weighted_degree", 0) or 0),
                                    -float(n.get("centrality", 0) or 0), str(n.get("word", ""))))
        part = members[:4]
        start = len(selected_words)
        for n in part:
            selected_words.append(n["word"])
            word_cluster[n["word"]] = cid
        blocks.append((cid, start, len(part)))

    n = len(selected_words)
    idx = {w: i for i, w in enumerate(selected_words)}
    mat = np.zeros((n, n), dtype=float)
    for e in edges:
        u, v = e.get("source"), e.get("target")
        if u in idx and v in idx and u != v:
            w = float(e.get("weight", 0) or 0)
            mat[idx[u], idx[v]] = max(mat[idx[u], idx[v]], w)
            mat[idx[v], idx[u]] = max(mat[idx[v], idx[u]], w)
    np.fill_diagonal(mat, np.nan)
    max_val = float(np.nanmax(mat)) if np.any(~np.isnan(mat)) else 1.0
    max_val = max_val or 1.0

    cmap = LinearSegmentedColormap.from_list("wf_blue", ["#F6F4EF", "#DCE8F3", "#9FC1DD", "#3F7FB0", "#17456F"])
    cmap.set_bad("#EEE9DF")

    fig = plt.figure(figsize=(15.5, 13.4), dpi=160)
    fig.patch.set_facecolor(BG)
    ax = fig.add_axes([0.135, 0.185, 0.665, 0.66])
    ax.set_facecolor(BG)

    im = ax.imshow(mat, cmap=cmap, vmin=0, vmax=max_val, interpolation="nearest")
    ax.set_xticks(range(n))
    ax.set_yticks(range(n))
    ax.set_xticklabels(selected_words, rotation=42, ha="left", rotation_mode="anchor", fontsize=10.2, color=INK)
    ax.set_yticklabels(selected_words, fontsize=10.2, color=INK)
    ax.xaxis.tick_top()
    for tick in ax.get_xticklabels() + ax.get_yticklabels():
        tick.set_color(INK)
    for i, w in enumerate(selected_words):
        c = color_of[word_cluster[w]]
        ax.get_xticklabels()[i].set_color(c)
        ax.get_yticklabels()[i].set_color(c)
        ax.get_xticklabels()[i].set_fontweight("bold" if any(w == v for v in selected_words[:0]) else "medium")
    # color tick labels per cluster (tick order is 0..n-1)
    for i, w in enumerate(selected_words):
        ax.get_xticklabels()[i].set_color(color_of[word_cluster[w]])
        ax.get_yticklabels()[i].set_color(color_of[word_cluster[w]])

    # write counts inside cells and white separators between clusters
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            val = mat[i, j]
            if val > 0:
                txt_col = "white" if val / max_val > 0.55 else "#243447"
                ax.text(j, i, f"{int(round(val))}", ha="center", va="center", fontsize=7.6,
                        color=txt_col, fontweight=("bold" if val >= max_val * 0.55 else "normal"))

    for cid, start, size in blocks:
        if size <= 0:
            continue
        ax.add_patch(Rectangle((start - 0.5, start - 0.5), size, size, fill=False,
                               edgecolor=color_of[cid], linewidth=2.8, zorder=5))
    # grid lines separating blocks
    for _, start, size in blocks:
        for pos in (start - 0.5, start + size - 0.5):
            if 0 < pos < n - 0.5:
                ax.axhline(pos, color="white", lw=1.6, alpha=0.9, zorder=4)
                ax.axvline(pos, color="white", lw=1.6, alpha=0.9, zorder=4)
    ax.set_xlim(-0.5, n - 0.5)
    ax.set_ylim(n - 0.5, -0.5)
    for spine in ax.spines.values():
        spine.set_visible(False)

    cbar = fig.colorbar(im, ax=ax, fraction=0.035, pad=0.025)
    cbar.set_label("同句共现次数", fontsize=10.5, color="#4B5563", labelpad=8)
    cbar.ax.tick_params(labelsize=9.5, colors="#4B5563")
    cbar.outline.set_visible(False)

    fig.text(0.04, 0.968, f"共现矩阵：词与词的同句共现（{article_name}）", fontsize=24, fontweight="bold", color=INK, va="top")
    fig.text(0.04, 0.932,
             f"取规模前 {len(cids)} 的概念簇中各簇加权度前 4 的词（共 {n} 词），按簇排序；格内数字＝同句共现次数，空白＝很少/无共现",
             fontsize=11.3, color=MUTED, va="top")

    handles = [Patch(facecolor=color_of[cid], edgecolor="none", label=f"{cid} {short_of[cid]}") for cid in cids]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.04, 0.105), ncol=min(4, len(handles)),
               frameon=False, fontsize=10.8, handlelength=1.0, columnspacing=1.6)

    _reading_box(fig, [
        "读图  ① 行和列是同一批词，格子数字＝两个词在同一句出现的次数；颜色越深＝共现越多。",
        "② 对角线上带颜色边框的方块＝同一概念簇内部的共现（色块越密说明簇内词越常一起出现）；空白＝共现少；这种矩阵不会像连线图那样互相遮挡。",
    ], x=0.035, y=0.012, w=0.93, h=0.074)
    fig.savefig(out_png, facecolor=BG)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2b) standalone core-periphery layer map (no network lines)
# ---------------------------------------------------------------------------
def render_core_periphery(structure: dict, out_png: Path, article_name: str) -> None:
    """Concentric core-middle-edge layer map; no edges, to avoid mixing with network chart."""
    plt, pe = _setup_matplotlib()
    from matplotlib.patches import Circle, Patch

    concept = structure.get("concept_structure", {}) or {}
    nodes = concept.get("nodes", []) or []
    if not nodes:
        raise ValueError("no concept nodes")

    nodes_sorted = sorted(nodes, key=lambda n: (-float(n.get("centrality", 0) or 0),
                                                -float(n.get("weighted_degree", 0) or 0), str(n.get("word", ""))))
    selected = nodes_sorted[:28]
    n = len(selected)
    core_n = min(6, max(1, n // 4))
    mid_n = min(9, max(0, (n - core_n) // 2))
    tiers = [("core", selected[:core_n]), ("middle", selected[core_n:core_n + mid_n]), ("edge", selected[core_n + mid_n:])]
    tier_radius = {"core": 0.26, "middle": 0.64, "edge": 1.02}
    tier_start = {"core": 90.0, "middle": 72.0, "edge": 84.0}

    pos: dict[str, tuple[float, float]] = {}
    tier_of: dict[str, str] = {}
    for tier, group in tiers:
        m = len(group)
        if m == 0:
            continue
        step = 360.0 / m
        for i, node in enumerate(group):
            pos[node["word"]] = _xy(tier_start[tier] + i * step, tier_radius[tier])
            tier_of[node["word"]] = tier

    fig = plt.figure(figsize=(16, 13.8), dpi=160)
    fig.patch.set_facecolor(BG)
    ax = fig.add_axes([0.04, 0.14, 0.92, 0.76])
    ax.set_facecolor(BG)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_xlim(-1.55, 1.55)
    ax.set_ylim(-1.45, 1.48)

    ax.add_patch(Circle((0, 0), 1.18, facecolor="#F1EEE7", edgecolor="none", zorder=0))
    ax.add_patch(Circle((0, 0), 0.80, facecolor="#EBF0F5", edgecolor="none", zorder=0))
    ax.add_patch(Circle((0, 0), 0.44, facecolor="#F7E9D8", edgecolor="none", zorder=0))
    for r in (0.44, 0.80, 1.18):
        ax.add_patch(Circle((0, 0), r, fill=False, ec="#D9D2C5", lw=0.9, ls=(0, (3, 3)), zorder=0))

    for node in selected:
        word = node["word"]
        x, y = pos[word]
        cent = float(node.get("centrality", 0) or 0)
        tier = tier_of[word]
        size = 95 + 1300 * (max(0.0, cent) ** 1.1)
        ax.scatter([x], [y], s=size, color=TIER_COLORS[tier], edgecolors="white", linewidths=1.8, zorder=4)
        ang = math.degrees(math.atan2(y, x))
        ca = math.cos(math.radians(ang))
        r = math.hypot(x, y)
        if tier == "edge":
            lx, ly = _xy(ang, r + 0.115)
        elif tier == "middle":
            lx, ly = _xy(ang, r + 0.095)
        else:
            lx, ly = _xy(ang, r + 0.10)
        if abs(ca) <= 0.2:
            ha, va = "center", ("bottom" if y > 0 else "top")
        else:
            ha, va = ("left" if ca > 0 else "right"), "center"
        fs = 9.5 + 5.5 * (max(0.0, cent) ** 0.75 if tier != "edge" else max(0.0, cent) ** 0.55)
        if tier == "core":
            fs += 0.8
        txt = ax.text(lx, ly, word, ha=ha, va=va, fontsize=fs, color=INK,
                      fontweight=("bold" if tier == "core" or cent >= 0.45 else "medium"), zorder=6)
        txt.set_path_effects([pe.withStroke(linewidth=3.6, foreground=BG)])

    core_desc = "、".join(node["word"] for node in selected[:core_n])
    fig.text(0.04, 0.968, f"核心—边缘分层：词在共现网络中的位置（{article_name}）", fontsize=23, fontweight="bold", color=INK, va="top")
    fig.text(0.04, 0.930,
             f"按本篇加权度排序：最内圈为核心层（{core_desc}）；越靠外，与其他词的共现越少（共取前 {n} 词）",
             fontsize=11.2, color=MUTED, va="top")

    handles = []
    for tier, label in (
        ("core", f"核心层（加权度前 {core_n}）"),
        ("middle", f"中间层（第 {core_n + 1}–{core_n + mid_n}）"),
        ("edge", f"边缘层（其余 {max(0, n - core_n - mid_n)}）"),
    ):
        if (tier == "core") or (tier == "middle" and mid_n > 0) or (tier == "edge" and n - core_n - mid_n > 0):
            handles.append(Patch(facecolor=TIER_COLORS[tier], edgecolor="none", label=label))
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.102), ncol=3,
               frameon=False, fontsize=11.0, handlelength=1.0, columnspacing=2.2)

    _reading_box(fig, [
        "读图  ① 这张图只看“词处于核心还是边缘”：从外到内依次是边缘层 → 中间层 → 核心层，按加权度排序划分。",
        "② 节点越大、越靠中心＝该词越常与更多词一起出现；本图不画连线，词与词之间的具体连线见单独的“共现网络”图。",
    ], x=0.04, y=0.012, w=0.92)
    fig.savefig(out_png, facecolor=BG)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 3) combination structure: support vs association + dominant order
# ---------------------------------------------------------------------------
def render_combinations(structure: dict, out_png: Path, article_name: str) -> None:
    plt, pe = _setup_matplotlib()
    import matplotlib.pyplot as plt_mod
    import numpy as np

    pairs = structure.get("combination_pairs", []) or []
    if not pairs:
        raise ValueError("no combination pairs")

    xs = np.array([float(p.get("cooccur_count", 0) or 0) for p in pairs])
    ys = np.array([float(p.get("npmi", 0) or 0) for p in pairs])
    ds = np.array([float(p.get("dice", 0) or 0) for p in pairs])

    # label: top 10 by support + top 6 by NPMI among pairs with cooccur >= 3
    by_co = sorted(range(len(pairs)), key=lambda i: (-xs[i], -ys[i]))[:10]
    eligible_npmi = [i for i in range(len(pairs)) if xs[i] >= 3]
    by_npmi = sorted(eligible_npmi, key=lambda i: (-ys[i], -xs[i]))[:6]
    labeled = set(by_co) | set(by_npmi)
    only_co = set(by_co) - set(by_npmi)
    only_npmi = set(by_npmi) - set(by_co)
    both = set(by_co) & set(by_npmi)

    fig, ax = plt.subplots(figsize=(13.8, 9.8), dpi=160)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)

    # base points
    ax.scatter(xs, ys, s=35 + ds * 180, color="#AFC3D4", alpha=0.50, edgecolors="white", linewidths=0.9, zorder=2)
    # labeled points with colors
    for subset, col, lab in (
        (sorted(only_co), "#2F6E9E", "高频共现 Top10"),
        (sorted(only_npmi), "#D97706", "高关联 NPMI Top6"),
        (sorted(both), "#7B4FA0", "两类均入选"),
    ):
        if subset:
            ax.scatter(xs[subset], ys[subset], s=55 + ds[subset] * 190, color=col, alpha=0.95,
                       edgecolors="white", linewidths=1.1, zorder=3, label=lab)

    # label placement with greedy non-overlap in display coordinates
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    placed_boxes = []
    offsets = [(10, 8), (10, -14), (-10, 8), (-10, -14), (18, 0), (-18, 0),
               (0, 14), (0, -18), (24, 12), (24, -16), (-24, 12), (-24, -16), (30, 0), (-30, 0)]
    for i in sorted(labeled, key=lambda i: (-xs[i], -ys[i])):
        text = _dominant_order(pairs[i])
        chosen = None
        for dx, dy in offsets:
            ann = ax.annotate(text, xy=(xs[i], ys[i]), xytext=(dx, dy), textcoords="offset points",
                              fontsize=10.5, color=INK, fontweight=("bold" if i in by_co else "medium"),
                              ha="left" if dx >= 0 else "right", va="bottom" if dy >= 0 else "top",
                              zorder=7, arrowprops=dict(arrowstyle="-", color="#8A94A6", lw=0.7,
                                                        shrinkA=0, shrinkB=4, alpha=0.65))
            fig.canvas.draw()
            bbox = ann.get_window_extent(renderer).expanded(1.06, 1.18)
            if not any(bbox.overlaps(b) for b in placed_boxes):
                chosen = ann
                placed_boxes.append(bbox)
                break
            ann.remove()
        if chosen is None:
            dx, dy = offsets[0]
            ann = ax.annotate(text, xy=(xs[i], ys[i]), xytext=(dx, dy), textcoords="offset points",
                              fontsize=10.5, color=INK, fontweight=("bold" if i in by_co else "medium"),
                              zorder=7, arrowprops=dict(arrowstyle="-", color="#8A94A6", lw=0.7,
                                                        shrinkA=0, shrinkB=4, alpha=0.65))
            fig.canvas.draw()
            placed_boxes.append(ann.get_window_extent(renderer).expanded(1.06, 1.18))

    ax.set_xlabel("同句共现次数（支持度：越靠右，越常一起出现）", fontsize=12, color="#4B5563", labelpad=8)
    ax.set_ylabel("NPMI（关联强度：越靠上，绑定越紧）", fontsize=12, color="#4B5563", labelpad=8)
    ax.grid(color=GRID, lw=0.7, alpha=0.55)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#CFC8BC")
    ax.tick_params(axis="both", colors="#4B5563", labelsize=10.5)
    ax.margins(x=0.10, y=0.10)
    top_support = max(pairs, key=lambda p: (int(p.get("cooccur_count", 0) or 0), float(p.get("npmi", 0) or 0)))
    eligible = [p for p in pairs if int(p.get("cooccur_count", 0) or 0) >= 3] or pairs
    top_npmi = max(eligible, key=lambda p: (float(p.get("npmi", 0) or 0), int(p.get("cooccur_count", 0) or 0)))
    top_support_txt = f"{_dominant_order(top_support)}（{int(top_support.get('cooccur_count', 0))}次）"
    top_npmi_txt = f"{_dominant_order(top_npmi)}（NPMI {float(top_npmi.get('npmi', 0)):.2f}）"

    ax.set_title(f"组合结构：词对搭配强度与主要语序（{article_name}）", fontsize=21, fontweight="bold",
                 color=INK, loc="left", pad=52)
    ax.text(0, 1.060,
            f"本篇最常同句出现：{top_support_txt}；绑定最紧：{top_npmi_txt}（只在本篇内统计）",
            transform=ax.transAxes, fontsize=11.2, color="#8A5A19", fontweight="medium")
    ax.text(0, 1.015, "点=同句共现词对；文字=原文主要先后顺序（A→B 表示多数句子先出现 A 后出现 B）",
            transform=ax.transAxes, fontsize=11.0, color=MUTED)
    ax.legend(loc="lower right", frameon=False, fontsize=10.5, ncol=1, markerscale=0.8)
    fig.tight_layout(pad=0.8)
    fig.subplots_adjust(bottom=0.175)
    fig.patch.set_facecolor(BG)
    _reading_box(fig, [
        "读图  ① 横轴越靠右＝同句一起出现的次数越多（支持度）；纵轴越高＝两词越倾向结伴出现（关联强，但不代表次数多）。",
        "② 文字箭头＝原文主要语序，不是因果方向；越靠右且越靠上＝既常见又强绑定；点越大＝Dice 重合度越高。",
    ], x=0.015, y=0.015, w=0.97, h=0.075)
    fig.savefig(out_png, facecolor=BG)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render per-article structure overview figures.")
    parser.add_argument("--config", required=True)
    args = parser.parse_args()

    cfg, base = load_unified_config(args.config)
    out = output_root(cfg, base)
    try:
        import matplotlib  # noqa: F401
    except Exception as exc:
        print(f"SKIP structure figures: matplotlib not available ({exc})")
        return

    manifest_path = out / "structure_manifest.json"
    entries = []
    if manifest_path.is_file():
        manifest = read_json(manifest_path)
        for item in manifest.get("articles", []):
            entries.append({
                "article_id": str(item.get("article_id", "")),
                "article_name": str(item.get("article_name", "")),
                "directory": str(item.get("directory", "")),
            })
    if not entries:
        for article in cfg.get("articles", []):
            aid = str(article.get("id", ""))
            entries.append({
                "article_id": aid,
                "article_name": str(article.get("short_name") or article.get("author") or aid),
                "directory": f"structure_{aid}",
            })

    for entry in entries:
        aid = entry["article_id"]
        name = entry["article_name"] or aid
        art_dir = out / (entry["directory"] or f"structure_{aid}")
        structure_path = art_dir / "structure_analysis.json"
        if not structure_path.is_file():
            print(f"SKIP article {aid}: missing {structure_path}")
            continue
        structure = read_json(structure_path)
        render_concept_map(structure, art_dir / "structure_concept_map.png", name)
        render_cooccurrence_matrix(structure, art_dir / "structure_cooccurrence_matrix.png", name)
        render_core_periphery(structure, art_dir / "structure_core_periphery.png", name)
        render_combinations(structure, art_dir / "structure_combinations.png", name)
        print(f"wrote: {art_dir / 'structure_concept_map.png'}")
        print(f"wrote: {art_dir / 'structure_cooccurrence_matrix.png'}")
        print(f"wrote: {art_dir / 'structure_core_periphery.png'}")
        print(f"wrote: {art_dir / 'structure_combinations.png'}")


if __name__ == "__main__":
    main()
