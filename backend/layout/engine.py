"""智能排版引擎。

流程：字体阵容 -> 按预设密度反推字号 -> 区域规划 -> 碰撞感知放置 -> 视觉评分 -> 多候选择优。

三条硬约束：
* 不改写、不丢弃任何用户文字；
* 锁定对象与锁定属性在重新生成时保持不动；
* 同一 (文字集, 预设, 种子) 必须得到同一结果。
"""
from __future__ import annotations

import math
import random
import zlib
from dataclasses import dataclass
from typing import Optional

import numpy as np

from ..core.models import ColorValue, LayoutResult, Project, TextEffects, TextItem
from ..fonts import textlayout
from ..fonts.metrics import face
from ..fonts.registry import registry
from . import fontselect, packing
from .palettes import CREAM, GOLD, GRAY, OFFWHITE, RED, Preset, Zone, get_preset
from .scoring import TIER_WEIGHT, overlap_area, rotated_aabb, score_layout

# 装箱布局：目标填充率（占位框总面积 / 安全区面积）。
# 留足余量给错落排布，避免为了追密度把字号撑到装不下。
PACK_FILL = 0.72
MIN_FONT = 12.0

ROLE_FOR_TIER = {1: "main", 2: "sub", 3: "body", 4: "decor"}
# 面积分配权重：一级标题吃掉大头，装饰只占一点
AREA_WEIGHT = {1: 7.5, 2: 2.4, 3: 1.0, 4: 0.42}

# 各层级配色权重（米白为主，红作强调，金少量，灰只做装饰）
COLOR_WEIGHTS = {
    1: [(CREAM, 0.44), (RED, 0.36), (GOLD, 0.20)],
    2: [(CREAM, 0.46), (RED, 0.28), (GOLD, 0.18), (OFFWHITE, 0.08)],
    3: [(CREAM, 0.50), (OFFWHITE, 0.24), (GRAY, 0.14), (RED, 0.12)],
    4: [(GRAY, 0.44), (OFFWHITE, 0.34), (GOLD, 0.22)],
}


def _seed_int(*parts) -> int:
    return zlib.crc32(":".join(str(p) for p in parts).encode("utf-8"))


class OccGrid:
    """粗粒度占位网格，用来快速估算「这块地方有多挤」。"""

    def __init__(self, canvas_w: float, canvas_h: float, rows: int = 48):
        self.canvas_w = canvas_w
        self.canvas_h = canvas_h
        self.rows = rows
        self.cell = canvas_h / rows
        self.cols = max(8, int(math.ceil(canvas_w / self.cell)))
        self.arr = np.zeros((self.rows, self.cols), dtype=np.float32)

    def _slice(self, box):
        x0 = int(max(0, math.floor(box[0] / self.cell)))
        y0 = int(max(0, math.floor(box[1] / self.cell)))
        x1 = int(min(self.cols, math.ceil(box[2] / self.cell)))
        y1 = int(min(self.rows, math.ceil(box[3] / self.cell)))
        return x0, y0, x1, y1

    def mean(self, box) -> float:
        x0, y0, x1, y1 = self._slice(box)
        if x1 <= x0 or y1 <= y0:
            return 0.0
        return float(self.arr[y0:y1, x0:x1].mean())

    def peak(self, box) -> float:
        x0, y0, x1, y1 = self._slice(box)
        if x1 <= x0 or y1 <= y0:
            return 0.0
        return float(self.arr[y0:y1, x0:x1].max())

    def add(self, box, weight: float) -> None:
        x0, y0, x1, y1 = self._slice(box)
        if x1 > x0 and y1 > y0:
            np.maximum(self.arr[y0:y1, x0:x1], weight, out=self.arr[y0:y1, x0:x1])


def _zones_px(preset: Preset, cw: float, ch: float) -> list[Zone]:
    return [Zone(z.x * cw, z.y * ch, z.w * cw, z.h * ch, z.role, z.weight) for z in preset.zones]


def _ink_pad(item: TextItem, size: float, preset: Optional[Preset] = None) -> float:
    """字面框之外的间隙。与装箱模块共用同一套紧凑口径，避免两处不一致。"""
    if preset is None:
        return size * 0.02
    return packing.ink_pad(item, size, preset)


def _item_box(item: TextItem, preset: Optional[Preset] = None) -> tuple[float, float, float, float]:
    """对象的占位框：字面框 + 往外溢的墨 + 预设最小间距。"""
    pad = _ink_pad(item, item.size, preset)
    return rotated_aabb(item.x - pad, item.y - pad, item.w + pad * 2, item.h + pad * 2, item.rotation)


