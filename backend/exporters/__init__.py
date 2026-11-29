"""导出调度：格式分发、落地、以及导出后的实际校验。"""
from __future__ import annotations

import io
import re
import time
from pathlib import Path

from PIL import Image

from ..color import icc as iccmod
from ..core import config
from ..core.models import ExportOptions, ExportResult, Project
from ..renderer import image_renderer, svg_renderer
from . import pdf_export


def _safe_name(name: str) -> str:
    n = re.sub(r"[\\/:*?\"<>|\s]+", "_", name.strip()) or "poster"
    return n[:40]


def _unique_path(stem: str, ext: str) -> Path:
    base = config.EXPORT_DIR / f"{stem}{ext}"
    if not base.exists():
        return base
    for i in range(1, 999):
        p = config.EXPORT_DIR / f"{stem}_{i}{ext}"
        if not p.exists():
            return p
    return config.EXPORT_DIR / f"{stem}_{int(time.time())}{ext}"


def _verify_image(path: Path) -> dict:
    try:
        with Image.open(path) as im:
            dpi = im.info.get("dpi")
            return {
                "width": im.size[0],
                "height": im.size[1],
                "mode": im.mode,
                "dpi": int(round(dpi[0])) if dpi else 0,
                "icc": bool(im.info.get("icc_profile")),
            }
    except Exception:
        return {"width": 0, "height": 0, "mode": "?", "dpi": 0, "icc": False}


def export_project(project: Project, opts: ExportOptions) -> ExportResult:
    t0 = time.time()
    cs = project.canvas
    dpi = int(opts.dpi or cs.dpi)
    dpi_scale = dpi / float(cs.dpi)
    scale = max(0.02, float(opts.scale) * dpi_scale)
    stem = _safe_name(opts.filename or f"{project.name}")
    warnings: list[str] = []

    if opts.format == "svg":
        path = _unique_path(f"{stem}_svg", ".svg")
        svg = svg_renderer.render_svg(
            project, mode=opts.svg_text_mode, background="vector", with_bleed=opts.include_bleed
        )
        path.write_text(svg, encoding="utf-8")
        if opts.svg_text_mode == "text":
            warnings.append("SVG 保留了文本对象，字体依赖本机已安装的同名字体；如需跨机器完全一致，请用“文字转曲”导出。")
        return ExportResult(
            path=str(path),
            filename=path.name,
            width=cs.px_w,
            height=cs.px_h,
            color_mode="RGB",
            dpi=dpi,
            icc_embedded=False,
            warnings=warnings,
            elapsed_ms=int((time.time() - t0) * 1000),
        )

    if opts.format == "pdf":
        path = _unique_path(f"{stem}_print", ".pdf")
        info = pdf_export.export_pdf(project, opts, path)
        warnings.extend(info.get("warnings", []))
        return ExportResult(
            path=str(path),
            filename=path.name,
            width=info.get("width", cs.px_w),
            height=info.get("height", cs.px_h),
            color_mode=info.get("color_mode", "CMYK"),
            dpi=info.get("dpi", dpi),
            icc_embedded=info.get("icc_embedded", False),
            warnings=warnings,
            elapsed_ms=int((time.time() - t0) * 1000),
        )

    # ---- 位图格式 ----
    cmyk_profile = opts.icc_profile or iccmod.find_profile(project.cmyk_profile, "CMYK")
    want_cmyk = (opts.color_mode or project.color_mode) == "cmyk"

    if opts.format in ("png", "jpg") and want_cmyk:
        warnings.append(f"{opts.format.upper()} 是 RGB 格式，本次按 RGB 输出；CMYK 印刷交付请使用 TIFF 或 PDF。")
        want_cmyk = False

    img = image_renderer.render(
        project, scale=scale, with_bleed=opts.include_bleed, transparent=(opts.transparent and opts.format == "png")
    )

    if opts.soft_proof:
        prof = cmyk_profile
        if prof and Path(prof).exists():
            try:
                img = iccmod.soft_proof(img.convert("RGB"), prof, project.intent)
            except Exception:
                warnings.append("软打样失败，已按原 RGB 输出。")
        else:
            warnings.append("未找到 CMYK ICC，无法软打样。")

    icc_embedded = False
    if opts.format == "png":
        path = _unique_path(f"{stem}", ".png")
        buf = io.BytesIO()
        # 噪点图用 optimize=True 会做多轮尝试，14MP 下要多花二十几秒，这里改为固定压缩级别
        img.save(buf, format="PNG", compress_level=4, dpi=(dpi, dpi))
        path.write_bytes(buf.getvalue())
    elif opts.format == "jpg":
        path = _unique_path(f"{stem}", ".jpg")
        img.convert("RGB").save(path, format="JPEG", quality=int(opts.quality), dpi=(dpi, dpi), optimize=True)
    elif opts.format == "tiff":
        path = _unique_path(f"{stem}_print", ".tiff")
        out = img
        if want_cmyk:
            if cmyk_profile and Path(cmyk_profile).exists():
                try:
                    out = iccmod.to_cmyk(img.convert("RGB"), cmyk_profile, project.intent, project.black_point_compensation)
                    icc_embedded = True
                except Exception:
                    warnings.append("ICC 转换失败，已退化为近似 CMYK 换算，不能作为正式付印文件。")
                    out = img.convert("RGB").convert("CMYK")
            else:
                warnings.append("未找到 CMYK ICC，本 TIFF 使用近似 CMYK 换算，印刷效果无法保证。")
                out = img.convert("RGB").convert("CMYK")
        data = None
        if want_cmyk and cmyk_profile and Path(cmyk_profile).exists():
            try:
                data = Path(cmyk_profile).read_bytes()
            except Exception:
                data = None
        kwargs = dict(format="TIFF", compression="tiff_lzw", dpi=(dpi, dpi))
        if data:
            kwargs["icc_profile"] = data
        out.save(path, **kwargs)
    else:
        raise ValueError(f"不支持的格式: {opts.format}")

    v = _verify_image(path)
    if v["width"] == 0:
        warnings.append("导出文件校验失败，请检查磁盘空间或目标路径权限。")
    if want_cmyk and v["mode"] not in ("CMYK",):
        warnings.append(f"校验提示：文件实际色彩模式为 {v['mode']}，与期望的 CMYK 不一致。")
    if v["dpi"] and abs(v["dpi"] - dpi) > 1:
        warnings.append(f"校验提示：文件实际 DPI 为 {v['dpi']}，与设定 {dpi} 不一致。")

    return ExportResult(
        path=str(path),
        filename=path.name,
        width=v["width"],
        height=v["height"],
        color_mode=v["mode"],
        dpi=v["dpi"] or dpi,
        icc_embedded=v["icc"],
        warnings=warnings,
        elapsed_ms=int((time.time() - t0) * 1000),
    )


