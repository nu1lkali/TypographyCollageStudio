"""字体相关接口。"""
from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from ..core import config
from ..fonts import subset as subsetmod
from ..fonts.registry import CATEGORY_LABELS, registry

router = APIRouter(prefix="/api/fonts", tags=["fonts"])


@router.get("")
def list_fonts(
    q: str = "",
    category: str = "",
    cjk_only: bool = False,
    limit: int = 600,
):
    items = registry.search(q=q, category=category, cjk_only=cjk_only, limit=limit)
    return {
        "total": len(registry.all()),
        "cjk_total": len(registry.cjk_fonts()),
        "items": [e.public() for e in items],
    }


@router.get("/categories")
def categories():
    registry.ensure_loaded()
    counts: dict[str, int] = {}
    for e in registry.all():
        counts[e.category] = counts.get(e.category, 0) + 1
    return [{"key": k, "label": v, "count": counts.get(k, 0)} for k, v in CATEGORY_LABELS.items()]


@router.post("/scan")
def scan(force: bool = True):
    entries = registry.scan(force=force)
    return {"ok": True, "count": len(entries), "cjk": len(registry.cjk_fonts()), "error": registry.scan_error}


@router.post("/upload")
async def upload(file: UploadFile = File(...)):
    name = Path(file.filename or "font.ttf").name
    if Path(name).suffix.lower() not in config.FONT_EXTENSIONS:
        raise HTTPException(400, "只支持 ttf / otf / ttc / otc")
    dest = config.USER_FONT_DIR / name
    with open(dest, "wb") as fh:
        shutil.copyfileobj(file.file, fh)
    registry.scan(force=True)
    entry = registry.by_path(str(dest))
    return {"ok": True, "font": entry.public() if entry else None}


@router.get("/{font_id}/preview")
def preview(font_id: str, text: str = "复古中文拼贴", px: int = 34):
    if registry.get(font_id) is None:
        raise HTTPException(404, "字体不存在")
    data = subsetmod.preview_png(font_id, text=text, px=max(10, min(120, px)))
    if not data:
        raise HTTPException(500, "预览生成失败")
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "max-age=600"})


@router.get("/{font_id}/subset")
def subset(font_id: str, chars: str = Query("")):
    if registry.get(font_id) is None:
        raise HTTPException(404, "字体不存在")
    result = subsetmod.subset_font(font_id, chars)
    if result is None:
        entry = registry.get(font_id)
        return FileResponse(entry.path, media_type="font/ttf", filename=Path(entry.path).name)
    path, mime = result
    return FileResponse(str(path), media_type=mime, filename=path.name,
                        headers={"Cache-Control": "max-age=86400"})


@router.get("/{font_id}/file")
def font_file(font_id: str):
    entry = registry.get(font_id)
    if entry is None:
        raise HTTPException(404, "字体不存在")
    return FileResponse(entry.path, media_type="font/ttf", filename=Path(entry.path).name)


class CoverageRequest(BaseModel):
    font_id: str
    text: str


@router.post("/coverage")
def coverage(req: CoverageRequest):
    entry = registry.get(req.font_id)
    if entry is None:
        raise HTTPException(404, "字体不存在")
    missing = registry.missing_chars(entry, req.text)
    return {"missing": missing, "ok": not missing}
