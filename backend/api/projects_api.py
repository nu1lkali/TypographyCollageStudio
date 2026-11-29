"""项目文件接口。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Literal

from ..core.models import Project
from ..projects import store

router = APIRouter(prefix="/api/projects", tags=["projects"])


class NewProjectRequest(BaseModel):
    name: str = "未命名项目"
    width_mm: float = 1000
    height_mm: float = 400
    dpi: int = 150
    preset: str = "dense_newspaper"
    color_mode: Literal["rgb", "cmyk"] = "rgb"
    bleed_mm: float = 3.0
    safe_mm: float = 10.0


@router.post("/new")
def new(req: NewProjectRequest):
    prj = store.new_project(
        req.name,
        req.width_mm,
        req.height_mm,
        req.dpi,
        req.preset,
        req.color_mode,
        req.bleed_mm,
        req.safe_mm,
    )
    return prj.model_dump()


@router.get("")
def list_all():
    return store.list_projects()


class SaveRequest(BaseModel):
    project: Project
    filename: str | None = None


@router.post("/save")
def save(req: SaveRequest):
    try:
        path = store.save(req.project, req.filename)
        return {"ok": True, "path": str(path), "filename": path.name}
    except Exception as exc:
        raise HTTPException(500, f"保存失败: {exc}") from exc


class OpenRequest(BaseModel):
    filename: str | None = None
    path: str | None = None


@router.post("/open")
def open_project(req: OpenRequest):
    try:
        target = req.path or req.filename
        if not target:
            raise HTTPException(400, "缺少文件名")
        project, warnings = store.load(target)
        return {"project": project.model_dump(), "warnings": warnings}
    except HTTPException:
        raise
    except FileNotFoundError as exc:
        raise HTTPException(404, f"项目不存在: {exc}") from exc
    except Exception as exc:
        raise HTTPException(500, f"打开失败: {exc}") from exc


class AutosaveRequest(BaseModel):
    project: Project


@router.post("/autosave")
def autosave(req: AutosaveRequest):
    store.autosave(req.project)
    return {"ok": True}


@router.get("/autosave")
def get_autosave():
    prj = store.load_autosave()
    if prj is None:
        raise HTTPException(404, "没有自动保存")
    return prj.model_dump()


@router.get("/{project_id}/history")
def history(project_id: str):
    return store.history(project_id)


class HistoryLoadRequest(BaseModel):
    project_id: str
    file: str


@router.post("/history/load")
def load_history(req: HistoryLoadRequest):
    try:
        prj = store.load_history(req.project_id, req.file)
        return prj.model_dump()
    except Exception as exc:
        raise HTTPException(500, f"读取历史失败: {exc}") from exc


@router.delete("/{filename}")
def delete(filename: str):
    return {"ok": store.delete_project(filename)}
