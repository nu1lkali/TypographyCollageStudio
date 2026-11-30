"""渲染新算法的效果图供目视检查。"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import BackgroundSpec, CanvasSpec, ColorValue, Project, RGB, TextItem  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.layout import engine  # noqa: E402
from backend.renderer import image_renderer  # noqa: E402

SAMPLE = [
    "山海之间", "旧书店的午后", "我们终将重逢", "复古电影海报设计", "第三期",
    "城市记忆档案", "一九九七年的夏天", "光的形状", "CITY MEMORY ARCHIVE",
    "在那个没有空调的夏天", "所有关于南方的想象", "胶片质感", "印刷实验", "TYPOGRAPHY",
    "旧日光影", "一个人的电影院", "风从海上来", "关于时间的一次练习", "纸上展览",
    "1987", "南方潮湿", "回声", "视觉档案 No.03", "慢慢来比较快", "窗外的梧桐",
    "一封未寄出的信", "深夜食堂", "时间的褶皱", "拾光", "旧杂志",
]


def build(n, preset):
    bg = BackgroundSpec(color=ColorValue(rgb=RGB(r=18, g=16, b=14)))
    prj = Project(name="preview", preset=preset, seed=20261129, background=bg)
    prj.canvas = CanvasSpec(width_mm=1000, height_mm=400, dpi=150, safe_mm=10)
    for i in range(n):
        tier = 1 if i == 0 else (2 if i < 4 else (4 if i < 8 else 3))
        prj.items.append(TextItem(text=SAMPLE[i % len(SAMPLE)], tier=tier, z=i + 1))
    return prj


def main():
    registry.scan(force=False)
    out = Path("exports")
    out.mkdir(exist_ok=True)
    for preset, n in (("irregular_collage", 30), ("dense_newspaper", 48)):
        prj = build(n, preset)
        res = engine.generate(prj, preset, seed=20261129, candidates=12)
        t = time.time()
        img = image_renderer.thumbnail(res.project, 1600)
        p = out / f"_preview_{preset}.png"
        img.save(p)
        print(f"{preset}: score={res.score} -> {p} {img.size} render={time.time()-t:.1f}s", flush=True)


if __name__ == "__main__":
    main()
