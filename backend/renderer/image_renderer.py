"""Pillow 高清渲染：所有导出的唯一像素来源。"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from ..core.models import Project, TextItem
from ..effects import texture
from ..fonts import textlayout
from ..fonts.metrics import face

MISREG_COLORS = [(220, 40, 40), (40, 90, 200), (230, 190, 60)]


def chain_of(item: TextItem) -> list[str]:
    return [f for f in dict.fromkeys([item.font_id] + list(item.fallback_ids)) if f]


def item_layout(item: TextItem, scale: float = 1.0) -> textlayout.TextLayout:
    size = item.size * scale
    if size <= 0 or not item.text:
        return textlayout.EMPTY
    # 布局阶段可能因折行把文字排成多列/多行；渲染必须用相同的约束重新布局，
    # 否则会排成单列溢出画布。box_max 存的是画布坐标下的约束，随 scale 缩放。
    box_max = item.meta.get("box_max") if isinstance(item.meta, dict) else None
    max_w = max_h = 0.0
    if box_max and len(box_max) == 2:
        max_w = float(box_max[0]) * scale
        max_h = float(box_max[1]) * scale
    return textlayout.layout_text(
        item.text, chain_of(item), size, item.direction, item.letter_spacing, item.line_spacing,
        max_width=max_w, max_height=max_h,
    )


def _draw_glyphs(draw: ImageDraw.ImageDraw, glyphs, ox: float, oy: float, size, fill, stroke_width: int = 0) -> Image.Image | None:
    """把字形画进一层 L 掩膜。

    旋转字形（竖排里的英文数字、转向标点）先画进一个方块再转 90°，
    方块比字大一圈。以前直接往窄图层上贴，方块被图层边界裁掉，只剩一条残笔；
    所以旋转字形统一贴进一块放大过的临时层，最后再裁回原尺寸。
    """
    rotated: list[tuple[int, int, Image.Image]] = []
    for g in glyphs:
        f = face(g.font_id)
        if f is None:
            continue
        px = max(1, int(round(g.size)))
        try:
            pf = f.pillow(px)
        except Exception:
            continue
        if g.rot == 0:
            draw.text(
                (ox + g.x, oy + g.y), g.ch, font=pf, fill=fill, anchor="ls",
                stroke_width=stroke_width, stroke_fill=fill,
            )
        else:
            s = int(g.size * 1.6) + 16
            tile = Image.new("L", (s, s), 0)
            td = ImageDraw.Draw(tile)
            # 旋转字形按「字形中心」定位，绕中心转 90° 不会偏
            td.text((s / 2.0, s / 2.0), g.ch, font=pf, fill=255, anchor="mm",
                    stroke_width=stroke_width, stroke_fill=255)
            tile = tile.rotate(-90, resample=Image.Resampling.BICUBIC)
            rotated.append((int(round(ox + g.x - s / 2)), int(round(oy + g.y - s / 2)), tile))
    if not rotated:
        return None

    W, H = int(size[0]), int(size[1])
    m = max(t.width for _, _, t in rotated) + 4
    layer = Image.new("L", (W + 2 * m, H + 2 * m), 0)
    for px, py, tile in rotated:
        bx, by = px + m, py + m
        box = (bx, by, bx + tile.width, by + tile.height)
        patch = ImageChops.lighter(layer.crop(box), tile)
        layer.paste(patch, (bx, by))
    return layer.crop((m, m, m + W, m + H))


def _render_item_layer(item: TextItem, scale: float) -> tuple[Image.Image, tuple[int, int]] | None:
    lay = item_layout(item, scale)
    if not lay.glyphs:
        return None
    s = scale
    pad = int(max(8, item.size * s * 0.45))
    lw = int(math.ceil(lay.width + pad * 2))
    lh = int(math.ceil(lay.height + pad * 2))
    if lw <= 0 or lh <= 0:
        return None
    mask = Image.new("L", (lw, lh), 0)
    d = ImageDraw.Draw(mask)
    stroke_px = int(round(item.effects.stroke * item.size * s))
    rot = _draw_glyphs(d, lay.glyphs, pad, pad, mask.size, 255, stroke_px)
    if rot is not None:
        mask = ImageChops.lighter(mask, rot)

    arr = np.asarray(mask, dtype=np.float32) / 255.0
    cell = max(2, int(item.size * s * 0.10))
    arr = texture.tempered(arr, item.effects, seed=abs(hash((item.id, "fx"))) % (2 ** 31), cell=cell)
    mask = Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8), mode="L")

    r, g, b = item.color.authoritative_rgb()
    alpha_base = max(0.0, min(1.0, item.opacity * item.effects.opacity))
    out = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))

    if item.effects.shadow > 0.001:
        off = max(1, int(item.effects.shadow_offset * item.size * s))
        sh = ImageChops.offset(mask, off, off).filter(ImageFilter.GaussianBlur(max(1, off * 0.5)))
        sh_a = sh.point(lambda v: int(v * item.effects.shadow * 0.62))
        shadow = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
        shadow.putalpha(sh_a)
        out = Image.alpha_composite(out, shadow)

    if item.effects.misregistration > 0.001:
        dx = int(max(1, item.effects.misregistration * item.size * s * 0.09))
        tint = MISREG_COLORS[abs(hash(item.id)) % len(MISREG_COLORS)]
        sh = ImageChops.offset(mask, dx, int(dx * 0.35))
        t = Image.new("RGBA", (lw, lh), tint + (0,))
        t.putalpha(sh.point(lambda v: int(v * item.effects.misregistration * 0.55)))
        out = Image.alpha_composite(out, t)

    main = Image.new("RGBA", (lw, lh), (r, g, b, 0))
    main.putalpha(mask.point(lambda v: int(v * alpha_base)))
    out = Image.alpha_composite(out, main)
    return out, (lw, lh)


def render(project: Project, scale: float = 1.0, with_bleed: bool = False, transparent: bool = False) -> Image.Image:
    cs = project.canvas
    w = max(1, round(cs.px_w * scale))
    h = max(1, round(cs.px_h * scale))
    bleed = round(cs.bleed_px * scale) if with_bleed else 0
    W, H = w + bleed * 2, h + bleed * 2

    if transparent:
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    else:
        canvas = Image.new("RGB", (W, H), project.background.color.authoritative_rgb())
        if project.background is not None:
            bg = texture.background_layer(W, H, project.background, seed=project.seed or 1)
            canvas.paste(bg, (0, 0))

    for item in project.sorted_items():
        if item.hidden or not item.text.strip():
            continue
        s = scale
        box_w = max(1, item.w * s)
        box_h = max(1, item.h * s)
        cx = (item.x + item.w / 2.0) * s + bleed
        cy = (item.y + item.h / 2.0) * s + bleed

        plain = item.effects.is_plain() and abs(item.rotation) < 0.01
        if plain:
            lay = item_layout(item, s)
            if not lay.glyphs:
                continue
            mask = Image.new("L", (int(box_w) + 4, int(box_h) + 4), 0)
            d = ImageDraw.Draw(mask)
            _draw_glyphs(d, lay.glyphs, 0, 0, mask.size, 255, 0)
            r, g, b = item.color.authoritative_rgb()
            region = canvas.crop((int(cx - box_w / 2) - 2, int(cy - box_h / 2) - 2,
                                  int(cx - box_w / 2) - 2 + mask.size[0], int(cy - box_h / 2) - 2 + mask.size[1])).convert("RGBA")
            solid = Image.new("RGBA", mask.size, (r, g, b, 0))
            solid.putalpha(mask.point(lambda v: int(v * item.opacity)))
            region.alpha_composite(solid)
            canvas.paste(region.convert(canvas.mode), (int(cx - box_w / 2) - 2, int(cy - box_h / 2) - 2))
            continue

        built = _render_item_layer(item, s)
        if not built:
            continue
        layer, (lw, lh) = built
        if abs(item.rotation) > 0.01:
            layer = layer.rotate(-item.rotation, resample=Image.Resampling.BICUBIC, expand=True)
        px = int(round(cx - layer.size[0] / 2))
        py = int(round(cy - layer.size[1] / 2))
        x0, y0 = max(0, px), max(0, py)
        x1 = min(W, px + layer.size[0])
        y1 = min(H, py + layer.size[1])
        if x1 <= x0 or y1 <= y0:
            continue
        sub = layer.crop((x0 - px, y0 - py, x1 - px, y1 - py))
        region = canvas.crop((x0, y0, x1, y1)).convert("RGBA")
        region.alpha_composite(sub)
        canvas.paste(region.convert(canvas.mode), (x0, y0))

    if not transparent and canvas.mode == "RGB":
        canvas = texture.finish_grain(canvas, project.background.grain or 0.0, seed=(project.seed or 1) + 17)
    return canvas


def thumbnail(project: Project, max_px: int = 1600) -> Image.Image:
    cs = project.canvas
    scale = min(1.0, max_px / max(cs.px_w, cs.px_h))
    return render(project, scale=scale)
