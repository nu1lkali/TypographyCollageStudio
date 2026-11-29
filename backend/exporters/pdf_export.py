"""印刷 PDF 导出：矢量文字轮廓 + CMYK + OutputIntent + 出血裁切线。"""
from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path

from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas

from ..color import icc as iccmod
from ..core.models import Project
from ..fonts.metrics import face
from ..layout.scoring import rotated_aabb
from ..renderer.image_renderer import chain_of, item_layout


def _xmp(project: Project, profile_desc: str) -> str:
    return f"""<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Typography Collage Studio">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about="" xmlns:pdfxid="http://www.npes.org/pdfx/ns/id/" xmlns:dc="http://purl.org/dc/elements/1.1/">
   <pdfxid:GTS_PDFXVersion>PDF/X-4</pdfxid:GTS_PDFXVersion>
   <pdfxid:GTS_PDFXConformance>PDF/X-4</pdfxid:GTS_PDFXConformance>
   <dc:title><rdf:Alt><rdf:li xml:lang="x-default">{project.name}</rdf:li></rdf:Alt></dc:title>
   <dc:description><rdf:Alt><rdf:li xml:lang="x-default">Output intent: {profile_desc}</rdf:li></rdf:Alt></dc:description>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""


def _finalize(path: Path, project: Project, cmyk_profile: str | None, bleed_px: float, px_w: int, px_h: int, k: float) -> bool:
    try:
        import pikepdf
        from pikepdf import Array, Dictionary, Name, String
    except Exception:
        return False
    try:
        with pikepdf.open(str(path), allow_overwriting_input=True) as pdf:
            page = pdf.pages[0]
            b = bleed_px * k
            trim = Array([b, b, b + px_w * k, b + px_h * k])
            page.TrimBox = trim
            page.BleedBox = Array([0, 0, b * 2 + px_w * k, b * 2 + px_h * k])
            page.MediaBox = Array([0, 0, b * 2 + px_w * k, b * 2 + px_h * k])
            desc = "TCS default"
            if cmyk_profile and Path(cmyk_profile).exists():
                data = Path(cmyk_profile).read_bytes()
                stream = pdf.make_stream(data)
                stream.N = 4
                desc = Path(cmyk_profile).stem
                oi = pdf.make_indirect(
                    Dictionary(
                        {
                            "/Type": Name.OutputIntent,
                            "/S": Name("/GTS_PDFX"),
                            "/OutputConditionIdentifier": String(desc),
                            "/OutputCondition": String(desc),
                            "/RegistryName": String("http://www.color.org"),
                            "/Info": String(desc),
                            "/DestOutputProfile": stream,
                        }
                    )
                )
                pdf.Root.OutputIntents = Array([oi])
            meta = pdf.make_stream(_xmp(project, desc).encode("utf-8"))
            meta.Type = Name.Metadata
            meta.Subtype = Name.XML
            pdf.Root.Metadata = meta
            with pdf.open_metadata(set_pikepdf_as_editor=False) as m:
                m["pdfxid:GTS_PDFXVersion"] = "PDF/X-4"
            pdf.save(str(path) + ".tmp", linearize=False)
        os.replace(str(path) + ".tmp", str(path))
        return True
    except Exception:
        try:
            if Path(str(path) + ".tmp").exists():
                Path(str(path) + ".tmp").unlink()
        except Exception:
            pass
        return False


def _draw_raster(c, project: Project, opts, dpi: int, k: float, W_pt: float, H_pt: float, cmyk_profile: str | None, warnings: list[str]) -> None:
    """整页 CMYK 栅格：和 TIFF 完全一致的印刷观感，做旧/磨损/颗粒全部保留。"""
    from ..renderer import image_renderer

    scale = dpi / float(project.canvas.dpi)
    img = image_renderer.render(project, scale=scale, with_bleed=opts.include_bleed)
    out = None
    if cmyk_profile and Path(cmyk_profile).exists():
        try:
            out = iccmod.to_cmyk(img.convert("RGB"), cmyk_profile, project.intent, project.black_point_compensation)
        except Exception:
            warnings.append("ICC 转换失败，PDF 中的图像退化为近似 CMYK 换算。")
            out = None
    if out is None:
        out = img.convert("RGB").convert("CMYK")

    tmp = Path(tempfile.gettempdir()) / f"tcs_pdf_{project.id}.jpg"
    out.save(tmp, format="JPEG", quality=95, dpi=(dpi, dpi))
    c.drawImage(
        ImageReader(str(tmp)), 0, 0, width=W_pt, height=H_pt,
        preserveAspectRatio=False, mask=None,
    )
    try:
        tmp.unlink()
    except Exception:
        pass


def export_pdf(project: Project, opts, path: Path) -> dict:
    cs = project.canvas
    dpi = int(opts.dpi or cs.dpi)
    k = 72.0 / dpi
    px_w, px_h = cs.px_w, cs.px_h
    bleed_px = cs.bleed_px if opts.include_bleed else 0.0
    W_pt = (px_w + bleed_px * 2) * k
    H_pt = (px_h + bleed_px * 2) * k
    warnings: list[str] = []

    cmyk_profile = opts.icc_profile or iccmod.find_profile(project.cmyk_profile, "CMYK")
    if not cmyk_profile or not Path(cmyk_profile).exists():
        warnings.append("未找到 CMYK ICC 配置文件，PDF 中的颜色只能按默认假设处理，不能作为正式付印依据。")

    c = rl_canvas.Canvas(str(path), pagesize=(W_pt, H_pt))
    c.setPageCompression(1)
    c.setTitle(project.name)
    c.setAuthor("Typography Collage Studio")

    eff_items = 0
    if getattr(opts, "pdf_raster", True):
        # 默认：整页 CMYK 栅格，做旧/磨损/颗粒与 TIFF 完全一致
        _draw_raster(c, project, opts, dpi, k, W_pt, H_pt, cmyk_profile, warnings)
    else:
        # 背景走位图（纸张颗粒必须是像素级的）
        from ..effects import texture

        bg = texture.background_layer(px_w, px_h, project.background, seed=project.seed or 1)
        tmp = Path(tempfile.gettempdir()) / f"tcs_bg_{project.id}.jpg"
        bg.save(tmp, format="JPEG", quality=95, dpi=(dpi, dpi))
        c.drawImage(
            ImageReader(str(tmp)), bleed_px * k, bleed_px * k, width=px_w * k, height=px_h * k,
            preserveAspectRatio=False, mask=None,
        )
        try:
            tmp.unlink()
        except Exception:
            pass

        def to_pt(lx: float, ly: float) -> tuple[float, float]:
            return ((lx + bleed_px) * k, H_pt - (ly + bleed_px) * k)

        for item in project.sorted_items():
            if item.hidden or not item.text.strip():
                continue
            lay = item_layout(item, 1.0)
            if not lay.glyphs:
                continue
            cr, cm, cy_, ck = item.color.authoritative_cmyk()
            c.setFillColorCMYK(cr, cm, cy_, ck, alpha=max(0.0, min(1.0, item.opacity)))
            if not item.effects.is_plain():
                eff_items += 1
            w2, h2 = item.w / 2.0, item.h / 2.0
            import math

            rad = math.radians(item.rotation)
            cos_a, sin_a = math.cos(rad), math.sin(rad)
            for g in lay.glyphs:
                f = face(g.font_id)
                if f is None or not g.ch.strip():
                    continue
                segs = f.outline(g.ch)
                if not segs:
                    continue
                s = g.size / f.upem
                stroke_w = g.size * item.effects.stroke
                p = c.beginPath()
                for seg in segs:
                    if seg[0] == "Z":
                        p.close()
                        continue
                    pts = []
                    for (fx, fy) in seg[1:]:
                        if g.rot == 90:
                            lx, ly = g.x + fy * s, g.y + fx * s
                        else:
                            lx, ly = g.x + fx * s, g.y - fy * s
                        dx, dy = lx - w2, ly - h2
                        rx = w2 + dx * cos_a - dy * sin_a + item.x
                        ry = h2 + dx * sin_a + dy * cos_a + item.y
                        pts.append(to_pt(rx, ry))
                    if seg[0] == "M":
                        p.moveTo(*pts[0])
                    elif seg[0] == "L":
                        p.lineTo(*pts[0])
                    else:
                        p.curveTo(pts[0][0], pts[0][1], pts[1][0], pts[1][1], pts[2][0], pts[2][1])
                if stroke_w > 0:
                    c.setStrokeColorCMYK(cr, cm, cy_, ck, alpha=max(0.0, min(1.0, item.opacity)))
                    c.setLineWidth(stroke_w * k)
                    c.drawPath(p, stroke=1, fill=1)
                else:
                    c.drawPath(p, stroke=0, fill=1)

    if opts.crop_marks:
        c.setStrokeColorCMYK(0, 0, 0, 1)
        c.setLineWidth(0.25)
        b = bleed_px * k
        mark = 12
        gap = 3
        for x0, y0, dx, dy in (
            (b, b, -1, 1),
            (W_pt - b, b, 1, 1),
            (b, H_pt - b, -1, -1),
            (W_pt - b, H_pt - b, 1, -1),
        ):
            c.line(x0 + dx * gap, y0, x0 + dx * (gap + mark), y0)
            c.line(x0, y0 + dy * gap, x0, y0 + dy * (gap + mark))

    c.showPage()
    c.save()

    if eff_items:
        warnings.append(f"有 {eff_items} 个文字对象带做旧/磨损/颗粒特效，PDF 中文字为矢量轮廓，未包含这些像素级效果。需要完全一致的印刷效果请导出 CMYK TIFF。")

    ok = _finalize(path, project, cmyk_profile, bleed_px, px_w, px_h, k)
    if not ok:
        warnings.append("未能写入 PDF/X 元数据与 OutputIntent（pikepdf 不可用或写入失败），该 PDF 仅作普通 PDF 使用。")

    return {
        "warnings": warnings,
        "width": px_w,
        "height": px_h,
        "color_mode": "CMYK",
        "dpi": dpi,
        "icc_embedded": ok and bool(cmyk_profile),
    }