def _zone_pool(zones: list[Zone], tier: int) -> list[Zone]:
    if tier == 1:
        mains = [z for z in zones if z.role == "main"]
        if mains:
            return mains
    if tier == 2:
        subs = [z for z in zones if z.role == "sub"]
        if subs:
            return subs
    if tier == 3:
        cand = [z for z in zones if z.role in ("body", "vertical", "decor")]
        if cand:
            return cand
    return [z for z in zones if z.role in ("decor", "body")] or zones


def _pick_zone(zones: list[Zone], tier: int, rng: random.Random) -> Zone:
    pool = _zone_pool(zones, tier)
    weights = [max(0.05, z.weight) for z in pool]
    r = rng.uniform(0, sum(weights))
    acc = 0.0
    for z, w in zip(pool, weights):
        acc += w
        if r <= acc:
            return z
    return pool[-1]


def _weighted_color(rng: random.Random, tier: int, palette: list[ColorValue]) -> tuple[ColorValue, float]:
    table = COLOR_WEIGHTS.get(tier, COLOR_WEIGHTS[3])
    usable = [(c, w) for c, w in table if any(_same(c, p) for p in palette)] or [(palette[0], 1.0)]
    total = sum(w for _, w in usable)
    r = rng.uniform(0, total)
    acc = 0.0
    for c, w in usable:
        acc += w
        if r <= acc:
            break
    else:
        c = usable[-1][0]
    opacity = 1.0 if tier <= 2 else (rng.uniform(0.78, 1.0) if tier == 3 else rng.uniform(0.45, 0.8))
    return c, opacity


def _same(a: ColorValue, b: ColorValue) -> bool:
    return a.authoritative_rgb() == b.authoritative_rgb()


def _effects_for(rng: random.Random, preset: Preset, tier: int) -> TextEffects:
    base = {
        "dense_newspaper": 0.26,
        "big_headline": 0.16,
        "irregular_collage": 0.38,
        "retro_poster": 0.30,
        "ultra_dense": 0.34,
        "balanced": 0.10,
    }.get(preset.key, 0.25)
    wear = rng.uniform(base * 0.35, base * 1.15)
    if tier >= 3:
        wear = min(0.75, wear * 1.15)
    return TextEffects(
        wear=round(min(0.8, wear), 3),
        grain=round(rng.uniform(0.03, 0.16), 3),
        ink_loss=round(rng.uniform(0.0, base * 0.5), 3),
        shadow=round(rng.uniform(0.0, 0.16) if tier <= 2 else 0.0, 3),
        shadow_offset=round(rng.uniform(0.03, 0.06), 3),
        stroke=0.0,
        misregistration=round(rng.uniform(0.0, 0.22), 3),
        opacity=1.0,
    )


def _avg_adv(item: TextItem, chain: list[str]) -> float:
    f = face(item.font_id) or (face(chain[0]) if chain else None)
    if f is None:
        return 0.95
    vals = [f.advance(c) / f.upem for c in item.text if c.strip()]
    if not vals:
        return 0.95
    return max(0.18, min(1.0, sum(vals) / len(vals)))


def _estimate_size(area: float, n: int, avg_adv: float, direction: str) -> float:
    n = max(1, n)
    if direction == "v":
        return math.sqrt(max(1.0, area) / n)
    return math.sqrt(max(1.0, area) / (n * max(0.2, avg_adv)))


def _fit_text_size(item: TextItem, chain: list[str], direction: str, box_w: float, box_h: float, start: float) -> float:
    if box_w <= 4 or box_h <= 4:
        return max(8.0, start * 0.25)
    return textlayout.fit_size(
        item.text, chain, direction, box_w, box_h, start=start, min_size=8.0, letter_spacing=item.letter_spacing
    )


