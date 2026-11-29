"""字形排版引擎：把「文字 + 字体链」变成「每个字的绝对定位」。

坐标约定：
* 局部坐标，原点在文字框左上角；
* 每个字形给出 (x, y) = 基线左端锚点，以及 rot（0 或 90，顺时针，绕锚点旋转）。

竖排的两个关键公式（推导自“绕锚点旋转 90° 后字形正好落在格子中央”）：
    锚点 x = 格心 x + (下降部 - 上升部) / 2
    锚点 y = 格心 y - 步进 / 2
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable, Sequence

from .metrics import face
from .registry import registry

IDEO_ROTATE = set("。，、；：？！（）【】《》〈〉「」『』〔〕—…·‧・﹔")
ASCII_SET = set(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    ".,:;!?%+-/*=()[]{}'\"/&@#$<>_~^|\\"
)


@dataclass(frozen=True)
class Glyph:
    ch: str
    font_id: str
    size: float
    x: float
    y: float
    rot: int = 0


@dataclass(frozen=True)
class TextLayout:
    glyphs: tuple[Glyph, ...]
    width: float
    height: float
    lines: int
    missing: tuple[str, ...]
    line_height: float
    ascent: float
    descent: float


EMPTY = TextLayout(glyphs=(), width=0.0, height=0.0, lines=0, missing=(), line_height=0.0, ascent=0.0, descent=0.0)


@lru_cache(maxsize=2048)
def _resolve(text: str, chain: tuple[str, ...]) -> tuple[tuple[tuple[str, str], ...], tuple[str, ...]]:
    registry.ensure_loaded()
    avail = [fid for fid in chain if face(fid) is not None]
    pairs: list[tuple[str, str]] = []
    missing: list[str] = []
    seen: set[str] = set()
    for ch in text:
        if ch in seen or ch in "\r\n":
            continue
        seen.add(ch)
        hit = ""
        if ch != " ":
            for fid in avail:
                entry = registry.get(fid)
                if entry and entry.has_char(ch):
                    hit = fid
                    break
        pairs.append((ch, hit))
        if not hit and ch != " ":
            missing.append(ch)
    return tuple(pairs), tuple(missing)


@lru_cache(maxsize=4096)
def _layout_cached(
    text: str, chain: tuple[str, ...], size: float, direction: str,
    letter_spacing: float, line_spacing: float, max_width: float, max_height: float,
) -> TextLayout:
    if not text or size <= 0 or not chain:
        return EMPTY
    pairs, missing = _resolve(text, chain)
    assign = dict(pairs)
    primary = chain[0]
    base = face(primary) or face(assign.get(next(iter(assign), ""), "") or primary)
    if base is None:
        return EMPTY

    upem = base.upem
    asc = base.ascent / upem * size
    desc = base.descent / upem * size  # 负数
    line_h = (asc - desc) * max(0.6, line_spacing)

    def fid_of(ch: str) -> str:
        return assign.get(ch) or primary

    if direction == "v":
        return _vertical(text, size, fid_of, list(missing), asc, desc, letter_spacing, max_height)
    return _horizontal(text, size, fid_of, list(missing), line_h, asc, desc, letter_spacing, max_width)


def _horizontal(text, size, fid_of, missing, line_h, asc, desc, ls_em, max_width) -> TextLayout:
    ls = ls_em * size
    lines: list[list[tuple[str, float, str]]] = []
    cur: list[tuple[str, float, str]] = []
    cur_w = 0.0
    for li, seg in enumerate(text.split("\n")):
        if li:
            lines.append(cur)
            cur, cur_w = [], 0.0
        for ch in seg:
            f = face(fid_of(ch))
            adv = (f.advance(ch) / f.upem * size if f else size) + ls
            if max_width > 0 and cur and cur_w + adv > max_width:
                lines.append(cur)
                cur, cur_w = [], 0.0
            if ch == " " and not cur:
                continue
            cur.append((ch, adv, fid_of(ch)))
            cur_w += adv
    lines.append(cur)

    glyphs: list[Glyph] = []
    width = 0.0
    for i, line in enumerate(lines):
        y = i * line_h + asc
        x = 0.0
        for ch, adv, fid in line:
            if ch != " ":
                glyphs.append(Glyph(ch=ch, font_id=fid, size=size, x=x, y=y, rot=0))
            x += adv
        width = max(width, x - ls if line else 0.0)
    return TextLayout(tuple(glyphs), width, line_h * len(lines), len(lines), tuple(missing), line_h, asc, abs(desc))


def _vertical(text, size, fid_of, missing, asc, desc, ls_em, max_height) -> TextLayout:
    ls = ls_em * size
    col_w = size
    cells: list[tuple[int, float, str, str, float, int]] = []
    col = 0
    y = 0.0
    max_col_h = 0.0
    state = {"col": 0, "y": 0.0, "max": 0.0}

    def new_column() -> None:
        state["max"] = max(state["max"], state["y"])
        state["col"] += 1
        state["y"] = 0.0

    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "\n":
            new_column()
            i += 1
            continue
        if ch in ASCII_SET:
            run = []
            while i < n and text[i] in ASCII_SET:
                run.append(text[i])
                i += 1
            for rc in run:
                f = face(fid_of(rc))
                adv = f.advance(rc) / f.upem * size if f else size
                if max_height > 0 and state["y"] + adv > max_height:
                    new_column()
                cells.append((state["col"], state["y"], rc, fid_of(rc), adv, 90))
                state["y"] += adv + ls * 0.6
            continue
        f = face(fid_of(ch))
        vadv = (f.vadvance(ch) / f.upem * size if f else size) + ls
        if max_height > 0 and state["y"] + vadv > max_height:
            new_column()
        rot = 90 if ch in IDEO_ROTATE else 0
        cells.append((state["col"], state["y"], ch, fid_of(ch), vadv, rot))
        state["y"] += vadv
        i += 1
    state["max"] = max(state["max"], state["y"])
    col, max_col_h = state["col"], state["max"]

    n_cols = col + 1
    glyphs: list[Glyph] = []
    for c, top, ch, fid, cell_h, rot in cells:
        cx = (n_cols - 1 - c) * col_w + col_w / 2.0
        f = face(fid)
        adv = (f.advance(ch) / f.upem * size if f else size)
        if rot == 90:
            # 旋转字形的位置按「字形中心」给，渲染时绕中心转 90° 才不会偏
            ax = cx
            ay = top + cell_h / 2.0
        else:
            ax = cx - adv / 2.0
            ay = top + cell_h / 2.0 + (asc + desc) / 2.0
        glyphs.append(Glyph(ch=ch, font_id=fid, size=size, x=ax, y=ay, rot=rot))
    return TextLayout(tuple(glyphs), n_cols * col_w, max_col_h, n_cols, tuple(missing), col_w, asc, abs(desc))


def layout_text(
    text: str,
    chain: Iterable[str],
    size: float,
    direction: str = "h",
    letter_spacing: float = 0.0,
    line_spacing: float = 1.0,
    max_width: float = 0.0,
    max_height: float = 0.0,
) -> TextLayout:
    chain_t = tuple(dict.fromkeys([c for c in chain if c]))
    if not chain_t:
        return EMPTY
    return _layout_cached(
        text, chain_t, round(float(size), 3), direction,
        round(float(letter_spacing), 4), round(float(line_spacing), 3),
        round(float(max_width), 2), round(float(max_height), 2),
    )


def intrinsic_size(text: str, chain: Sequence[str], size: float, direction: str, letter_spacing: float = 0.0) -> tuple[float, float]:
    lay = layout_text(text, chain, size, direction, letter_spacing)
    return lay.width, lay.height


def fit_size(
    text: str,
    chain: Sequence[str],
    direction: str,
    box_w: float,
    box_h: float,
    start: float = 400.0,
    min_size: float = 6.0,
    letter_spacing: float = 0.0,
) -> float:
    """二分找能塞进给定框的最大字号。"""
    lo, hi = float(min_size), float(max(min_size, start))
    best = lo
    for _ in range(20):
        mid = (lo + hi) / 2.0
        w, h = intrinsic_size(text, chain, mid, direction, letter_spacing)
        if w <= box_w and h <= box_h:
            best = mid
            lo = mid
        else:
            hi = mid
        if hi - lo < 0.5:
            break
    return round(max(min_size, best), 2)


def clear_layout_cache() -> None:
    _layout_cached.cache_clear()
    _resolve.cache_clear()
