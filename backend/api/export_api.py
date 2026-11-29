"""导出接口。"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..color import icc as iccmod
from ..core import config
from ..core.models import ExportOptions, ExportResult, Project
from ..exporters import export_project, preflight

router = APIRouter(prefix="/api/export", tags=["export"])


@router.get("/profiles")
def profiles():
    return [p.to_dict() for p in iccmod.list_profiles(force=True)]


class PreflightRequest(BaseModel):
    project: Project
    options: ExportOptions


@router.post("/preflight")
def preflight_api(req: PreflightRequest):
    return preflight(req.project, req.options)


class ExportRequest(BaseModel):
    project: Project
    options: ExportOptions


@router.post("", response_model=ExportResult)
def do_export(req: ExportRequest):
    try:
        return export_project(req.project, req.options)
    except Exception as exc:
        raise HTTPException(500, f"导出失败: {exc}") from exc


@router.get("/download/{filename}")
def download(filename: str):
    p = config.EXPORT_DIR / Path(filename).name
    if not p.exists():
        raise HTTPException(404, "文件不存在")
    return FileResponse(str(p), filename=p.name)


@router.get("/list")
def list_exports():
    out = []
    for f in sorted(config.EXPORT_DIR.glob("*"), key=lambda x: -x.stat().st_mtime)[:40]:
        if f.is_file():
            out.append({"filename": f.name, "size": f.stat().st_size, "path": str(f)})
    return out