def _place(
    item: TextItem, w: float, h: float, zone: Zone, cw: float, ch: float,
    rng: random.Random, grid: OccGrid, safe_x: float, safe_y: float,
    boxes: Optional[list[tuple[float, float, float, float]]] = None,
    important: Optional[list[tuple[float, float, float, float]]] = None,
) -> tuple[float, float, float]:
    anchors = ["tl", "tl", "c", "tc", "c", "br"] if item.tier <= 2 else ["tl", "c", "c", "br", "tc", "bl"]
    tries = 30 if item.tier <= 2 else 20
    importance = TIER_WEIGHT.get(item.tier, 0.3)
    best_pen = float("inf")
    best_xy = (zone.x, zone.y)
    area = max(1.0, w * h)

    # 对象比区域还大时（典型是长竖排），退回整张画布，否则会被挤死在区域角落
    if w > zone.w or h > zone.h:
        zone = Zone(safe_x * 0.6, safe_y * 0.6, cw - safe_x * 1.2, ch - safe_y * 1.2, zone.role, zone.weight)

    max_x = max(safe_x, cw - safe_x - w)
    max_y = max(safe_y, ch - safe_y - h)
    zx0 = max(safe_x, zone.x)
    zy0 = max(safe_y, zone.y)
    zx1 = min(max(safe_x, cw - safe_x - w), zone.x + zone.w - w)
    zy1 = min(max(safe_y, ch - safe_y - h), zone.y + zone.h - h)
    if zx1 < zx0:
        zx1 = zx0
    if zy1 < zy0:
        zy1 = zy0

    for t in range(tries):
        anchor = anchors[t] if t < len(anchors) else rng.choice(anchors)
        if anchor == "tl":
            px = zx0 + rng.uniform(0, max(0.0, (zx1 - zx0) * 0.3))
            py = zy0 + rng.uniform(0, max(0.0, (zy1 - zy0) * 0.3))
        elif anchor == "tc":
            px = zx0 + rng.uniform(0, max(0.0, zx1 - zx0))
            py = zy0 + rng.uniform(0, max(0.0, (zy1 - zy0) * 0.35))
        elif anchor == "bl":
            px = zx0 + rng.uniform(0, max(0.0, (zx1 - zx0) * 0.35))
            py = zy1 - rng.uniform(0, max(0.0, (zy1 - zy0) * 0.35))
        elif anchor == "br":
            px = zx1 - rng.uniform(0, max(0.0, (zx1 - zx0) * 0.45))
            py = zy1 - rng.uniform(0, max(0.0, (zy1 - zy0) * 0.45))
        else:
            px = rng.uniform(zx0, zx1)
            py = rng.uniform(zy0, zy1)
        px = min(max(px, safe_x * 0.4), max_x)
        py = min(max(py, safe_y * 0.4), max_y)

        box = rotated_aabb(px, py, w, h, item.rotation)
        if box[0] < 0 or box[1] < 0 or box[2] > cw or box[3] > ch:
            pen = 3.0 + grid.mean(box)
        else:
            # 均值反映「这里已经有东西」，峰值反映「会不会压到重要的字」，
            # 真实框重叠比例决定「会不会难看地叠在一起」；压到大标题要重罚
            ov = 0.0
            for b in boxes or ():
                ov += overlap_area(box, b)
            ovr = ov / area
            ov_imp = 0.0
            for b in important or ():
                ov_imp += overlap_area(box, b)
            ovr_imp = ov_imp / area
            pen = (
                grid.mean(box) * 0.26
                + grid.peak(box) * 0.22
                + min(2.6, ovr * 4.2)
                + min(3.4, ovr_imp * 8.0)
            ) * (0.55 + 0.85 * importance)
        if pen < best_pen:
            best_pen, best_xy = pen, (px, py)
        if pen <= 0.012:
            break
    return best_pen, best_xy[0], best_xy[1]


def _make_cast(project: Project, preset: Preset, rng: random.Random) -> dict[str, list[str]]:
    """一套方案里只用 4-6 个字体，避免每条文字都换个字体导致画面散。"""
    texts = [i.text for i in project.items if i.text.strip() and not i.hidden]
    sample = "".join(texts)[:400]
    title_pool = list(fontselect.candidate_pool(sample, tuple(preset.title_categories), True))
    body_pool = list(fontselect.candidate_pool(sample, tuple(preset.body_categories), False))
    if not title_pool:
        title_pool = body_pool
    if not body_pool:
        body_pool = title_pool
    # 候选池里随机抽 2 个标题字体 + 3 个正文字体，剩下的走回退
    rng.shuffle(title_pool)
    rng.shuffle(body_pool)
    titles = title_pool[:2]
    bodies = [f for f in body_pool if f not in titles][:3]
    if not titles and not bodies:
        allf = [e.id for e in registry.cjk_fonts()][:4]
        titles, bodies = allf[:2], allf[2:]
    return {"title": titles or bodies, "body": bodies or titles}


def _covers(font_id: str, text: str) -> bool:
    entry = registry.get(font_id)
    if not entry:
        return False
    return all(entry.has_char(c) for c in text if c not in "\r\n\t ")


@dataclass
class Candidate:
    items: list[TextItem]
    score: float
    metrics: dict
    unplaced: list[dict]


