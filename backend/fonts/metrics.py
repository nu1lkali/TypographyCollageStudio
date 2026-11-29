"""字体度量与字形轮廓。

度量走轻量 sfnt（码位 -> 字形号 -> 步进宽度），不物化字形名；
轮廓走 fontTools，只在 SVG 转曲 / PDF 导出时按需加载。
"""
from __future__ import annotations

from functools import lru_cache
from typing import Optional

from PIL import ImageFont

from . import sfnt as sfntmod
from .registry import FontEntry, registry


def _make_path_pen(glyph_set):
    from fontTools.pens.basePen import BasePen

    class _PathPen(BasePen):
        def __init__(self, gs):
            super().__init__(gs)
            self.segments: list[tuple] = []
            self.cur = (0.0, 0.0)
            self.start = (0.0, 0.0)

        def _moveTo(self, pt):
            self.cur = pt
            self.start = pt
            self.segments.append(("M", pt))

        def _lineTo(self, pt):
            self.cur = pt
            self.segments.append(("L", pt))

        def _curveToOne(self, p1, p2, p3):
            self.segments.append(("C", p1, p2, p3))
            self.cur = p3

        def _qCurveToOne(self, p1, p2):
            c1 = (self.cur[0] + 2.0 / 3.0 * (p1[0] - self.cur[0]), self.cur[1] + 2.0 / 3.0 * (p1[1] - self.cur[1]))
            c2 = (p2[0] + 2.0 / 3.0 * (p1[0] - p2[0]), p2[1] + 2.0 / 3.0 * (p1[1] - p2[1]))
            self.segments.append(("C", c1, c2, p2))
            self.cur = p2

        def _closePath(self):
            if self.cur != self.start:
                self.segments.append(("L", self.start))
            self.segments.append(("Z",))
            self.cur = self.start

    return _PathPen(glyph_set)


class FontFace:
    def __init__(self, entry: FontEntry):
        self.entry = entry
        sf = sfntmod.open_sfnt(entry.path, entry.index)
        if sf is None:
            raise ValueError(f"无法读取字体: {entry.path}")
        try:
            basics = sfntmod.read_basics(sf)
            self.upem = float(basics["upem"] or 1000)
            self.ascent = float(basics["ascent"] or self.upem * 0.88)
            self.descent = -abs(float(basics["descent"] or self.upem * 0.12))
            self.num_glyphs = int(basics["num_glyphs"] or 0)
            self.cmap_gid = sfntmod.read_cmap(sf)
            self._hm = sfntmod.read_advances(sf, int(basics["num_hmetrics"] or 0), self.num_glyphs)
            self._vm = sfntmod.read_vadvances(sf, int(basics["num_vmetrics"] or 0), self.num_glyphs)
        finally:
            sf.close()
        self._ft = None
        self._glyph_set = None
        self._order: list[str] = []

    # ---------- 惰性加载 fontTools ----------
    def _ensure_ft(self) -> bool:
        if self._ft is not None:
            return True
        try:
            from fontTools.ttLib import TTFont

            self._ft = TTFont(self.entry.path, lazy=True, fontNumber=self.entry.index)
            self._order = list(self._ft.getGlyphOrder())
            self._glyph_set = self._ft.getGlyphSet()
            return True
        except Exception:
            self._ft = None
            return False

    @property
    def ascent_ratio(self) -> float:
        return self.ascent / self.upem

    @property
    def descent_ratio(self) -> float:
        return abs(self.descent) / self.upem

    def gid(self, ch: str) -> int:
        return self.cmap_gid.get(ord(ch), 0)

    def has_char(self, ch: str) -> bool:
        return self.gid(ch) != 0

    def advance(self, ch: str) -> float:
        g = self.gid(ch)
        if not g or g >= len(self._hm):
            return self.upem
        return float(self._hm[g] or self.upem)

    def vadvance(self, ch: str) -> float:
        g = self.gid(ch)
        if not g:
            return self.upem
        if self._vm and g < len(self._vm) and self._vm[g]:
            return float(self._vm[g])
        return self.upem

    def _glyph_name(self, ch: str) -> str:
        g = self.gid(ch)
        if not g or not self._ensure_ft():
            return ""
        if g < len(self._order):
            return self._order[g]
        return ""

    @lru_cache(maxsize=4096)
    def bbox(self, ch: str) -> tuple[float, float, float, float]:
        name = self._glyph_name(ch)
        if not name or name not in self._glyph_set:
            return (0.0, 0.0, self.upem, self.upem)
        try:
            from fontTools.pens.boundsPen import BoundsPen

            pen = BoundsPen(self._glyph_set)
            self._glyph_set[name].draw(pen)
            if pen.bounds is None:
                return (0.0, 0.0, 0.0, 0.0)
            return tuple(float(v) for v in pen.bounds)  # type: ignore[return-value]
        except Exception:
            return (0.0, 0.0, self.upem, self.upem)

    def outline(self, ch: str) -> list[tuple]:
        name = self._glyph_name(ch)
        if not name or name not in self._glyph_set:
            return []
        pen = _make_path_pen(self._glyph_set)
        try:
            self._glyph_set[name].draw(pen)
        except Exception:
            return []
        return pen.segments

    @lru_cache(maxsize=96)
    def pillow(self, px: int) -> ImageFont.FreeTypeFont:
        return ImageFont.truetype(self.entry.path, max(1, int(px)), index=self.entry.index)


@lru_cache(maxsize=400)
def face(font_id: str) -> Optional[FontFace]:
    registry.ensure_loaded()
    entry = registry.get(font_id)
    if not entry:
        return None
    try:
        return FontFace(entry)
    except Exception:
        return None


def measure_width(text: str, font_id: str, size: float) -> float:
    f = face(font_id)
    if not f:
        return size * len(text)
    return sum(f.advance(ch) for ch in text) * size / f.upem


def caret_offsets(text: str, font_id: str, size: float) -> list[float]:
    f = face(font_id)
    if not f:
        return [i * size for i in range(len(text) + 1)]
    scale = size / f.upem
    out = [0.0]
    acc = 0.0
    for ch in text:
        acc += f.advance(ch) * scale
        out.append(acc)
    return out


def clear_caches() -> None:
    face.cache_clear()
