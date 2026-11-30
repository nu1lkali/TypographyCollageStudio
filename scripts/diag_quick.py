"""快速验证：单次候选的零重叠 + 方向/字号分布。"""
from __future__ import annotations

import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import BackgroundSpec, CanvasSpec, ColorValue, Project, RGB, TextItem  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.layout import engine  # noqa: E402
from backend.layout.scoring import overlap_area, rotated_aabb  # noqa: E402

WORDS = ["山海之间", "旧书店的午后", "我们终将重逢", "复古电影海报设计", "第三期",
         "城市记忆档案", "一九九七年的夏天", "光的形状", "CITY MEMORY ARCHIVE",
         "在那个没有空调的夏天", "所有关于南方的想象", "胶片质感", "印刷实验", "TYPOGRAPHY",
         "旧日光影", "一个人的电影院", "风从海上来", "海报设计研究所", "纸上展览", "回声"]


def build(n, preset):
    bg = BackgroundSpec(color=ColorValue(rgb=RGB(r=18, g=16, b=14)))
    prj = Project(name="diag", preset=preset, seed=20261129, background=bg)
    prj.canvas = CanvasSpec(width_mm=1000, height_mm=400, dpi=150, safe_mm=10)
    for i in range(n):
        tier = 1 if i == 0 else (2 if i < 4 else (4 if i < 8 else 3))
        prj.items.append(TextItem(text=WORDS[i % len(WORDS)], tier=tier, z=i + 1))
    return prj


def check(project):
    vis = [i for i in project.items if i.text.strip() and not i.hidden]
    boxes = [rotated_aabb(i.x, i.y, i.w, i.h, i.rotation) for i in vis]
    pairs = 0
    notable = 0
    worst = 0.0
    for a in range(len(boxes)):
        for b in range(a + 1, len(boxes)):
            ov = overlap_area(boxes[a], boxes[b])
            if ov <= 1:
                continue
            pairs += 1
            aa = (boxes[a][2]-boxes[a][0])*(boxes[a][3]-boxes[a][1])
            ab = (boxes[b][2]-boxes[b][0])*(boxes[b][3]-boxes[b][1])
            r = ov / min(aa, ab)
            worst = max(worst, r)
            if r > 0.05:
                notable += 1
    sizes = sorted((i.size for i in vis), reverse=True)
    return {
        "overlap_pairs": pairs, "notable": notable, "worst": round(worst, 3),
        "size_max": round(sizes[0]), "size_min": round(sizes[-1]),
        "size_ratio": round(sizes[0]/max(1, sizes[-1]), 2),
        "vertical": sum(1 for i in vis if i.direction == "v"),
        "rotated": sum(1 for i in vis if abs(i.rotation) > 0.5),
    }


def main():
    registry.scan(force=False)
    for preset in ("dense_newspaper", "irregular_collage", "ultra_dense"):
        for n in (12, 24, 48, 90):
            prj = build(n, preset)
            t = time.perf_counter()
            res = engine.generate(prj, preset, seed=20261129, candidates=5)
            dt = time.perf_counter() - t
            print(f"{preset:18} n={n:>3} {dt:4.1f}s score={res.score:5.1f} unplaced={len(res.unplaced)} {check(res.project)}", flush=True)


if __name__ == "__main__":
    main()
