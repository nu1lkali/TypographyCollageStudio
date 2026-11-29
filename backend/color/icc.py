"""ICC 色彩管理：配置发现、软打样、印刷转换。

链路约定（重要）：
  屏幕值 = RGB(sRGB ICC)
  印刷值 = CMYK(目标印刷 ICC)
  转换一律 ImageCms.profileToProfile，不做自定义近似。
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PIL import Image, ImageCms

from ..core import config

INTENT_MAP = {
    "perceptual": ImageCms.Intent.PERCEPTUAL,
    "relative": ImageCms.Intent.RELATIVE_COLORIMETRIC,
    "absolute": ImageCms.Intent.ABSOLUTE_COLORIMETRIC,
    "saturation": ImageCms.Intent.SATURATION,
}


@dataclass
class ProfileInfo:
    path: str
    name: str
    space: str          # "RGB" / "CMYK" / "GRAY" / ...
    description: str
    builtin: bool = False

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "name": self.name,
            "space": self.space,
            "description": self.description,
            "builtin": self.builtin,
        }


_profile_cache: dict[str, ImageCms.ImageCmsProfile] = {}
_scan_cache: Optional[list[ProfileInfo]] = None


def _read_info(path: Path) -> Optional[ProfileInfo]:
    try:
        prof = ImageCms.getOpenProfile(str(path))
        desc = (ImageCms.getProfileDescription(prof) or path.stem).strip()
        space = ImageCms.getProfileInfo(prof).split("\n")[0]
        # getProfileInfo 首行不是模式，用 XProfile 的方式不可靠，这里用尝试建变换的方式推断
        try:
            ImageCms.buildTransformFromOpenProfiles(prof, prof, "CMYK", "CMYK")
            mode = "CMYK"
        except Exception:
            try:
                ImageCms.buildTransformFromOpenProfiles(prof, prof, "RGB", "RGB")
                mode = "RGB"
            except Exception:
                try:
                    ImageCms.buildTransformFromOpenProfiles(prof, prof, "L", "L")
                    mode = "GRAY"
                except Exception:
                    mode = "UNKNOWN"
        return ProfileInfo(path=str(path), name=path.name, space=mode, description=desc)
    except Exception:
        return None


def list_profiles(force: bool = False) -> list[ProfileInfo]:
    global _scan_cache
    if _scan_cache is not None and not force:
        return _scan_cache
    out: list[ProfileInfo] = []
    seen: set[str] = set()
    for d in config.ICC_SEARCH_DIRS:
        if not d.exists():
            continue
        for p in sorted(d.glob("*")):
            if p.suffix.lower() not in {".icc", ".icm"}:
                continue
            key = p.name.lower()
            if key in seen:
                continue
            info = _read_info(p)
            if info and info.space in {"RGB", "CMYK"}:
                seen.add(key)
                out.append(info)
    _scan_cache = out
    return out


def find_profile(name_or_path: str | None, space: str) -> Optional[str]:
    """按路径或文件名查找指定色彩空间的 ICC，返回绝对路径。"""
    if not name_or_path:
        candidates = [p for p in list_profiles() if p.space == space]
        return candidates[0].path if candidates else None
    p = Path(name_or_path)
    if p.exists():
        return str(p)
    for info in list_profiles():
        if info.name.lower() == name_or_path.lower() or info.description == name_or_path:
            if info.space == space:
                return info.path
    candidates = [i for i in list_profiles() if i.space == space]
    return candidates[0].path if candidates else None


def open_profile(path: str) -> ImageCms.ImageCmsProfile:
    key = str(path)
    if key not in _profile_cache:
        _profile_cache[key] = ImageCms.getOpenProfile(key)
    return _profile_cache[key]


def srgb_profile() -> ImageCms.ImageCmsProfile:
    return ImageCms.createProfile("sRGB")


def _intent(name: str):
    return INTENT_MAP.get(name, ImageCms.Intent.PERCEPTUAL)


def _bpc_flags(bpc: bool) -> int:
    """Pillow 不同版本对黑点补偿的入口不一样，这里做兼容。"""
    if not bpc:
        return 0
    for getter in (
        lambda: ImageCms.Flags.BLACKPOINTCOMPENSATION,
        lambda: ImageCms.FLAGS["BLACKPOINTCOMPENSATION"],
        lambda: 0x2000,
    ):
        try:
            return int(getter())
        except Exception:
            continue
    return 0


def convert(img: Image.Image, src_prof, dst_prof, out_mode: str, intent: str = "perceptual", bpc: bool = True) -> Image.Image:
    """统一的 ICC 转换入口：buildTransform + applyTransform，兼容 Pillow 13。"""
    tr = ImageCms.buildTransform(
        src_prof, dst_prof, img.mode, out_mode, renderingIntent=_intent(intent), flags=_bpc_flags(bpc)
    )
    return ImageCms.applyTransform(img, tr)


def has_cmyk_profile(path: str | None) -> bool:
    return bool(path) and Path(path).exists()


def to_cmyk(img: Image.Image, cmyk_profile_path: str, intent: str = "perceptual", bpc: bool = True) -> Image.Image:
    """RGB 图像转为真实 CMYK 图像（带 ICC 变换）。"""
    if img.mode != "RGB":
        img = img.convert("RGB")
    return convert(img, srgb_profile(), open_profile(cmyk_profile_path), "CMYK", intent, bpc)


def soft_proof(img: Image.Image, cmyk_profile_path: str, intent: str = "perceptual") -> Image.Image:
    """屏幕软打样：sRGB -> CMYK(目标) -> sRGB(显示)。不修改原始数据。"""
    if img.mode != "RGB":
        img = img.convert("RGB")
    cmyk_prof = open_profile(cmyk_profile_path)
    proof = convert(img, srgb_profile(), cmyk_prof, "CMYK", intent, True)
    return convert(proof, cmyk_prof, srgb_profile(), "RGB", intent, True)


def profile_bytes(path: str) -> bytes:
    return Path(path).read_bytes()


def icc_from_image(img: Image.Image) -> bytes | None:
    icc = img.info.get("icc_profile")
    return icc if icc else None


def embed_icc(img: Image.Image, path: str) -> Image.Image:
    data = profile_bytes(path)
    buf = io.BytesIO()
    fmt = "TIFF" if img.mode == "CMYK" else "PNG"
    img.save(buf, format=fmt, icc_profile=data)
    buf.seek(0)
    out = Image.open(buf)
    out.load()
    out.info["icc_profile"] = data
    return out


def gamut_check(rgb_values: list[tuple[int, int, int]], cmyk_profile_path: str, intent: str = "perceptual") -> list[bool]:
    """粗略色域检查：把颜色送进 CMYK 再转回，若偏差过大则视为超出色域。"""
    if not rgb_values:
        return []
    src = srgb_profile()
    dst = open_profile(cmyk_profile_path)
    flags: list[bool] = []
    for rgb in rgb_values:
        tile = Image.new("RGB", (1, 1), rgb)
        try:
            cmyk = convert(tile, src, dst, "CMYK", intent, True)
            back = convert(cmyk, dst, src, "RGB", intent, True)
            dr, dg, db = (abs(a - b) for a, b in zip(rgb, back.getpixel((0, 0))))
            flags.append(max(dr, dg, db) > 12)
        except Exception:
            flags.append(False)
    return flags