def _build_candidate(project: Project, preset: Preset, rng: random.Random, respect_locks: bool) -> Candidate:
    cw, ch = float(project.canvas.px_w), float(project.canvas.px_h)
    safe_x = cw * preset.margin_ratio
    safe_y = ch * preset.margin_ratio
    zones = _zones_px(preset, cw, ch)
    grid = OccGrid(cw, ch)

    items = [i.model_copy(deep=True) for i in project.items if i.text.strip() and not i.hidden]
    locked = {i.id for i in items if respect_locks and (i.locked or i.lock_flags.any_locked())}
    free = [i for i in items if i.id not in locked]

    # 锁定对象先占位
    placed_boxes: list[tuple[float, float, float, float]] = []
    important_boxes: list[tuple[float, float, float, float]] = []
    for item in items:
        if item.id in locked:
            chain = [item.font_id] + list(item.fallback_ids)
            if (item.w <= 0 or item.h <= 0) and item.text:
                lay = textlayout.layout_text(item.text, chain, item.size, item.direction, item.letter_spacing, item.line_spacing)
                item.w, item.h = lay.width, lay.height
            box = _item_box(item, preset)
            placed_boxes.append(box)
            if item.tier <= 2:
                important_boxes.append(box)
            grid.add(box, TIER_WEIGHT.get(item.tier, 0.3))

    cast = _make_cast(project, preset, rng)

    # 1) 字体与方向
    for item in free:
        if not item.lock_flags.font:
            pool = [f for f in (cast["title"] if item.tier <= 2 else cast["body"]) if _covers(f, item.text)]
            if not pool:
                pool = [f for f in fontselect.candidate_pool(item.text, (), item.tier <= 2) if _covers(f, item.text)]
            if not pool:
                pool = [f for f in cast["body"] + cast["title"] if _covers(f, item.text)]
            if pool:
                # 标题更倾向首个字体，正文均匀分布
                if item.tier <= 2:
                    item.font_id = pool[0] if rng.random() < 0.62 else rng.choice(pool)
                else:
                    item.font_id = rng.choice(pool)
                entry = registry.get(item.font_id)
                item.font_family = entry.display if entry else ""
                item.fallback_ids = [f for f in cast["body"] if f != item.font_id][:3]
        if not item.lock_flags.direction:
            item.direction = "v" if (rng.random() < preset.vertical_prob and len(item.text.strip()) >= 2) else "h"
        if not item.lock_flags.rotation:
            if rng.random() < preset.tilt_prob:
                ang = rng.choice(preset.rotation_choices)
                if item.direction == "v":
                    ang = min(ang, 2.0)
                item.rotation = round(ang * (1 if rng.random() < 0.5 else -1), 2)
            else:
                item.rotation = 0.0
        if not item.lock_flags.color:
            item.color, item.opacity = _weighted_color(rng, item.tier, preset.palette)

    # 2) 字号规划：先给每个层级一个基准字号（保证「有大有小」），
    #    再解一个全局缩放系数 k，使所有占位框面积之和落在安全区的 PACK_FILL 以内。
    #    面积近似正比于字号平方，故 k = sqrt(目标面积 / 当前面积)，迭代让折行收敛。
    def base_size(tier: int) -> float:
        lo, hi = preset.size_mix.get(tier, (0.010, 0.030))
        return ch * (lo + hi) / 2.0

    plan: dict[str, float] = {}
    for item in free:
        # 层级基准 + 同层内的随机扰动，让字号错落但不乱
        plan[item.id] = base_size(item.tier) * rng.uniform(0.80, 1.24)

    def layout_at(item: TextItem, size: float) -> None:
        chain = [item.font_id] + list(item.fallback_ids)
        max_w = cw - 2 * safe_x if item.direction == "h" else 0.0
        max_h = ch - 2 * safe_y if item.direction == "v" else 0.0
        # 记录折行约束，渲染器必须用同样的参数重新布局，否则
        # 布局阶段折成多列、渲染阶段却排成单列，会溢出画布被裁切。
        item.meta["box_max"] = [max_w, max_h]
        lay = textlayout.layout_text(
            item.text, chain, size, item.direction, item.letter_spacing, item.line_spacing,
            max_width=max_w, max_height=max_h,
        )
        item.w, item.h = lay.width, lay.height

    usable = max(1.0, (cw - 2 * safe_x) * (ch - 2 * safe_y))
    target_area = usable * PACK_FILL
    for _ in range(4):
        total_area = 0.0
        for item in free:
            item.size = max(MIN_FONT, plan[item.id])
            layout_at(item, item.size)
            fw, fh = packing.footprint(item, preset)
            total_area += fw * fh
        if total_area <= 1:
            break
        k = math.sqrt(target_area / total_area)
        k = max(0.18, min(3.0, k))
        if abs(k - 1.0) < 0.015:
            break
        for item in free:
            # 单项上限：放宽到 2.4，让主标题有足够大的视觉冲击；
            # 同时保留上限，避免单个字吞掉整张画布把其它字全挤没。
            hi = preset.size_mix.get(item.tier, (0.010, 0.030))[1] * ch * 2.4
            plan[item.id] = max(MIN_FONT, min(hi, plan[item.id] * k))

    # 3) 放置：装箱布局，几何上保证零重叠。
    #    锁定位置的对象保持原位并作为障碍；锁定字号的对象保持字号。
    unplaced: list[dict] = []
    anchors: list[tuple[float, float, float, float]] = []

    for item in free:
        chain = [item.font_id] + list(item.fallback_ids)
        if not item.font_id or not chain:
            unplaced.append({"id": item.id, "text": item.text, "reason": "没有可用字体"})
            continue
        # 非字号锁定的对象用规划字号，并重新量框（带折行）
        if not item.lock_flags.size:
            item.size = max(MIN_FONT, plan.get(item.id, ch * 0.03))
            layout_at(item, item.size)
        if item.w <= 0 or item.h <= 0:
            unplaced.append({"id": item.id, "text": item.text, "reason": "文字框为空"})
            continue
        # 字面框必须留足余量：尤其一级标题，占满整高会顶到画布边被裁切，观感很差。
        # 用 tighter 的可用范围（安全区再内收），让每个字都呼吸得开。
        limit_w = (cw - 2 * safe_x) * 0.94
        limit_h = (ch - 2 * safe_y) * (0.80 if item.tier <= 2 else 0.92)
        guard = 0
        while (item.w > limit_w or item.h > limit_h) and guard < 24 and not item.lock_flags.size:
            item.size *= 0.86
            layout_at(item, item.size)
            guard += 1
        if not item.lock_flags.effects:
            item.effects = _effects_for(rng, preset, item.tier)
        # 位置锁定的对象不参与装箱，但要作为障碍让其它字避开
        if item.locked or item.lock_flags.position:
            anchors.append(_item_box(item, preset))

    # 参与装箱的对象：位置未锁定的
    to_pack = [i for i in free if i.id not in {x.id for x in unplaced} and not (i.locked or i.lock_flags.position)]
    left = packing.pack_items(to_pack, cw, ch, safe_x, safe_y, preset, rng, tuple(anchors))
    # 已成功装箱的对象成为后续重试的障碍，保证重试不会压到别人
    placed_ids = {i.id for i in to_pack} - {i.id for i in left}
    for item in to_pack:
        if item.id in placed_ids:
            anchors.append(_item_box(item, preset))

    # 兜底：极少数塞不进的（通常是超长字），逐级缩小重试；仍不行才记 unplaced
    still: list[TextItem] = []
    for item in left:
        if item.lock_flags.size:
            still.append(item)
            continue
        chain = [item.font_id] + list(item.fallback_ids)
        done = False
        for k in (0.86, 0.74, 0.62, 0.5, 0.4):
            item.size = max(MIN_FONT, item.size * k)
            layout_at(item, item.size)
            retry = packing.pack_items([item], cw, ch, safe_x, safe_y, preset, rng, tuple(anchors))
            if not retry:
                anchors.append(_item_box(item, preset))
                done = True
                break
        if not done:
            still.append(item)
    for item in still:
        unplaced.append({"id": item.id, "text": item.text, "reason": "文字过多，画布容纳不下"})

    for item in free:
        if item.font_id:
            miss = [c for c in item.text if c not in "\r\n\t " and not registry.get(item.font_id).has_char(c)]
            if miss:
                item.meta["missing"] = sorted(set(miss))

    # 保留未参与排版的对象（隐藏的、空白的），保证不丢数据
    others = [i.model_copy(deep=True) for i in project.items if i.text.strip() == "" or i.hidden]
    all_items = items + others
    all_items.sort(key=lambda i: i.z)
    sc = score_layout(all_items, cw, ch, preset)
    return Candidate(items=all_items, score=sc.total, metrics=sc.metrics, unplaced=unplaced)


