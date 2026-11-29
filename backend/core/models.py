"""项目数据模型：所有排版、渲染、导出都围绕这里的结构展开。"""
from __future__ import annotations

import uuid
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from .config import MM_PER_INCH

Direction = Literal["h", "v"]
ColorMode = Literal["rgb", "cmyk"]
Align = Literal["left", "center", "right"]
Intent = Literal["perceptual", "relative", "absolute", "saturation"]


def new_id(prefix: str = "it") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class RGB(BaseModel):
    r: int = 0
    g: int = 0
    b: int = 0

    def clamped(self) -> "RGB":
        return RGB(r=max(0, min(255, int(self.r))), g=max(0, min(255, int(self.g))), b=max(0, min(255, int(self.b))))

    def tuple(self) -> tuple[int, int, int]:
        c = self.clamped()
        return (c.r, c.g, c.b)


class CMYK(BaseModel):
    c: float = 0.0
    m: float = 0.0
    y: float = 0.0
    k: float = 0.0

    def clamped(self) -> "CMYK":
        f = lambda v: max(0.0, min(100.0, float(v)))
        return CMYK(c=f(self.c), m=f(self.m), y=f(self.y), k=f(self.k))

    def fractions(self) -> tuple[float, float, float, float]:
        c = self.clamped()
        return (c.c / 100.0, c.m / 100.0, c.y / 100.0, c.k / 100.0)


class ColorValue(BaseModel):
    """同时保存 RGB 与 CMYK 原始数值。mode 指明哪一侧是权威值，避免反复转换漂移。"""

    mode: ColorMode = "rgb"
    rgb: RGB = Field(default_factory=RGB)
    cmyk: Optional[CMYK] = None
    name: Optional[str] = None

    def authoritative_rgb(self) -> tuple[int, int, int]:
        from ..color.convert import cmyk_to_rgb_naive

        if self.mode == "cmyk" and self.cmyk is not None:
            return cmyk_to_rgb_naive(self.cmyk)
        return self.rgb.tuple()

    def authoritative_cmyk(self) -> tuple[float, float, float, float]:
        from ..color.convert import rgb_to_cmyk_naive

        if self.mode == "cmyk" and self.cmyk is not None:
            return self.cmyk.fractions()
        return rgb_to_cmyk_naive(self.rgb.tuple())

    def hex(self) -> str:
        r, g, b = self.authoritative_rgb()
        return f"#{r:02X}{g:02X}{b:02X}"


class TextEffects(BaseModel):
    wear: float = 0.0            # 字体磨损 0-1
    grain: float = 0.0           # 印刷颗粒 0-1
    ink_loss: float = 0.0        # 墨迹缺失 0-1
    shadow: float = 0.0          # 阴影强度 0-1
    shadow_offset: float = 0.05  # 阴影偏移（em 比例）
    stroke: float = 0.0          # 描边宽度（em 比例）
    misregistration: float = 0.0 # 错位印刷 0-1
    opacity: float = 1.0

    def is_plain(self) -> bool:
        return (
            self.wear <= 0.001
            and self.grain <= 0.001
            and self.ink_loss <= 0.001
            and self.shadow <= 0.001
            and self.stroke <= 0.001
            and self.misregistration <= 0.001
            and self.opacity >= 0.999
        )


class LockFlags(BaseModel):
    position: bool = False
    font: bool = False
    color: bool = False
    size: bool = False
    rotation: bool = False
    direction: bool = False
    effects: bool = False

    def any_locked(self) -> bool:
        return any(self.model_dump().values())


class FontRef(BaseModel):
    font_id: str = ""
    family: str = ""
    style: str = ""
    path: str = ""
    index: int = 0