def preflight(project: Project, opts: ExportOptions) -> dict:
    """导出前检查：把能提前发现的问题一次说清楚。"""
    cs = project.canvas
    items = []
    for it in project.items:
        if it.hidden or not it.text.strip():
            continue
        miss = it.meta.get("missing") or []
        if miss:
            items.append({"id": it.id, "level": "warn", "message": f"“{it.display_name()}”缺字：{''.join(miss)}"})
    dpi = int(opts.dpi or cs.dpi)
    px_w = round(cs.px_w * dpi / cs.dpi)
    px_h = round(cs.px_h * dpi / cs.dpi)
    if px_w * px_h > 240_000_000:
        items.append({"id": "size", "level": "error", "message": f"输出像素 {px_w}×{px_h} 过大，可能耗尽内存。"})
    want_cmyk = (opts.color_mode or project.color_mode) == "cmyk"
    cmyk_profile = opts.icc_profile or iccmod.find_profile(project.cmyk_profile, "CMYK")
    if want_cmyk and opts.format in ("png", "jpg"):
        items.append({"id": "rgb-only", "level": "warn", "message": f"{opts.format.upper()} 只能是 RGB，无法作为 CMYK 印刷交付。"})
    if want_cmyk and (not cmyk_profile or not Path(cmyk_profile).exists()) and opts.format in ("tiff", "pdf"):
        items.append({"id": "no-icc", "level": "error", "message": "缺少 CMYK ICC 配置文件，输出颜色不可信。"})
    if opts.format == "pdf" and opts.include_bleed and cs.bleed_mm <= 0:
        items.append({"id": "bleed", "level": "warn", "message": "出血为 0，印刷裁切可能出现白边。"})
    return {
        "ok": not any(i["level"] == "error" for i in items),
        "items": items,
        "output_px": [px_w, px_h],
        "dpi": dpi,
        "color_mode": "CMYK" if want_cmyk else "RGB",
        "cmyk_profile": cmyk_profile,
    }