def _relieve(items: list[TextItem], cw: float, ch: float, safe_x: float, safe_y: float, preset: Preset, rng: random.Random) -> int:
    """分离收尾：只处理压得过狠的对象，把它们挪到空白处。

    随机撒点放置难免有物件叠在一起，这里做一次确定性的收尾，
    把「压了别人一大半」的对象重放到空白位置，允许的轻微重叠由预设控制。
    """
    from .scoring import overlap_area

    live = [i for i in items if i.w > 0 and i.h > 0]
    # 先把所有对象的现有占位框填进来，逐个处理时只摘掉自己：
    # 这样每个对象都能看到后来者的位置，不会挪完又压到下一件上。
    boxes: dict[str, tuple[float, float, float, float]] = {i.id: _item_box(i, preset) for i in live}
    tiers: dict[str, int] = {i.id: i.tier for i in live}
    order = sorted(live, key=lambda i: (i.tier, i.z))

    def ratios(box) -> tuple[float, float]:
        """返回 (与所有对象的最大重叠比例, 与一二级文字的最大重叠比例)。"""
        area = max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
        worst_all = 0.0
        worst_key = 0.0
        for iid, ob in boxes.items():
            ov = overlap_area(box, ob)
            if ov <= 0:
                continue
            r = ov / area
            if r > worst_all:
                worst_all = r
            if tiers.get(iid, 3) <= 2 and r > worst_key:
                worst_key = r
        return worst_all, worst_key

    def spill(box) -> float:
        """越出安全区的比例。旋转会把框顶出去，不处理就会被画布边缘裁掉半个字。"""
        dx = max(0.0, safe_x - box[0]) + max(0.0, box[2] - (cw - safe_x))
        dy = max(0.0, safe_y - box[1]) + max(0.0, box[3] - (ch - safe_y))
        if dx <= 0 and dy <= 0:
            return 0.0
        w = max(1.0, box[2] - box[0])
        h = max(1.0, box[3] - box[1])
        return (dx + dy) / max(w, h)

    def box_at(item: TextItem, px: float, py: float, w: float, h: float, size: float):
        pad = _ink_pad(item, size, preset)
        return rotated_aabb(px - pad, py - pad, w + pad * 2, h + pad * 2, item.rotation)

    moved = 0
    for item in order:
        if item.locked or item.lock_flags.position:
            continue
        cur = boxes[item.id]
        limit = 0.0 if item.tier <= 2 else min(0.02, preset.overlap_allow)
        key_limit = 0.0   # 一二级文字不允许被压，哪怕一点点
        boxes.pop(item.id, None)
        base, key = ratios(cur)
        if base <= limit and key <= key_limit and spill(cur) <= 1e-6:
            boxes[item.id] = cur
            continue

        def fits(box) -> bool:
            ra, rk = ratios(box)
            return ra <= limit and rk <= key_limit and spill(box) <= 1e-6

        def near(item_w: float, item_h: float, size: float, rings: int = 9) -> Optional[tuple[float, float]]:
            """从原位一圈圈往外找最近的空位。挪得越少，版面越不容易散。"""
            hi_x = max(safe_x, cw - safe_x - item_w)
            hi_y = max(safe_y, ch - safe_y - item_h)
            span = min(cw, ch) * 0.40
            for k in range(rings + 1):
                r = span * k / rings
                cnt = 1 if k == 0 else 12
                hits = []
                for a in range(cnt):
                    ang = 2.0 * math.pi * a / cnt
                    px = min(max(item.x + r * math.cos(ang), safe_x), hi_x)
                    py = min(max(item.y + r * math.sin(ang), safe_y), hi_y)
                    if fits(box_at(item, px, py, item_w, item_h, size)):
                        hits.append((px, py))
                if hits:
                    # 同一圈里挑离版心最近的，别把字顶到边上去
                    return min(hits, key=lambda p: abs(p[0] - cw / 2) + abs(p[1] - ch / 2))
            return None

        def anywhere(item_w: float, item_h: float, size: float, tries: int = 700) -> Optional[tuple[float, float]]:
            """附近实在塞不下，才退回全画布找，且只接受完全干净的位置。"""
            hi_x = max(safe_x, cw - safe_x - item_w)
            hi_y = max(safe_y, ch - safe_y - item_h)
            for _ in range(tries):
                px = rng.uniform(safe_x, hi_x)
                py = rng.uniform(safe_y, hi_y)
                if fits(box_at(item, px, py, item_w, item_h, size)):
                    return (px, py)
            return None

        best_xy = near(item.w, item.h, item.size)
        best_size = None
        if best_xy is None:
            best_xy = anywhere(item.w, item.h, item.size)
        if best_xy is None and not item.lock_flags.size:
            # 还是塞不下就一路缩，压不下别人的字也别硬叠着
            chain = [item.font_id] + list(item.fallback_ids)
            ladder = (0.92, 0.86, 0.80, 0.74, 0.68, 0.62) if item.tier >= 3 else (0.94, 0.88)
            floor = preset.size_mix.get(item.tier, (0.010, 0.030))[0] * ch * 0.8
            for k in ladder:
                size = item.size * k
                if size < floor:
                    break
                lay = textlayout.layout_text(
                    item.text, chain, size, item.direction, item.letter_spacing, item.line_spacing
                )
                spot = near(lay.width, lay.height, size) or anywhere(lay.width, lay.height, size, 300)
                if spot is not None:
                    item.w, item.h, best_size, best_xy = lay.width, lay.height, size, spot
                    break
        if best_xy is not None:
            if best_size is not None:
                item.size = round(best_size, 2)
            item.x, item.y = round(best_xy[0], 2), round(best_xy[1], 2)
            cur = _item_box(item, preset)
            moved += 1
        boxes[item.id] = cur
    return moved


