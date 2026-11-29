"""复古印刷纹理：纸张颗粒、噪点、污渍、划痕、磨损、暗角。

所有噪声都按“相对字号/画布”的频率生成，天然支持任意分辨率导出，
不存在把小图放大导致颗粒变块的问题。
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ..core.models import BackgroundSpec


def value_noise(h: int, w: int, cell: int, rng: np.random.Generator) -> np.ndarray:
    """低频值噪声：随机网格 + 双线性放大，分辨率无关。"""
    cell = max(2, int(cell))
    gh, gw = max(2, h // cell + 2), max(2, w // cell + 2)
    grid = rng.random((gh, gw)).astype(np.float32)
    img = Image.fromarray((grid * 255).astype(np.uint8), mode="L").resize((w, h), Image.Resampling.BILINEAR)
    return np.asarray(img, dtype=np.float32) / 255.0


def fbm(h: int, w: int, cell: int, rng: np.random.Generator, octaves: int = 3, gain: float = 0.5) -> np.ndarray:
    acc = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    total = 0.0
    c = cell
    for _ in range(octaves):
        acc += value_noise(h, w, c, rng) * amp
        total += amp
        amp *= gain
        c = max(2, c // 2)
    return acc / max(1e-6, total)


def background_layer(w: int, h: int, spec: BackgroundSpec, seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    base = np.array(spec.color.authoritative_rgb(), dtype=np.float32).reshape(1, 1, 3)

    # 低频块面 + 高频颗粒。深色底上乘法噪声几乎看不见，所以这里用「加性」
    # 噪声：直接加减亮度级，黑色背景也能看出纸面的脏和颗粒。
    low = fbm(h, w, max(8, h // 6), rng, octaves=3)
    grain = fbm(h, w, max(2, h // 900), rng, octaves=2)
    fine = np.asarray(
        Image.effect_noise((w, h), 42).filter(ImageFilter.GaussianBlur(0.4)), dtype=np.float32
    ) / 255.0 - 0.5

    delta = (
        (low - 0.5) * 26.0 * spec.noise
        + (grain - 0.5) * 30.0 * spec.grain
        + fine * 13.0 * spec.grain
    )[:, :, None]
    arr = np.clip(base + delta, 0, 255)

    # 暗角
    if spec.vignette > 0:
        yy = np.linspace(-1, 1, h, dtype=np.float32)[:, None]
        xx = np.linspace(-1, 1, w, dtype=np.float32)[None, :]
        r = np.sqrt(xx * xx * 0.55 + yy * yy)
        vig = np.clip(1.0 - (r ** 2.1) * 0.55 * spec.vignette, 0.25, 1.0)
        arr = arr * vig[:, :, None]

    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")

    # 污渍与划痕走绘制通道，边缘更“脏”
    if spec.stains > 0.01 or spec.scratches > 0.01:
        layer = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(layer)
        n_stains = int(6 + 22 * spec.stains)
        for _ in range(n_stains):
            cx, cy = rng.integers(0, w), rng.integers(0, h)
            rx = int(rng.integers(max(6, w // 120), max(12, w // 14)))
            ry = int(rx * rng.uniform(0.5, 1.6))
            v = int(rng.integers(40, 130))
            d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=v)
        for _ in range(int(10 + 60 * spec.scratches)):
            x0, y0 = rng.integers(0, w), rng.integers(0, h)
            ln = int(rng.integers(w // 40, w // 8))
            ang = rng.normal(0, 0.35)
            x1 = int(x0 + math.cos(ang) * ln)
            y1 = int(y0 + math.sin(ang) * ln)
            d.line([x0, y0, x1, y1], fill=int(rng.integers(30, 110)), width=int(rng.integers(1, 4)))
        layer = layer.filter(ImageFilter.GaussianBlur(max(1, w // 900)))
        stain = np.asarray(layer, dtype=np.float32) / 255.0
        arr = np.asarray(img, dtype=np.float32)
        # 深色底上污渍是「比底色略亮的脏痕」，划痕同理；同时压一点点暗部
        lift = 34.0 * max(spec.wear, spec.stains * 0.7)
        arr = arr * (1.0 - stain[:, :, None] * 0.12) + stain[:, :, None] * lift
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")

    return img


def finish_grain(img: Image.Image, amount: float, seed: int) -> Image.Image:
    """最后一道统一颗粒：让底纹和文字处在同一层「纸面」上。"""
    if amount <= 0.01:
        return img
    w, h = img.size
    noise = Image.effect_noise((w, h), 26).convert("L")
    n = (np.asarray(noise, dtype=np.float32) / 255.0 - 0.5)[:, :, None]
    arr = np.asarray(img.convert("RGB"), dtype=np.float32)
    arr = np.clip(arr + n * (9.0 + 5.0 * amount), 0, 255)
    return Image.fromarray(arr.astype(np.uint8), mode="RGB")


def erode_mask(mask: np.ndarray, amount: float, seed: int, cell: int) -> np.ndarray:
    """字体磨损：用多尺度噪声在笔画上打孔。"""
    if amount <= 0.001:
        return mask
    rng = np.random.default_rng(seed)
    h, w = mask.shape
    n1 = fbm(h, w, max(2, cell), rng, octaves=3)
    n2 = fbm(h, w, max(2, cell * 3), rng, octaves=2)
    thr = amount * 0.85
    keep = ((n1 * 0.65 + n2 * 0.35) > thr).astype(np.float32)
    keep = np.clip(1.0 - (1.0 - keep) * min(1.0, amount * 1.6), 0.0, 1.0)
    return mask * keep


def ink_loss(mask: np.ndarray, amount: float, seed: int, cell: int) -> np.ndarray:
    """墨迹缺失：大块缺损，边缘粗糙。"""
    if amount <= 0.001:
        return mask
    rng = np.random.default_rng(seed + 7919)
    h, w = mask.shape
    n = fbm(h, w, max(3, cell * 4), rng, octaves=3)
    keep = np.clip((n - amount * 0.55) / max(1e-3, 1.0 - amount * 0.55), 0.0, 1.0)
    keep = np.clip(keep * 2.4, 0.0, 1.0)
    return mask * keep


def grain_mask(mask: np.ndarray, amount: float, seed: int) -> np.ndarray:
    if amount <= 0.001:
        return mask
    rng = np.random.default_rng(seed + 104729)
    h, w = mask.shape
    noise = rng.random((h, w)).astype(np.float32)
    return np.clip(mask * (1.0 - amount * 0.55) + mask * noise * amount * 1.1, 0.0, 1.0)


def tempered(mask: np.ndarray, spec, seed: int, cell: int) -> np.ndarray:
    """按 spec 依次施加磨损/缺失/颗粒。"""
    out = mask
    if spec.wear > 0.001:
        out = erode_mask(out, spec.wear, seed, cell)
    if spec.ink_loss > 0.001:
        out = ink_loss(out, spec.ink_loss, seed, cell)
    if spec.grain > 0.001:
        out = grain_mask(out, spec.grain, seed)
    return out
