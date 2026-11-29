"""排版与画布数据接口。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..core.models import LayoutRequest, LayoutResult, Project, TextItem
from ..fonts import textlayout
from ..layout import engine
from ..layout.palettes import PRESET_ORDER, PRESETS, preset_list
from ..renderer.image_renderer import chain_of

router = APIRouter(prefix="/api", tags=["layout"])


@router.get("/presets")
def presets():
    return preset_list()


@router.post("/layout/generate", response_model=LayoutResult)
def generate(req: LayoutRequest):
    try:
        return engine.generate(
            req.project,
            preset_key=req.preset,
            seed=req.seed,
            candidates=req.candidates,
            respect_locks=req.respect_locks,
        )
    except Exception as exc:  # pragma: no cover
        raise HTTPException(500, f"排版失败: {exc}") from exc


class RedesignRequest(BaseModel):
    project: Project
    item_id: str
    fields: list[str] | None = None
    seed: int | None = None


@router.post("/layout/redesign")
def redesign(req: RedesignRequest):
    try:
        item = engine.redesign(req.project, req.item_id, req.fields, req.seed)
        return {"item": item.model_dump()}
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, f"局部重设失败: {exc}") from exc


class GeometryRequest(BaseModel):
    item: TextItem


@router.post("/layout/geometry")
def geometry(req: GeometryRequest):
    """返回单个对象的字形几何表（调试与外部集成用）。"""
    lay = textlayout.layout_text(
        req.item.text, chain_of(req.item), req.item.size, req.item.direction, req.item.letter_spacing, req.item.line_spacing
    )
    return {
        "width": lay.width,
        "height": lay.height,
        "lines": lay.lines,
        "missing": list(lay.missing),
        "glyphs": [
            {"ch": g.ch, "font_id": g.font_id, "size": g.size, "x": g.x, "y": g.y, "rot": g.rot}
            for g in lay.glyphs
        ],
    }


class PresetInfo(BaseModel):
    key: str


@router.get("/layout/preset/{key}")
def preset_detail(key: str):
    if key not in PRESETS:
        raise HTTPException(404, "预设不存在")
    p = PRESETS[key]
    return {
        "key": p.key,
        "name": p.name,
        "description": p.description,
        "density": p.density,
        "vertical_prob": p.vertical_prob,
        "max_items": p.max_items,
        "palette": [c.hex() for c in p.palette],
        "order": PRESET_ORDER,
    }