def _fill_gaps(items: list[TextItem], cw: float, ch: float, safe_x: float, safe_y: float, preset: Preset) -> int:
    """收尾：把还有余地的字撑大，去顶住旁边的空缺。

    随机放置天然会留下碎空，靠挪位置补不干净；让字自己长到挨住邻居，
    版面才会像手工拼贴那样实。层级靠上下限守住。
    """
    from .scoring import overlap_area

    live = [i for i in items if i.w > 0 and i.h > 0]
    if not live:
        return 0
    boxes: dict[str, tuple[float, float, float, float]] = {i.id: _item_box(i, preset) for i in live}
    t1 = [i.size for i in live if i.tier == 1]
    top = max(t1) if t1 else ch * 0.18
    cap_ratio = {2: 0.62, 3: 0.34, 4: 0.22}

    grown = 0
    for item in sorted(live, key=lambda i: -i.w * i.h):
        if item.locked or item.lock_flags.size or item.tier <= 1:
            continue
        hi = preset.size_mix.get(item.tier, (0.01, 0.03))[1] * ch * 1.20
        hi = min(hi, top * cap_ratio.get(item.tier, 0.22))
        if hi <= item.size * 1.02:
            continue
        chain = [item.font_id] + list(item.fallback_ids)
        boxes.pop(item.id, None)
        done = False
        for k in (1.18, 1.12, 1.06):
            size = item.size * k
            if size > hi:
                continue
            lay = textlayout.layout_text(
                item.text, chain, size, item.direction, item.letter_spacing, item.line_spacing
            )
            pad = _ink_pad(item, size, preset)
            cx = item.x + item.w / 2.0
            cy = item.y + item.h / 2.0
            for dx, dy in ((0, 0), (0, -1), (0, 1), (-1, 0), (1, 0)):
                px = cx - lay.width / 2.0 + dx * size * 0.04
                py = cy - lay.height / 2.0 + dy * size * 0.04
                box = rotated_aabb(px - pad, py - pad, lay.width + pad * 2, lay.height + pad * 2, item.rotation)
                if box[0] < safe_x or box[1] < safe_y or box[2] > cw - safe_x or box[3] > ch - safe_y:
                    continue
                if any(overlap_area(box, ob) > 0 for ob in boxes.values()):
                    continue
                item.size = round(size, 2)
                item.w, item.h = lay.width, lay.height
                item.x, item.y = round(px, 2), round(py, 2)
                boxes[item.id] = box
                grown += 1
                done = True
                break
            if done:
                break
        if not done:
            boxes[item.id] = _item_box(item, preset)
    return grown


