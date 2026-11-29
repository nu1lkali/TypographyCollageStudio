"""检验导出的印刷文件：PDF 的页面盒、OutputIntent、图像色彩空间，TIFF 的模式与 ICC。

用法：python scripts/verify_print.py [项目文件]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import ExportOptions  # noqa: E402
from backend.exporters import export_project  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.projects import store  # noqa: E402


def inspect_pdf(path: Path) -> list[str]:
    import pikepdf

    out: list[str] = []
    with pikepdf.open(path) as pdf:
        page = pdf.pages[0]
        out.append(f"  MediaBox={[round(float(v), 1) for v in page.MediaBox]}")
        if "/TrimBox" in page:
            out.append(f"  TrimBox={[round(float(v), 1) for v in page.TrimBox]}")
        else:
            out.append("  TrimBox=missing")
        oi = pdf.Root.get("/OutputIntents")
        if oi:
            desc = oi[0].get("/OutputConditionIdentifier")
            out.append(f"  OutputIntent={desc} icc_bytes={len(bytes(oi[0].DestOutputProfile.read_bytes()))}")
        else:
            out.append("  OutputIntent=missing")
        spaces = set()
        for name, xobj in (page.Resources.get("/XObject", {}) or {}).items():
            try:
                cs = xobj.get("/ColorSpace")
                if cs is not None:
                    spaces.add(str(cs))
            except Exception:
                continue
        out.append(f"  image_colorspaces={sorted(spaces) or 'none'}")
        out.append(f"  xmp={'yes' if '/Metadata' in pdf.Root else 'no'}")
    return out


def main() -> int:
    registry.scan(force=False)
    src = sys.argv[1] if len(sys.argv) > 1 else None
    prj = store.load(src) if src else store.load_autosave()
    if isinstance(prj, tuple):
        prj = prj[0]
    if prj is None:
        print("没有可用的项目，先跑一次 scripts/dev_seed.py")
        return 1
    prj.color_mode = "cmyk"

    for label, opts in (
        ("pdf 栅格", ExportOptions(format="pdf", dpi=150, color_mode="cmyk", include_bleed=True, crop_marks=True, pdf_raster=True)),
        ("pdf 矢量", ExportOptions(format="pdf", dpi=150, color_mode="cmyk", include_bleed=True, crop_marks=True, pdf_raster=False)),
        ("tiff", ExportOptions(format="tiff", dpi=150, color_mode="cmyk", include_bleed=True)),
    ):
        r = export_project(prj, opts)
        p = Path(r.path)
        print(f"[{label}] {p.name} {r.width}x{r.height} {r.color_mode} {r.dpi}dpi icc={r.icc_embedded} {r.elapsed_ms}ms")
        for w in r.warnings:
            print("   ·", w)
        if p.suffix.lower() == ".pdf":
            for line in inspect_pdf(p):
                print(line)
        else:
            from PIL import Image

            with Image.open(p) as im:
                print(f"  mode={im.mode} size={im.size} dpi={im.info.get('dpi')} icc={bool(im.info.get('icc_profile'))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