class TextItem(BaseModel):
    id: str = Field(default_factory=lambda: new_id("it"))
    name: str = ""
    text: str = ""
    tier: int = 3                      # 1 核心 2 次级 3 普通 4 装饰
    font_id: str = ""
    font_family: str = ""
    fallback_ids: list[str] = Field(default_factory=list)
    size: float = 64.0                 # 画布像素
    color: ColorValue = Field(default_factory=ColorValue)
    direction: Direction = "h"
    rotation: float = 0.0
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    opacity: float = 1.0
    letter_spacing: float = 0.0        # em 比例
    line_spacing: float = 1.0          # 行高倍数
    align: Align = "left"
    effects: TextEffects = Field(default_factory=TextEffects)
    locked: bool = False
    lock_flags: LockFlags = Field(default_factory=LockFlags)
    hidden: bool = False
    auto: bool = True                  # 是否由自动排版生成
    z: int = 0
    meta: dict = Field(default_factory=dict)

    @field_validator("tier")
    @classmethod
    def _tier_range(cls, v: int) -> int:
        return max(1, min(4, int(v)))

    def display_name(self) -> str:
        if self.name:
            return self.name
        t = self.text.strip().replace("\n", " ")
        return (t[:12] + "…") if len(t) > 12 else (t or "空文字")


class CanvasSpec(BaseModel):
    width_mm: float = 1000.0
    height_mm: float = 400.0
    dpi: int = 150
    bleed_mm: float = 3.0
    safe_mm: float = 10.0

    @property
    def px_w(self) -> int:
        return max(1, round(self.width_mm / MM_PER_INCH * self.dpi))

    @property
    def px_h(self) -> int:
        return max(1, round(self.height_mm / MM_PER_INCH * self.dpi))

    @property
    def bleed_px(self) -> float:
        return self.bleed_mm / MM_PER_INCH * self.dpi

    @property
    def safe_px(self) -> float:
        return self.safe_mm / MM_PER_INCH * self.dpi

    def full_px(self, with_bleed: bool = False) -> tuple[int, int]:
        if not with_bleed:
            return (self.px_w, self.px_h)
        b = round(self.bleed_px)
        return (self.px_w + b * 2, self.px_h + b * 2)


class BackgroundSpec(BaseModel):
    color: ColorValue = Field(default_factory=lambda: ColorValue(rgb=RGB(18, 16, 14)))
    grain: float = 0.35
    noise: float = 0.25
    stains: float = 0.30
    scratches: float = 0.15
    wear: float = 0.20
    vignette: float = 0.30


class Project(BaseModel):
    schema_version: int = 1
    id: str = Field(default_factory=lambda: new_id("prj"))
    name: str = "未命名项目"
    canvas: CanvasSpec = Field(default_factory=CanvasSpec)
    color_mode: ColorMode = "rgb"
    rgb_profile: Optional[str] = None
    cmyk_profile: Optional[str] = None
    intent: Intent = "perceptual"
    black_point_compensation: bool = True
    background: BackgroundSpec = Field(default_factory=BackgroundSpec)
    palette: list[ColorValue] = Field(default_factory=list)
    preset: str = "dense_newspaper"
    seed: int = 1
    items: list[TextItem] = Field(default_factory=list)
    generator: dict = Field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""

    def sorted_items(self) -> list[TextItem]:
        return sorted(self.items, key=lambda i: i.z)

    def item_by_id(self, item_id: str) -> Optional[TextItem]:
        for it in self.items:
            if it.id == item_id:
                return it
        return None

    def next_z(self) -> int:
        return (max((i.z for i in self.items), default=0) + 1) if self.items else 1


class LayoutRequest(BaseModel):
    project: Project
    preset: Optional[str] = None
    seed: Optional[int] = None
    candidates: int = 18
    respect_locks: bool = True


class LayoutResult(BaseModel):
    project: Project
    score: float = 0.0
    metrics: dict = Field(default_factory=dict)
    unplaced: list[dict] = Field(default_factory=list)
    missing: list[dict] = Field(default_factory=list)


class ExportOptions(BaseModel):
    format: Literal["png", "jpg", "svg", "tiff", "pdf"] = "png"
    scale: float = 1.0
    dpi: Optional[int] = None
    color_mode: Optional[ColorMode] = None
    include_bleed: bool = False
    crop_marks: bool = False
    transparent: bool = False
    quality: int = 92
    icc_profile: Optional[str] = None
    svg_text_mode: Literal["text", "outline"] = "text"
    pdf_raster: bool = True     # PDF 用整页 CMYK 栅格（与 TIFF 一致）还是矢量文字
    filename: Optional[str] = None
    soft_proof: bool = False


class ExportResult(BaseModel):
    path: str
    filename: str
    width: int
    height: int
    color_mode: str
    dpi: int
    icc_embedded: bool = False
    warnings: list[str] = Field(default_factory=list)
    elapsed_ms: int = 0