def generate(
    project: Project,
    preset_key: Optional[str] = None,
    seed: Optional[int] = None,
    candidates: int = 18,
    respect_locks: bool = True,
) -> LayoutResult:
    key = preset_key or project.preset
    preset = get_preset(key)
    base_seed = seed if seed is not None else project.seed
    candidates = max(1, min(60, int(candidates)))

    best: Optional[Candidate] = None
    for idx in range(candidates):
        rng = random.Random(_seed_int(base_seed, key, idx))
        cand = _build_candidate(project, preset, rng, respect_locks)
        if best is None or cand.score > best.score:
            best = cand
        # 装箱布局首轮质量已足够高时无需再试。数据量大时单候选更贵，
        # 用更低的阈值尽早收手；数据少时多比几个候选挑更好看的版面。
        if cand.score >= (88 if len(project.items) <= 30 else 80):
            break
    assert best is not None

    # 装箱布局在几何上已保证零重叠；旧的 _relieve/_fill_gaps 是随机撒点时代的
    # 收尾，会把字撑大重新制造重叠，这里不再使用。只做一次纯几何校验式分离：
    # 万一锁定对象与自动对象意外相撞，仅把可移动的一方挪到最近的空位，绝不撑大。
    cw, ch = float(project.canvas.px_w), float(project.canvas.px_h)
    safe_x, safe_y = cw * preset.margin_ratio, ch * preset.margin_ratio
    rng = random.Random(_seed_int(base_seed, "relieve"))
    if _relieve(best.items, cw, ch, safe_x, safe_y, preset, rng):
        rescored = score_layout(best.items, cw, ch, preset)
        best.score = rescored.total
        best.metrics = rescored.metrics

    out = project.model_copy(deep=True)
    out.items = best.items
    out.preset = preset.key
    out.seed = int(base_seed)
    out.background = preset.background.model_copy(deep=True)
    out.palette = [c.model_copy(deep=True) for c in preset.palette]
    out.generator = {
        "preset": preset.key,
        "seed": int(base_seed),
        "candidates": candidates,
        "score": round(best.score, 2),
        "metrics": {k: round(v, 4) for k, v in best.metrics.items()},
    }

    missing = []
    for it in best.items:
        miss = it.meta.get("missing") or []
        if miss:
            missing.append({"id": it.id, "text": it.text, "chars": miss})
    return LayoutResult(
        project=out, score=round(best.score, 2), metrics=out.generator["metrics"], unplaced=best.unplaced, missing=missing
    )


