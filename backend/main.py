"""Typography Collage Studio 本地服务入口。"""
from __future__ import annotations

import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import export_api, fonts_api, layout_api, projects_api, render_api
from .core import config
from .fonts.registry import registry

app = FastAPI(title="Typography Collage Studio", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(fonts_api.router)
app.include_router(layout_api.router)
app.include_router(render_api.router)
app.include_router(projects_api.router)
app.include_router(export_api.router)

_scan_state = {"running": False, "done": False, "started": 0.0, "count": 0}


def _warm_up() -> None:
    _scan_state["running"] = True
    _scan_state["started"] = time.time()
    try:
        registry.scan(force=False)
        _scan_state["count"] = len(registry.all())
    finally:
        _scan_state["running"] = False
        _scan_state["done"] = True


@app.on_event("startup")
def _startup() -> None:
    threading.Thread(target=_warm_up, daemon=True).start()


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "fonts": len(registry.all()) if registry.loaded else 0,
        "cjk_fonts": len(registry.cjk_fonts()) if registry.loaded else 0,
        "scan": dict(_scan_state),
        "version": app.version,
    }


@app.get("/api/meta")
def meta():
    return {
        "presets_dir": str(config.ASSET_DIR / "presets"),
        "exports_dir": str(config.EXPORT_DIR),
        "projects_dir": str(config.PROJECT_DIR),
        "icc_dir": str(config.DATA_DIR / "icc"),
        "canvas_default": {"width_mm": 1000, "height_mm": 400, "dpi": 150},
        "size_presets": [
            {"label": "90 × 40 cm", "w": 900, "h": 400},
            {"label": "100 × 40 cm", "w": 1000, "h": 400},
            {"label": "100 × 45 cm", "w": 1000, "h": 450},
            {"label": "120 × 50 cm", "w": 1200, "h": 500},
            {"label": "A3 (42 × 29.7 cm)", "w": 420, "h": 297},
        ],
        "shortcuts": {
            "undo": "Ctrl+Z",
            "redo": "Ctrl+Y",
            "copy": "Ctrl+C",
            "paste": "Ctrl+V",
            "duplicate": "Ctrl+D",
            "delete": "Delete",
            "selectAll": "Ctrl+A",
            "escape": "Esc",
            "pan": "Space",
        },
    }


web = config.STATIC_DIR
if (web / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=str(web / "assets")), name="assets")

    @app.get("/")
    def index():
        return FileResponse(str(web / "index.html"))

    @app.get("/{path:path}")
    def spa(path: str):
        target = web / path
        if target.is_file():
            return FileResponse(str(target))
        if (web / "index.html").exists():
            return FileResponse(str(web / "index.html"))
        return JSONResponse({"detail": "frontend not built"}, status_code=404)


def run() -> None:
    print("=" * 56)
    print("  Typography Collage Studio")
    print(f"  http://{config.HOST}:{config.PORT}")
    print("=" * 56)
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="info")


if __name__ == "__main__":
    run()
