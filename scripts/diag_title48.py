"""复现 render_preview 的 48 条 case，看主标题是否顶边。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import BackgroundSpec, CanvasSpec, ColorValue, Project, RGB, TextItem  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.layout import engine  # noqa: E402
from backend.layout.packing import footprint  # noqa: E402
from backend.layout.palettes import get_preset  # noqa: E402

SAMPLE = ["山海之间", "旧书店的午后", "我们终将重逢", "复古电影海报设计", "第三期",
          "城市记忆档案", "一九九七年的夏天", "光的形状", "CITY MEMORY ARCHIVE",
          "在那个没有空调的夏天", "所有关于南方的想象", "胶片质感", "印刷实验", "TYPOGRAPHY",
          "旧日光影", "一个人的电影院", "风从海上来", "关于时间的一次练习", "纸上展览",
          "1987", "南方潮湿", "回声", "视觉档案 No.03", "慢慢来比较快", "窗外的梧桐",
          "一封未寄出的信", "深夜食堂", "时间的褶皱", "拾光", "旧杂志"]

def main():
    registry.scan(force=False)
    bg = BackgroundSpec(color=ColorValue(rgb=RGB(r=18, g=16, b=14)))
    prj = Project(name="p", preset="dense_newspaper", seed=20261129, background=bg)
    prj.canvas = CanvasSpec(width_mm=1000, height_mm=400, dpi=150, safe_mm=10)
    for i in range(48):
        tier = 1 if i == 0 else (2 if i < 4 else (4 if i < 8 else 3))
        prj.items.append(TextItem(text=SAMPLE[i % len(SAMPLE)], tier=tier, z=i+1))
    res = engine.generate(prj, "dense_newspaper", seed=20261129, candidates=12)
    ch = prj.canvas.px_h
    cw = prj.canvas.px_w
    preset = get_preset("dense_newspaper")
    print(f"canvas {cw}x{ch} safe={ch*preset.margin_ratio:.0f}")
    for it in sorted(res.project.items, key=lambda x: -x.size)[:5]:
        fw, fh = footprint(it, preset)
        print(f"{it.display_name()[:10]:<12} tier={it.tier} dir={it.direction} size={it.size:.0f} "
              f"w={it.w:.0f} h={it.h:.0f} h/ch={it.h/ch:.2f} y={it.y:.0f} bottom={(it.y+it.h):.0f} "
              f"pad={fh-it.h:.0f}", flush=True)

if __name__ == "__main__":
    main()
