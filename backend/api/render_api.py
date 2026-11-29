"""画布渲染接口：SVG 预览、位图预览、软打样对比。"""
from __future__ import annotations

import io
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from ..color import icc as iccmod
from ..core.models import Project
from ..effects import texture
from ..renderer import image_renderer, svg_renderer

router = APIRouter(prefix="/api/render", tags=["render"])


class SvgRequest(BaseModel):
    project: Project
    background: str = "raster"
    mode: str = "text"
    bg_max: int = 1100


@router.post("/svg")
def svg(req: SvgRequest):
    try:
        out = svg_renderer.render_svg(req.project, mode=req.mode, background=req.background, bg_max=req.bg_max)
        fonts = svg_renderer.used_font_chars(req.project)
        return {"svg": out, "fonts": fonts, "sizes": svg_renderer.item_sizes(req.project)}
    except Exception as exc:
        raise HTTPException(500, f"SVG 生成失败: {exc}") from exc


class PreviewRequest(BaseModel):
    project: Project
    max_px: int = 1800
    soft_proof: bool = False


@router.post("/preview")
def preview(req: PreviewRequest):
    try:
        cs = req.project.canvas
        scale = min(1.0, req.max_px / max(cs.px_w, cs.px_h))
        img = image_renderer.render(req.project, scale=scale)
        if req.soft_proof:
            prof = iccmod.find_profile(req.project.cmyk_profile, "CMYK")
            if prof and Path(prof).exists():
                img = iccmod.soft_proof(img, prof, req.project.intent)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return Response(content=buf.getvalue(), media_type="image/png")
    except Exception as exc:
        raise HTTPException(500, f"预览渲染失败: {exc}") from exc


class BackgroundRequest(BaseModel):
    project: Project
    max_px: int = 1200


@router.post("/background")
def background(req: BackgroundRequest):
    try:
        cs = req.project.canvas
        scale = min(1.0, req.max_px / max(cs.px_w, cs.px_h))
        w = max(8, round(cs.px_w * scale))
        h = max(8, round(cs.px_h * scale))
        img = texture.background_layer(w, h, req.project.background, seed=req.project.seed or 1)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return Response(content=buf.getvalue(), media_type="image/png", headers={"Cache-Control": "max-age=30"})
    except Exception as exc:
        raise HTTPException(500, f"背景生成失败: {exc}") from exc


@router.get("/profiles")
def profiles():
    return [p.to_dict() for p in iccmod.list_profiles(force=True)]


class SoftProofRequest(BaseModel):
    project: Project
    max_px: int = 1200
    profile: str | None = None


@router.post("/softproof")
def softproof(req: SoftProofRequest):
    prof = req.profile or iccmod.find_profile(req.project.cmyk_profile, "CMYK")
    if not prof or not Path(prof).exists():
        raise HTTPException(400, "没有可用的 CMYK ICC 配置文件")
    try:
        cs = req.project.canvas
        scale = min(1.0, req.max_px / max(cs.px_w, cs.px_h))
        img = image_renderer.render(req.project, scale=scale)
        out = iccmod.soft_proof(img, prof, req.project.intent)
        buf = io.BytesIO()
        out.save(buf, format="PNG")
        return Response(content=buf.getvalue(), media_type="image/png")
    except Exception as exc:
        raise HTTPException(500, f"软打样失败: {exc}") from exc