# --------------------------------------------------------------------------
# 局部重新设计：只影响选中的对象，绝不触发整张画布重排
# --------------------------------------------------------------------------
REDESIGN_FIELDS = ("font", "color", "size", "position", "rotation", "direction", "effects")


def redesign(project: Project, item_id: str, fields: list[str] | None = None, seed: Optional[int] = None) -> TextItem:
    preset = get_preset(project.preset)
    cw, ch = float(project.canvas.px_w), float(project.canvas.px_h)
    safe_x = cw * preset.margin_ratio
    safe_y = ch * preset.margin_ratio
    zones = _zones_px(preset, cw, ch)

    item = project.item_by_id(item_id)
    if not item:
        raise KeyError(f"对象不存在: {item_id}")
    targets = fields or list(REDESIGN_FIELDS)
    rng = random.Random(_seed_int(seed if seed is not None else project.seed, item_id, ",".join(targets), random.random()))

    # 其它对象作为障碍，局部重设计只在本对象的空位里落脚，绝不压字
    obstacles = tuple(
        _item_box(other, preset) for other in project.items
        if other.id != item_id and not other.hidden and other.w > 0 and other.h > 0
    )

    cast = _make_cast(project, preset, rng)
    chain = [item.font_id] + list(item.fallback_ids)

    if "font" in targets:
        pool = [f for f in (cast["title"] if item.tier <= 2 else cast["body"]) if _covers(f, item.text)]
        pool = [f for f in pool if f != item.font_id] or pool
        if pool:
            item.font_id = rng.choice(pool)
            entry = registry.get(item.font_id)
            item.font_family = entry.display if entry else item.font_family
            chain = [item.font_id] + list(item.fallback_ids)
    if "color" in targets:
        item.color, item.opacity = _weighted_color(rng, item.tier, preset.palette)
    if "direction" in targets and len(item.text.strip()) >= 2:
        item.direction = "v" if item.direction == "h" else "h"
    if "rotation" in targets:
        item.rotation = round(rng.choice(preset.rotation_choices), 2)
    if "size" in targets:
        item.size = round(item.size * rng.uniform(0.8, 1.28), 2)
    if "effects" in targets:
        item.effects = _effects_for(rng, preset, item.tier)

    max_w = cw - 2 * safe_x if item.direction == "h" else 0.0
    max_h = ch - 2 * safe_y if item.direction == "v" else 0.0
    lay = textlayout.layout_text(
        item.text, chain, item.size, item.direction, item.letter_spacing, item.line_spacing,
        max_width=max_w, max_height=max_h,
    )
    item.w, item.h = lay.width, lay.height

    if "position" in targets:
        found = packing.place_one(item, cw, ch, safe_x, safe_y, preset, rng, obstacles)
        if not found:
            # 换方向再试一次，横排塞不下时竖排往往能塞下
            if len(item.text.strip()) >= 2:
                item.direction = "v" if item.direction == "h" else "h"
                max_w = cw - 2 * safe_x if item.direction == "h" else 0.0
                max_h = ch - 2 * safe_y if item.direction == "v" else 0.0
                lay = textlayout.layout_text(
                    item.text, chain, item.size, item.direction, item.letter_spacing, item.line_spacing,
                    max_width=max_w, max_height=max_h,
                )
                item.w, item.h = lay.width, lay.height
                packing.place_one(item, cw, ch, safe_x, safe_y, preset, rng, obstacles)

    item.meta["has_pos"] = True
    return item
