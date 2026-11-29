"""字体子集化与预览图。

浏览器端要按真实字体渲染预览，直接下发 15MB 的中文字体是不可接受的，
所以按“项目实际用到的字符”做子集，通常只有几 KB。
"""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

from ..core import config
from ..core.models import RGB
from .metrics import face
from .registry import registry

BASE_CHARS = " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz.,:;!?%+-—（）【】《》、。，：；！？"


def _cache_path(font_id: str, chars: str) -> Path:
    h = hashlib.md5(chars.encode("utf-8")).hexdigest()[:12]
    return config.SUBSET_CACHE_DIR / f"{font_id}_{h}.font"


def subset_font(font_id: str, chars: str) -> tuple[Path, str] | None:
    """返回 (子集文件路径, mime)。失败返回 None（调用方回退到原字体文件）。"""
    entry = registry.get(font_id)
    if not entry:
        return None
    uniq = "".join(sorted(set(chars + BASE_CHARS)))
    path = _cache_path(font_id, uniq)
    if path.exists() and path.stat().st_size > 0:
        return path, _mime(entry.path)
    try:
        from fontTools import subset as ftsubset
        from fontTools.ttLib import TTFont

        opts = ftsubset.Options()
        opts.name_IDs = ["*"]
        opts.name_legacy = True
        opts.layout_features = []
        opts.notdef_outline = True
        opts.recalc_bounds = True
        opts.drop_tables += ["DSIG"]
        opts.passthrough_tables = True
        opts.flavor = None

        font = TTFont(entry.path, fontNumber=entry.index)
        subsetter = ftsubset.Subsetter(options=opts)
        subsetter.populate(text=uniq)
        subsetter.subset(font)
        tmp = path.with_suffix(".tmp")
        font.save(str(tmp))
        font.close()
        tmp.replace(path)
        return path, _mime(entry.path)
    except Exception:
        return None


def _mime(path: str) -> str:
    p = path.lower()
    if p.endswith(".otf") or p.endswith(".otc"):
        return "font/otf"
    if p.endswith(".ttc"):
        return "font/collection"
    return "font/ttf"


def font_bytes(font_id: str) -> tuple[bytes, str] | None:
    entry = registry.get(font_id)
    if not entry:
        return None
    try:
        return Path(entry.path).read_bytes(), _mime(entry.path)
    except Exception:
        return None


def preview_png(
    font_id: str,
    text: str = "复古中文排版",
    px: int = 34,
    fg: tuple[int, int, int] = (28, 26, 24),
    bg: tuple[int, int, int] = (246, 244, 238),
    max_width: int = 460,
) -> bytes:
    entry = registry.get(font_id)
    if not entry:
        return b""
    chars = [c for c in text if c.strip()] or ["字"]
    chain = [font_id]
    # 缺字用其它字补，预览不出现方框
    for c in chars:
        if not entry.has_char(c):
            for other in registry.cjk_fonts():
                if other.id != font_id and other.has_char(c):
                    chain.append(other.id)
                    break
    from .textlayout import layout_text

    lay = layout_text("".join(chars), chain, px, "h", 0.0, 1.0)
    w = int(max(24, min(max_width, lay.width + 16)))
    h = int(max(px * 1.5, lay.height + 12))
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    for g in lay.glyphs:
        f = face(g.font_id)
        if f is None:
            continue
        try:
            d.text((8 + g.x, 6 + g.y), g.ch, font=f.pillow(int(round(g.size))), fill=fg, anchor="ls")
        except Exception:
            continue
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
