"""端到端自检：扫描字体 -> 排版 -> 渲染 -> 各格式导出 -> 校验。

用法：
    python scripts/smoke_test.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import CanvasSpec, ExportOptions, Project, TextItem  # noqa: E402
from backend.exporters import export_project  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.layout import engine  # noqa: E402
from backend.projects import store  # noqa: E402
from backend.renderer import image_renderer, svg_renderer  # noqa: E402

SAMPLE = [
    "山海之间",
    "旧书店的午后",
    "我们终将重逢",
    "复古电影海报设计",
    "第 三 期",
    "城市记忆档案",
    "一九九七年的夏天",
    "光的形状",
    "CITY MEMORY ARCHIVE",
    "在那个没有空调的夏天",
    "所有关于南方的想象",
    "胶片质感",
    "印刷实验",
    "TYPOGRAPHY",
    "旧日光影",
    "一个人的电影院",
    "风从海上来",
    "关于时间的一次练习",
    "海报设计研究所",
    "纸上展览",
    "19 87",
    "南 方 潮 湿",
    "回 声",
    "视觉档案 No.03",
]


def main() -> int:
    t0 = time.time()
    print("[1/6] 扫描系统字体 ...")
    registry.scan(force=False)
    cjk = registry.cjk_fonts()
    print(f"      共 {len(registry.all())} 个字体，其中中文 {len(cjk)} 个")
    for e in cjk[:8]:
        print(f"        - {e.display:<22} {e.category:<8} weight={e.weight} cjk={e.cjk_ratio:.2f}")

    print("[2/6] 建立项目 ...")
    prj = store.new_project("示例_复古文字拼贴", 1000, 400, 150, "dense_newspaper")
    prj.canvas = CanvasSpec(width_mm=1000, height_mm=400, dpi=150, bleed_mm=3, safe_mm=10)
    for i, line in enumerate(SAMPLE):
        tier = 1 if i == 0 else (2 if i in (1, 2, 3) else 3)
        prj.items.append(TextItem(text=line, tier=tier, z=i + 1))
    print(f"      画布 {prj.canvas.px_w}×{prj.canvas.px_h} px @ {prj.canvas.dpi}dpi，文字 {len(prj.items)} 条")

    print("[3/6] 智能排版 ...")
    t = time.time()
    res = engine.generate(prj, "dense_newspaper", seed=20261129, candidates=12)
    print(f"      评分 {res.score}，用时 {time.time() - t:.2f}s")
    print(f"      指标 {res.metrics}")
    if res.unplaced:
        print(f"      ! 未放置 {len(res.unplaced)} 条: {res.unplaced[:3]}")
    if res.missing:
        print(f"      ! 缺字 {len(res.missing)} 条: {res.missing[:3]}")
    prj = res.project

    print("[4/6] 渲染预览 ...")
    t = time.time()
    thumb = image_renderer.thumbnail(prj, 1800)
    out_preview = Path("exports/_selfcheck_preview.png")
    out_preview.parent.mkdir(exist_ok=True)
    thumb.save(out_preview)
    print(f"      {out_preview}  {thumb.size}  用时 {time.time() - t:.2f}s")

    svg = svg_renderer.render_svg(prj, background="vector")
    Path("exports/_selfcheck.svg").write_text(svg, encoding="utf-8")
    print(f"      SVG {len(svg) / 1024:.0f} KB，用到字体 {len(svg_renderer.used_font_chars(prj))} 个")

    print("[5/6] 导出各格式 ...")
    for fmt, extra in (
        ("png", dict(include_bleed=True)),
        ("jpg", dict(quality=92)),
        ("tiff", dict(color_mode="cmyk", include_bleed=True)),
        ("pdf", dict(include_bleed=True, crop_marks=True)),
    ):
        opts = ExportOptions(format=fmt, filename=f"selfcheck_{fmt}", **extra)
        t = time.time()
        r = export_project(prj, opts)
        flag = "OK " if not any("失败" in w for w in r.warnings) else "ERR"
        print(f"      [{flag}] {r.filename:<34} {r.width}x{r.height} {r.color_mode} {r.dpi}dpi "
              f"icc={r.icc_embedded} {time.time() - t:.1f}s")
        for w in r.warnings:
            print(f"            · {w}")

    print("[6/6] 项目存取 ...")
    p = store.save(prj, "selfcheck.tcs")
    prj2, warn = store.load(p)
    assert len(prj2.items) == len(prj.items), "对象数量不一致"
    assert [i.text for i in prj2.items] == [i.text for i in prj.items], "文字内容被改动"
    print(f"      已保存 {p.name}，重新读取 {len(prj2.items)} 条文字，字体警告 {len(warn)} 条")

    print(f"\n全部完成，总用时 {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
