"""无重叠装箱布局。

把画布安全区当成一个箱子，维护一组互不重叠的自由矩形。每个文字按占位框
（字面框 + 墨量 pad + 旋转膨胀 AABB）放进某个自由矩形，放置后把相关矩形
切割成更小的块。几何上保证任意两个占位框不相交，因此无论数据量多大都不会
出现叠字。

字号的自适应缩放由 engine 负责：先按层级给基准字号，再按"全部占位框能装进
箱子"求出缩放系数，数据量大时自动缩小字号而不是硬叠。
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from ..core.models import TextItem
from .palettes import Preset
from .scoring import rotated_aabb

# 一个矩形：x, y, w, h
Rect = tuple[float, float, float, float]


@dataclass
class FreeRect:
    x: float
    y: float
    w: float
    h: float


def ink_pad(item: TextItem, size: float, preset: Preset) -> float:
    """字面框外留的间隙：只保留视觉上必需的紧凑边距。

    磨损/错位是稀疏半透明的点状效果，不需要为它预留整圈大边距；
    旧版按 ghost 叠加到 size*0.3 以上，导致字面墨区只占画布 40%，留白过多。
    """
    gap = min(0.05, preset.min_gap)
    pad = size * (0.012 + gap)
    if item.direction == "v":
        pad *= 1.15
    return pad


def footprint(item: TextItem, preset: Preset) -> tuple[float, float]:
    """文字占位框的宽高：字面框 + 紧凑间隙 + 旋转膨胀后的 AABB。"""
    pad = ink_pad(item, item.size, preset)
    w, h = item.w + 2.0 * pad, item.h + 2.0 * pad
    box = rotated_aabb(0.0, 0.0, w, h, item.rotation)
    return (box[2] - box[0], box[3] - box[1])


def _split_rect(f: FreeRect, box: Rect) -> list[FreeRect]:
    """用 box 与 f 的交集把 f 切成最多 4 块，块之间互不重叠。"""
    bx0, by0, bx1, by1 = box
    ix0, iy0 = max(f.x, bx0), max(f.y, by0)
    ix1, iy1 = min(f.x + f.w, bx1), min(f.y + f.h, by1)
    if ix0 >= ix1 or iy0 >= iy1:
        return [f]
    out: list[FreeRect] = []
    if iy0 > f.y:
        out.append(FreeRect(f.x, f.y, f.w, iy0 - f.y))
    if iy1 < f.y + f.h:
        out.append(FreeRect(f.x, iy1, f.w, f.y + f.h - iy1))
    if ix0 > f.x:
        out.append(FreeRect(f.x, iy0, ix0 - f.x, iy1 - iy0))
    if ix1 < f.x + f.w:
        out.append(FreeRect(ix1, iy0, f.x + f.w - ix1, iy1 - iy0))
    return out


def _prune(rects: list[FreeRect]) -> list[FreeRect]:
    """去掉退化矩形，以及被别的矩形完全包含的矩形。

    按面积从大到小排序后只向后查包含：一个矩形若被包含，必然被更大的那个包含。
    这样把 O(n²) 的双向比较降到约 O(n·k)，k 为真正的大矩形数量。
    """
    live = [r for r in rects if r.w > 1 and r.h > 1]
    live.sort(key=lambda r: -(r.w * r.h))
    out: list[FreeRect] = []
    for a in live:
        contained = False
        for b in out:
            if (b.x <= a.x + 0.01 and b.y <= a.y + 0.01
                    and b.x + b.w >= a.x + a.w - 0.01
                    and b.y + b.h >= a.y + a.h - 0.01):
                contained = True
                break
        if not contained:
            out.append(a)
    return out


def _choose_rect(rects: list[FreeRect], fw: float, fh: float, rng: random.Random):
    """挑一个能放下该框的自由矩形：多数用 best-short-side-fit，偶尔随机增加不规则。"""
    cands = []
    for f in rects:
        if f.w >= fw - 0.01 and f.h >= fh - 0.01:
            score = min(f.w - fw, f.h - fh)
            cands.append((score, f))
    if not cands:
        return None
    if rng.random() < 0.8:
        cands.sort(key=lambda t: t[0])
        return cands[rng.randint(0, min(2, len(cands) - 1))][1]
    return rng.choice(cands)[1]


def _choose_pos(f: FreeRect, fw: float, fh: float, rng: random.Random) -> tuple[float, float]:
    """在自由矩形内选位置：偏向贴边贴角（保证装箱紧凑），加小幅抖动（避免整齐网格感）。"""
    max_x = f.x + f.w - fw
    max_y = f.y + f.h - fh
    anchors = (
        (f.x, f.y), (max_x, f.y), (f.x, max_y), (max_x, max_y),
        ((f.x + max_x) / 2.0, f.y), (f.x, (f.y + max_y) / 2.0),
    )
    ax, ay = rng.choice(anchors)
    jx = rng.uniform(-0.06, 0.06) * fw
    jy = rng.uniform(-0.06, 0.06) * fh
    px = min(max(ax + jx, f.x), max_x)
    py = min(max(ay + jy, f.y), max_y)
    return px, py


def place_one(
    item: TextItem, cw: float, ch: float, safe_x: float, safe_y: float,
    preset: Preset, rng: random.Random, obstacles: tuple[Rect, ...],
) -> bool:
    """为单个对象找一个零重叠的位置（用于局部重新设计）。找到返回 True。"""
    rects = [FreeRect(safe_x, safe_y, cw - 2 * safe_x, ch - 2 * safe_y)]
    for box in obstacles:
        rects = [r for fr in rects for r in _split_rect(fr, box) if r.w > 1 and r.h > 1]
    rects = _prune(rects)
    fw, fh = footprint(item, preset)
    if fw <= 0 or fh <= 0:
        return False
    f = _choose_rect(rects, fw, fh, rng)
    if f is None:
        return False
    bx, by = _choose_pos(f, fw, fh, rng)
    item.x = round(bx + (fw - item.w) / 2.0, 2)
    item.y = round(by + (fh - item.h) / 2.0, 2)
    return True


def _priority(item: TextItem) -> float:
    """大块、重要的先放，利于装箱；同面积时一级标题略靠前。"""
    area = max(1.0, item.w * item.h)
    return area * (1.0 + (4 - item.tier) * 0.12)


def pack_items(
    items: list[TextItem], cw: float, ch: float, safe_x: float, safe_y: float,
    preset: Preset, rng: random.Random, obstacles: tuple[Rect, ...] = (),
) -> list[TextItem]:
    """把 items 放进安全区，直接写入每个 item 的 x/y。返回放不下的对象。

    调用前每个 item 的 size/w/h/direction/rotation/effects 必须已确定。
    obstacles 是锁定对象预先占据的框，装箱时会避开。
    """
    rects = [FreeRect(safe_x, safe_y, cw - 2 * safe_x, ch - 2 * safe_y)]
    for box in obstacles:
        rects = [r for fr in rects for r in _split_rect(fr, box) if r.w > 1 and r.h > 1]
    rects = _prune(rects)

    unplaced: list[TextItem] = []
    since_prune = 0
    for item in sorted(items, key=_priority, reverse=True):
        fw, fh = footprint(item, preset)
        if fw <= 0 or fh <= 0:
            unplaced.append(item)
            continue
        f = _choose_rect(rects, fw, fh, rng)
        if f is None:
            unplaced.append(item)
            continue
        bx, by = _choose_pos(f, fw, fh, rng)
        # 字面框居中于占位框，保证渲染出来的字稳稳落在空白格里
        item.x = round(bx + (fw - item.w) / 2.0, 2)
        item.y = round(by + (fh - item.h) / 2.0, 2)
        box = (bx, by, bx + fw, by + fh)
        # 只切分与本次放置相交的矩形；不相交的原样保留，避免全量重建
        nxt: list[FreeRect] = []
        for fr in rects:
            if (fr.x >= box[2] or fr.x + fr.w <= box[0]
                    or fr.y >= box[3] or fr.y + fr.h <= box[1]):
                nxt.append(fr)
            else:
                nxt.extend(r for r in _split_rect(fr, box) if r.w > 1 and r.h > 1)
        rects = nxt
        since_prune += 1
        # 周期性清理被包含的碎矩形，控制列表长度
        if since_prune >= 12:
            rects = _prune(rects)
            since_prune = 0
    return unplaced
