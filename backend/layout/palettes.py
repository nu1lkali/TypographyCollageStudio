"""复古印刷色板与排版预设。"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..color.convert import rgb_to_cmyk_naive
from ..core.models import BackgroundSpec, CMYK, ColorValue, RGB


def col(r: int, g: int, b: int, name: str = "") -> ColorValue:
    c, m, y, k = rgb_to_cmyk_naive((r, g, b))
    return ColorValue(
        mode="rgb",
        rgb=RGB(r=r, g=g, b=b),
        cmyk=CMYK(c=c * 100, m=m * 100, y=y * 100, k=k * 100),
        name=name or None,
    )


# 复古印刷基础色
RED = col(198, 45, 40, "复古红")
CREAM = col(233, 224, 200, "米白")
GOLD = col(178, 133, 62, "复古金")
DEEP_RED = col(122, 30, 22, "深红")
GRAY = col(108, 103, 95, "暗灰")
OFFWHITE = col(214, 210, 196, "灰白")
INK = col(34, 30, 26, "墨黑")
TEAL = col(38, 92, 88, "墨绿")
OCHRE = col(196, 148, 60, "赭黄")

BASE_PALETTE = [RED, CREAM, GOLD, DEEP_RED, GRAY, OFFWHITE]
DARK_BG = col(18, 16, 14, "旧纸黑")
SOFT_BG = col(26, 23, 20, "灰黑")


# --------------------------------------------------------------------------
# 区域规划
# --------------------------------------------------------------------------
@dataclass
class Zone:
    x: float          # 0-1 相对坐标
    y: float
    w: float
    h: float
    role: str         # main / sub / body / vertical / decor
    weight: float = 1.0


def zones_dense_newspaper() -> list[Zone]:
    return [
        Zone(0.04, 0.05, 0.58, 0.42, "main", 1.0),
        Zone(0.64, 0.05, 0.32, 0.30, "sub", 1.0),
        Zone(0.64, 0.38, 0.32, 0.28, "body", 1.0),
        Zone(0.04, 0.50, 0.34, 0.44, "body", 1.2),
        Zone(0.40, 0.52, 0.22, 0.42, "vertical", 1.0),
        Zone(0.04, 0.05, 0.92, 0.90, "decor", 0.6),
    ]


def zones_big_headline() -> list[Zone]:
    return [
        Zone(0.05, 0.18, 0.90, 0.44, "main", 1.0),
        Zone(0.05, 0.64, 0.42, 0.28, "sub", 1.0),
        Zone(0.52, 0.66, 0.43, 0.26, "body", 0.8),
        Zone(0.88, 0.05, 0.08, 0.88, "vertical", 0.8),
        Zone(0.05, 0.18, 0.90, 0.74, "decor", 0.5),
    ]


def zones_irregular() -> list[Zone]:
    return [
        Zone(0.08, 0.10, 0.52, 0.40, "main", 1.0),
        Zone(0.60, 0.06, 0.34, 0.34, "sub", 1.2),
        Zone(0.06, 0.56, 0.40, 0.38, "body", 1.3),
        Zone(0.52, 0.46, 0.42, 0.46, "body", 1.2),
        Zone(0.04, 0.06, 0.92, 0.88, "decor", 1.0),
    ]


def zones_retro_poster() -> list[Zone]:
    return [
        Zone(0.10, 0.08, 0.72, 0.38, "main", 1.0),
        Zone(0.10, 0.50, 0.46, 0.22, "sub", 1.0),
        Zone(0.10, 0.74, 0.80, 0.18, "body", 1.0),
        Zone(0.84, 0.06, 0.12, 0.86, "vertical", 1.1),
        Zone(0.10, 0.34, 0.72, 0.30, "decor", 0.5),
    ]


def zones_ultra_dense() -> list[Zone]:
    zs = []
    cols, rows = 7, 3
    for r in range(rows):
        for c in range(cols):
            zs.append(Zone(0.02 + c * 0.137, 0.03 + r * 0.32, 0.13, 0.30, "body", 1.0))
    zs.append(Zone(0.02, 0.03, 0.96, 0.28, "main", 1.0))
    zs.append(Zone(0.02, 0.03, 0.96, 0.94, "decor", 0.9))
    return zs


def zones_balanced() -> list[Zone]:
    return [
        Zone(0.12, 0.16, 0.60, 0.34, "main", 1.0),
        Zone(0.12, 0.56, 0.36, 0.16, "sub", 1.0),
        Zone(0.12, 0.76, 0.52, 0.12, "body", 0.9),
        Zone(0.76, 0.18, 0.10, 0.62, "vertical", 1.0),
        Zone(0.12, 0.10, 0.60, 0.70, "decor", 0.4),
    ]


@dataclass
class Preset:
    key: str
    name: str
    description: str
    zones: list[Zone]
    density: float                  # 目标文字覆盖率
    palette: list[ColorValue]
    background: BackgroundSpec
    rotation_choices: list[float]   # 倾斜角度候选（绝对值，符号随机）
    tilt_prob: float                # 出现倾斜的概率
    vertical_prob: float
    overlap_allow: float            # 允许的重叠比例
    margin_ratio: float             # 安全边距占短边比例
    title_zoom: float               # 主标题占主区域高度的目标比例
    min_gap: float                  # 对象最小间距（占字号比例）
    max_items: int
    size_mix: dict[int, tuple[float, float]] = field(default_factory=dict)
    title_categories: list[str] = field(default_factory=lambda: ["song", "hei"])
    body_categories: list[str] = field(default_factory=lambda: ["song", "hei", "kai", "fangsong", "serif", "sans"])
    letter_spacing: float = 0.0


PRESETS: dict[str, Preset] = {
    "dense_newspaper": Preset(
        key="dense_newspaper",
        name="密集报纸风",
        description="大量小字号文字塞满版面，主标题压在左上，像旧报纸头版",
        zones=zones_dense_newspaper(),
        density=0.50,
        palette=[RED, CREAM, GOLD, DEEP_RED, GRAY, OFFWHITE],
        background=BackgroundSpec(color=DARK_BG, grain=0.38, noise=0.30, stains=0.35, scratches=0.18, wear=0.22, vignette=0.32),
        rotation_choices=[0.8, 1.3, 1.9],
        tilt_prob=0.24,
        vertical_prob=0.22,
        overlap_allow=0.10,
        margin_ratio=0.035,
        title_zoom=0.72,
        min_gap=0.06,
        max_items=90,
        size_mix={1: (0.10, 0.22), 2: (0.035, 0.062), 3: (0.016, 0.030), 4: (0.011, 0.018)},
        letter_spacing=0.0,
    ),
    "big_headline": Preset(
        key="big_headline",
        name="大标题冲击风",
        description="一个巨大的主标题占据画面，其余文字退成配角",
        zones=zones_big_headline(),
        density=0.32,
        palette=[RED, CREAM, GOLD, DEEP_RED, OFFWHITE],
        background=BackgroundSpec(color=DARK_BG, grain=0.30, noise=0.22, stains=0.22, scratches=0.10, wear=0.15, vignette=0.40),
        rotation_choices=[0.6, 1.0],
        tilt_prob=0.12,
        vertical_prob=0.30,
        overlap_allow=0.06,
        margin_ratio=0.045,
        title_zoom=0.92,
        min_gap=0.08,
        max_items=26,
        size_mix={1: (0.16, 0.34), 2: (0.040, 0.070), 3: (0.018, 0.032), 4: (0.012, 0.020)},
        letter_spacing=0.0,
    ),
    "irregular_collage": Preset(
        key="irregular_collage",
        name="不规则拼贴风",
        description="斜排、错位、适度压字，块面之间有拼贴挤压感",
        zones=zones_irregular(),
        density=0.46,
        palette=[RED, CREAM, GOLD, DEEP_RED, GRAY, OFFWHITE, OCHRE],
        background=BackgroundSpec(color=SOFT_BG, grain=0.44, noise=0.34, stains=0.46, scratches=0.30, wear=0.30, vignette=0.26),
        rotation_choices=[2.4, 3.6, 5.0, 6.4],
        tilt_prob=0.74,
        vertical_prob=0.28,
        overlap_allow=0.22,
        margin_ratio=0.030,
        title_zoom=0.80,
        min_gap=0.02,
        max_items=60,
        size_mix={1: (0.13, 0.26), 2: (0.040, 0.075), 3: (0.018, 0.034), 4: (0.012, 0.022)},
        letter_spacing=0.0,
    ),
    "retro_poster": Preset(
        key="retro_poster",
        name="复古宣传海报风",
        description="居中主标题 + 右侧竖排，像五六十年代的宣传画",
        zones=zones_retro_poster(),
        density=0.36,
        palette=[RED, CREAM, GOLD, OFFWHITE, DEEP_RED],
        background=BackgroundSpec(color=DARK_BG, grain=0.42, noise=0.28, stains=0.40, scratches=0.22, wear=0.26, vignette=0.34),
        rotation_choices=[0.7, 1.2],
        tilt_prob=0.14,
        vertical_prob=0.42,
        overlap_allow=0.08,
        margin_ratio=0.050,
        title_zoom=0.86,
        min_gap=0.07,
        max_items=34,
        size_mix={1: (0.15, 0.30), 2: (0.042, 0.075), 3: (0.020, 0.034), 4: (0.013, 0.020)},
        letter_spacing=0.02,
    ),
    "ultra_dense": Preset(
        key="ultra_dense",
        name="极度密集文字风",
        description="把画布塞满，文字密度拉满，适合做满版桌垫",
        zones=zones_ultra_dense(),
        density=0.64,
        palette=[RED, CREAM, GOLD, GRAY, OFFWHITE, DEEP_RED],
        background=BackgroundSpec(color=SOFT_BG, grain=0.50, noise=0.38, stains=0.50, scratches=0.28, wear=0.34, vignette=0.22),
        rotation_choices=[0.8, 1.5, 2.2],
        tilt_prob=0.30,
        vertical_prob=0.35,
        overlap_allow=0.16,
        margin_ratio=0.022,
        title_zoom=0.66,
        min_gap=0.03,
        max_items=140,
        size_mix={1: (0.09, 0.18), 2: (0.030, 0.052), 3: (0.013, 0.024), 4: (0.009, 0.015)},
        letter_spacing=0.0,
    ),
    "balanced": Preset(
        key="balanced",
        name="平衡留白风",
        description="克制的字号层级与大量留白，适合做高级感的成品",
        zones=zones_balanced(),
        density=0.20,
        palette=[CREAM, RED, GOLD, OFFWHITE, GRAY],
        background=BackgroundSpec(color=DARK_BG, grain=0.26, noise=0.18, stains=0.20, scratches=0.08, wear=0.12, vignette=0.36),
        rotation_choices=[0.5, 0.9],
        tilt_prob=0.10,
        vertical_prob=0.20,
        overlap_allow=0.02,
        margin_ratio=0.080,
        title_zoom=0.62,
        min_gap=0.14,
        max_items=18,
        size_mix={1: (0.09, 0.17), 2: (0.030, 0.048), 3: (0.016, 0.026), 4: (0.011, 0.017)},
        letter_spacing=0.04,
    ),
}

PRESET_ORDER = ["dense_newspaper", "big_headline", "irregular_collage", "retro_poster", "ultra_dense", "balanced"]


def get_preset(key: str) -> Preset:
    return PRESETS.get(key) or PRESETS["dense_newspaper"]


def preset_list() -> list[dict]:
    return [
        {
            "key": p.key,
            "name": p.name,
            "description": p.description,
            "density": p.density,
            "palette": [c.hex() for c in p.palette],
        }
        for p in (PRESETS[k] for k in PRESET_ORDER)
    ]
