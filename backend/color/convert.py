"""基础色彩换算。

注意：这里的 RGB/CMYK 换算是“无 ICC 的近似算法”，只用于界面显示与数值编辑。
真正用于印刷输出的转换必须走 color.icc 里的 ImageCms 流程。
"""
from __future__ import annotations

from ..core.models import CMYK, RGB


def rgb_to_cmyk_naive(rgb: tuple[int, int, int]) -> tuple[float, float, float, float]:
    r, g, b = (max(0, min(255, v)) / 255.0 for v in rgb)
    k = 1.0 - max(r, g, b)
    if k >= 0.999:
        return (0.0, 0.0, 0.0, 1.0)
    c = (1.0 - r - k) / (1.0 - k)
    m = (1.0 - g - k) / (1.0 - k)
    y = (1.0 - b - k) / (1.0 - k)
    return (round(c, 5), round(m, 5), round(y, 5), round(k, 5))


def cmyk_to_rgb_naive(cmyk: CMYK | tuple[float, float, float, float]) -> tuple[int, int, int]:
    if isinstance(cmyk, CMYK):
        c, m, y, k = cmyk.fractions()
    else:
        c, m, y, k = cmyk
    r = (1.0 - c) * (1.0 - k)
    g = (1.0 - m) * (1.0 - k)
    b = (1.0 - y) * (1.0 - k)
    return (round(r * 255), round(g * 255), round(b * 255))


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    v = value.strip().lstrip("#")
    if len(v) == 3:
        v = "".join(ch * 2 for ch in v)
    if len(v) != 6:
        raise ValueError(f"非法 HEX 颜色: {value}")
    return (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16))


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, int(v))) for v in rgb))


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    def ch(v: float) -> float:
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (ch(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = relative_luminance(a), relative_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)
