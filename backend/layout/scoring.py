"""布局视觉评分。

只用几何与颜色元数据算分，绝不把候选方案渲染成图再比较：
6000×2400 渲染一次就是几十 MB，多候选渲染会直接打爆内存。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import median

from ..color.convert import relative_luminance
from ..core.models import TextItem
from .palettes import Preset

TIER_WEIGHT = {1: 1.0, 2: 0.85, 3: 0.5, 4: 0.28}


def rotated_aabb(x: float, y: float, w: float, h: float, rot_deg: float) -> tuple[float, float, float, float]:
    if abs(rot_deg) < 0.01:
        return (x, y, x + w, y + h)
    cx, cy = x + w / 2.0, y + h / 2.0
    r = math.radians(rot_deg)
    c, s = abs(math.cos(r)), abs(math.sin(r))
    hw, hh = (w * c + h * s) / 2.0, (w * s + h * c) / 2.0
    return (cx - hw, cy - hh, cx + hw, cy + hh)


def overlap_area(a, b) -> float:
    dx = min(a[2], b[2]) - max(a[0], b[0])
    dy = min(a[3], b[3]) - max(a[1], b[1])
    if dx <= 0 or dy <= 0:
        return 0.0
    return dx * dy


def _c01(v: float) -> float:
    return max(0.0, min(1.0, v))


@dataclass
class LayoutScore:
    total: float
    metrics: dict


def score_layout(items: list[TextItem], canvas_w: float, canvas_h: float, preset: Preset) -> LayoutScore:
    visible = [i for i in items if not i.hidden and i.text.strip()]
    if not visible:
        return LayoutScore(0.0, {"density": 0, "hierarchy": 0, "balance": 0, "safety": 0, "overlap": 0, "variety": 0, "colors": 0, "count": 0})

    canvas_area = canvas_w * canvas_h
    sx = canvas_w * preset.margin_ratio
    sy = canvas_h * preset.margin_ratio

    ink = 0.0
    boxes: list[tuple[float, float, float, float, int]] = []
    for it in visible:
        box = rotated_aabb(it.x, it.y, it.w, it.h, it.rotation)
        ink += max(0.0, (box[2] - box[0]) * (box[3] - box[1]))
        boxes.append((*box, it.tier))

    density = ink / canvas_area
    target = max(0.04, preset.density)
    density_score = _c01(1.0 - abs(density - target) / max(0.05, target * 0.9))

    t1 = [i.size for i in visible if i.tier == 1]
    t2 = [i.size for i in visible if i.tier == 2]
    t3 = [i.size for i in visible if i.tier >= 3]
    base = median(t3) if t3 else 1.0
    ratio = (max(t1) / base) if t1 else 0.0
    ratio2 = (median(t2) / base) if t2 else 1.0
    hierarchy = _c01((ratio - 2.0) / 6.0) * 0.7 + _c01((ratio2 - 1.15) / 1.2) * 0.3

    quads = [0.0, 0.0, 0.0, 0.0]
    for b in boxes:
        cx, cy = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
        idx = (0 if cx < canvas_w / 2 else 1) + (0 if cy < canvas_h / 2 else 2)
        quads[idx] += (b[2] - b[0]) * (b[3] - b[1])
    mean_q = sum(quads) / 4.0
    if mean_q <= 0:
        balance = 0.0
    else:
        cv = math.sqrt(sum((q - mean_q) ** 2 for q in quads) / 4.0) / mean_q
        balance = _c01(1.0 - cv / 0.9)

    important = [b for b in boxes if b[4] <= 2]
    if important:
        safety = sum(1 for b in important if b[0] >= sx and b[1] >= sy and b[2] <= canvas_w - sx and b[3] <= canvas_h - sy) / len(important)
    else:
        safety = 1.0

    overlap_pen = 0.0
    for i in range(len(important)):
        for j in range(i + 1, len(important)):
            ov = overlap_area(important[i][:4], important[j][:4])
            if ov > 0:
                ai = max(1.0, (important[i][2] - important[i][0]) * (important[i][3] - important[i][1]))
                overlap_pen += ov / ai

    # 正文字之间也不该糊在一起：按被压一侧的面积计，权重放轻一些，
    # 但不给权重的话评分看不见这类碰撞，选出来的方案就会叠字。
    minor_pen = 0.0
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if a[4] <= 2 and b[4] <= 2:
                continue
            ov = overlap_area(a[:4], b[:4])
            if ov > 0:
                ai = max(1.0, (a[2] - a[0]) * (a[3] - a[1]))
                aj = max(1.0, (b[2] - b[0]) * (b[3] - b[1]))
                minor_pen += ov / min(ai, aj)

    overlap_score = _c01(
        1.0 - (overlap_pen + minor_pen * 0.32) / max(0.25, preset.overlap_allow * 3.0)
    )

    # 覆盖率：粗网格上有墨的格子占比。只看总墨量不看分布的话，
    # 文字会挤在一处、旁边留一大块空地，看着就是「空隙很多」。
    gc, gr = 48, 18
    occ = [[False] * gc for _ in range(gr)]
    for b in boxes:
        c0 = max(0, int(b[0] / canvas_w * gc))
        c1 = min(gc - 1, int(b[2] / canvas_w * gc))
        r0 = max(0, int(b[1] / canvas_h * gr))
        r1 = min(gr - 1, int(b[3] / canvas_h * gr))
        for r in range(r0, r1 + 1):
            row = occ[r]
            for c in range(c0, c1 + 1):
                row[c] = True
    coverage = sum(1 for row in occ for v in row if v) / float(gc * gr)
    coverage_score = _c01(coverage / 0.86)

    dirs = {i.direction for i in visible}
    fonts = {i.font_id for i in visible}
    colors = {i.color.hex() for i in visible}
    rot_ratio = sum(1 for i in visible if abs(i.rotation) > 0.5) / len(visible)
    variety = _c01((len(dirs) - 1) / 1.0) * 0.35 + _c01((len(fonts) - 1) / 4.0) * 0.35 + _c01(rot_ratio / 0.18) * 0.30
    color_score = _c01((len(colors) - 2) / 3.0) if len(colors) >= 3 else _c01(len(colors) / 3.0)

    # 可读性：正文颜色和背景的对比度
    bg_lum = relative_luminance(preset.background.color.authoritative_rgb())
    contrast_ok = 0
    for it in visible:
        lum = relative_luminance(it.color.authoritative_rgb())
        hi, lo = max(lum, bg_lum), min(lum, bg_lum)
        if (hi + 0.05) / (lo + 0.05) >= 3.0:
            contrast_ok += 1
    readability = contrast_ok / len(visible)

    total = (
        density_score * 0.18
        + hierarchy * 0.20
        + balance * 0.14
        + safety * 0.12
        + overlap_score * 0.12
        + coverage_score * 0.10
        + variety * 0.05
        + color_score * 0.03
        + readability * 0.06
    ) * 100.0

    return LayoutScore(
        total=total,
        metrics={
            "density": density,
            "density_score": density_score,
            "hierarchy": hierarchy,
            "size_ratio": ratio,
            "balance": balance,
            "safety": safety,
            "overlap": overlap_pen,
            "minor_overlap": minor_pen,
            "overlap_score": overlap_score,
            "coverage": coverage,
            "variety": variety,
            "readability": readability,
            "colors": len(colors),
            "fonts": len(fonts),
            "count": len(visible),
        },
    )
