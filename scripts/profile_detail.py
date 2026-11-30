"""细看单次候选：字号、框面积、装箱放下多少。"""
from __future__ import annotations

import math
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import BackgroundSpec, CanvasSpec, ColorValue, Project, RGB, TextItem  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.layout import engine, packing  # noqa: E402
from backend.layout.palettes import get_preset  # noqa: E402

WORDS = ["山海之间", "旧书店的午后", "我们终将重逢", "复古电影海报设计", "第三期",
         "城市记忆档案", "一九九七年的夏天", "光的形状", "CITY MEMORY ARCHIVE",
         "在那个没有空调的夏天", "所有关于南方的想象", "胶片质感", "印刷实验", "TYPOGRAPHY"]


def build(n):
    bg = BackgroundSpec(color=ColorValue(rgb=RGB(r=18, g=16, b=14)))
    prj = Project(name="diag", preset="dense_newspaper", seed=20261129, background=bg)
    prj.canvas = CanvasSpec(width_mm=1000, height_mm=400, dpi=150, safe_mm=10)
    for i in range(n):
        tier = 1 if i == 0 else (2 if i < 4 else 3)
        prj.items.append(TextItem(text=WORDS[i % len(WORDS)], tier=tier, z=i + 1))
    return prj


def main():
    registry.scan(force=False)
    for n in (24, 48, 90):
        prj = build(n)
        preset = get_preset("dense_newspaper")
        rng = random.Random(engine._seed_int(20261129, "dense_newspaper", 0))
        t = time.perf_counter()
        cand = engine._build_candidate(prj, preset, rng, True)
        dt = time.perf_counter() - t
        vis = [i for i in cand.items if i.text.strip() and not i.hidden]
        sizes = sorted((i.size for i in vis), reverse=True)
        area = sum(packing.footprint(i, preset)[0] * packing.footprint(i, preset)[1] for i in vis)
        cw, ch = prj.canvas.px_w, prj.canvas.px_h
        usable = (cw - 2 * cw * preset.margin_ratio) * (ch - 2 * ch * preset.margin_ratio)
        print(f"n={n:>3} dt={dt:4.1f}s score={cand.score:5.1f} unplaced={len(cand.unplaced)} "
              f"sizes[{round(sizes[0])},{round(sizes[-1])}] fill={area/usable:.2f} "
              f"target={engine.PACK_FILL} vizW×H={cw}×{ch}")


if __name__ == "__main__":
    main()
