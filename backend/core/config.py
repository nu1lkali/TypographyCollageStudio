"""全局路径与运行配置。"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = BASE_DIR / "backend"
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"
USER_FONT_DIR = DATA_DIR / "fonts"
PROJECT_DIR = BASE_DIR / "projects"
EXPORT_DIR = BASE_DIR / "exports"
ASSET_DIR = BASE_DIR / "assets"
STATIC_DIR = BASE_DIR / "web"

for _d in (DATA_DIR, CACHE_DIR, USER_FONT_DIR, PROJECT_DIR, EXPORT_DIR, ASSET_DIR):
    _d.mkdir(parents=True, exist_ok=True)

FONT_CACHE_FILE = CACHE_DIR / "fonts.json"
SUBSET_CACHE_DIR = CACHE_DIR / "subsets"
PREVIEW_CACHE_DIR = CACHE_DIR / "previews"
for _d in (SUBSET_CACHE_DIR, PREVIEW_CACHE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

MM_PER_INCH = 25.4

HOST = os.environ.get("TCS_HOST", "127.0.0.1")
PORT = int(os.environ.get("TCS_PORT", "8765"))

# 字体扫描目录（Windows 优先，其他平台做兼容回退）
def system_font_dirs() -> list[Path]:
    dirs: list[Path] = []
    if os.name == "nt":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        dirs.append(Path(windir) / "Fonts")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    else:
        home = Path.home()
        dirs.extend(
            [
                Path("/usr/share/fonts"),
                Path("/usr/local/share/fonts"),
                home / ".fonts",
                home / ".local" / "share" / "fonts",
                Path("/System/Library/Fonts"),
                Path("/Library/Fonts"),
            ]
        )
    dirs.append(USER_FONT_DIR)
    return [d for d in dirs if d.exists()]


ICC_SEARCH_DIRS = [
    DATA_DIR / "icc",
    Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "spool" / "drivers" / "color",
    Path("/usr/share/color/icc"),
    Path("/Library/ColorSync/Profiles"),
    Path.home() / "Library" / "ColorSync" / "Profiles",
]

FONT_EXTENSIONS = {".ttf", ".otf", ".ttc", ".otc"}
