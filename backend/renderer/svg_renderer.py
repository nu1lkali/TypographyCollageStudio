"""SVG 生成：前端画布预览与 SVG 导出共用同一套几何。

每个文字对象输出一个 <g class="tcs-item" data-id>，内部字形使用局部坐标，
外层只负责 translate + rotate —— 这样前端拖动时只改一个 transform，
不需要向后端重新要一遍排版结果。
"""
from __future__ import annotations

import base64
import html
import io
import math

from PIL import Image

from ..core.models import Project, TextItem
from ..fonts.metrics import face
from .image_renderer import chain_of, item_layout


def font_alias(font_id: str) -> str:
    return f"tcs_{font_id}"


def _fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".") or "0"


def _glyph_text(g, alias: str, color: str, opacity: float, stroke: float) -> str:
    if g.ch.strip() == "":
        return ""
    rot = f' transform="rotate(90 {_fmt(g.x)} {_fmt(g.y)})"' if g.rot == 90 else ""
    stroke_attr = ""
    if stroke > 0.001:
        sw = g.size * stroke
        stroke_attr = f' stroke="{color}" stroke-width="{_fmt(sw)}" stroke-linejoin="round"'
    return (
        f'<text x="{_fmt(g.x)}" y="{_fmt(g.y)}" font-family="{alias}" font-size="{_fmt(g.size)}" '
        f'fill="{color}" fill-opacity="{_fmt(opacity)}"{stroke_attr}{rot}>{html.escape(g.ch)}</text>'
    )


def _glyph_path(g, color: str, opacity: float, stroke: float) -> str:
    f = face(g.font_id)
    if f is None or g.ch.strip() == "":
        return ""
    segs = f.outline(g.ch)
    if not segs:
        return ""
    s = g.size / f.upem
    d: list[str] = []
    for seg in segs:
        if seg[0] == "Z":
            d.append("Z")
            continue
        pts = seg[1:]
        conv = []
        for (fx, fy) in pts:
            if g.rot == 90:
                px, py = g.x + fy * s, g.y + fx * s
            else:
                px, py = g.x + fx * s, g.y - fy * s
            conv.append(f"{_fmt(px)} {_fmt(py)}")
        cmd = seg[0]
        d.append(cmd + " " + " ".join(conv))
    stroke_attr = ""
    if stroke > 0.001:
        stroke_attr = f' stroke="{color}" stroke-width="{_fmt(g.size * stroke)}"'
    return f'<path d="{" ".join(d)}" fill="{color}" fill-opacity="{_fmt(opacity)}" fill-rule="nonzero"{stroke_attr}/>'


def _svg_background(project: Project, w: int, h: int, mode: str, bg_max: int) -> str:
    base = project.background.color.authoritative_rgb()
    hexcolor = "#%02X%02X%02X" % base
    if mode == "none":
        return f'<rect width="{w}" height="{h}" fill="{hexcolor}"/>'
    if mode == "raster":
        from ..effects import texture

        max_px = max(240, min(bg_max, max(w, h)))
        bw = max(2, int(w * max_px / max(w, h)))
        bh = max(2, int(h * max_px / max(w, h)))
        img = texture.background_layer(bw, bh, project.background, seed=project.seed or 1)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f'<image x="0" y="0" width="{w}" height="{h}" preserveAspectRatio="none" href="data:image/png;base64,{b64}"/>'
    # vector：纯色底 + 噪点滤镜
    return (
        f'<defs><filter id="tcs-grain"><feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="3" '
        f'seed="{project.seed or 1}" result="n"/><feColorMatrix in="n" type="saturate" values="0"/>'
        f'<feComponentTransfer><feFuncA type="linear" slope="{_fmt(max(0.02, project.background.grain * 0.22))}"/></feComponentTransfer>'
        f"</filter></defs>"
        f'<rect width="{w}" height="{h}" fill="{hexcolor}"/>'
        f'<rect width="{w}" height="{h}" filter="url(#tcs-grain)" opacity="0.55"/>'
    )


def item_transform(item: TextItem, w: float = 0.0, h: float = 0.0) -> str:
    bw = w or item.w
    bh = h or item.h
    return f"translate({_fmt(item.x)} {_fmt(item.y)}) rotate({_fmt(item.rotation)} {_fmt(bw / 2)} {_fmt(bh / 2)})"


def item_sizes(project: Project) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for item in project.items:
        lay = item_layout(item, 1.0)
        out[item.id] = [round(lay.width, 2), round(lay.height, 2)]
    return out


def render_item_svg(item: TextItem, mode: str = "text") -> str:
    if item.hidden or not item.text.strip():
        return ""
    lay = item_layout(item, 1.0)
    if not lay.glyphs:
        return ""
    color = "#%02X%02X%02X" % item.color.authoritative_rgb()
    opacity = max(0.0, min(1.0, item.opacity * item.effects.opacity))
    alias = font_alias(item.font_id)
    stroke = item.effects.stroke
    if mode == "outline":
        body = "".join(_glyph_path(g, color, opacity, stroke) for g in lay.glyphs)
    else:
        body = "".join(_glyph_text(g, alias, color, opacity, stroke) for g in lay.glyphs)
    return (
        f'<g class="tcs-item" data-id="{item.id}" data-tier="{item.tier}" '
        f'transform="{item_transform(item, lay.width, lay.height)}" '
        f'data-w="{_fmt(lay.width)}" data-h="{_fmt(lay.height)}">{body}</g>'
    )


def render_svg(
    project: Project,
    mode: str = "text",
    background: str = "vector",
    bg_max: int = 1200,
    with_bleed: bool = False,
) -> str:
    cs = project.canvas
    w = cs.px_w
    h = cs.px_h
    bleed = round(cs.bleed_px) if with_bleed else 0
    W, H = w + bleed * 2, h + bleed * 2
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'xmlns:xlink="http://www.w3.org/1999/xlink">',
        f'<g transform="translate({bleed} {bleed})">',
        _svg_background(project, w, h, background, bg_max),
    ]
    for item in project.sorted_items():
        parts.append(render_item_svg(item, mode))
    parts.append("</g></svg>")
    return "".join(parts)


def used_font_chars(project: Project) -> dict[str, str]:
    """返回 {font_id: 该项目里用到该字体的所有字符}，用于字体子集化。"""
    out: dict[str, set[str]] = {}
    for item in project.items:
        lay = item_layout(item, 1.0)
        for g in lay.glyphs:
            out.setdefault(g.font_id, set()).add(g.ch)
    return {k: "".join(sorted(v)) for k, v in out.items()}
