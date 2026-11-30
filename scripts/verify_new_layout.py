"""综合验证：默认候选下的零重叠、确定性、局部重设计不重叠。"""
from __future__ import annotations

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


def build(n, preset="dense_newspaper"):
    bg = BackgroundSpec(color=ColorValue(rgb=RGB(r=18, g=16, b=14)))
    prj = Project(name="diag", preset=preset, seed=20261129, background=bg)
    prj.canvas = CanvasSpec(width_mm=1000, height_mm=400, dpi=150, safe_mm=10)
    for i in range(n):
        tier = 1 if i == 0 else (2 if i < 4 else (4 if i < 8 else 3))
        prj.items.append(TextItem(text=WORDS[i % len(WORDS)], tier=tier, z=i + 1))
    return prj


def max_overlap(project):
    vis = [i for i in project.items if i.text.strip() and not i.hidden]
    boxes = [rotated_aabb(i.x, i.y, i.w, i.h, i.rotation) for i in vis]
    worst = 0.0
    pairs = 0
    for a in range(len(boxes)):
        for b in range(a + 1, len(boxes)):
            ov = overlap_area(boxes[a], boxes[b])
            if ov <= 1:
                continue
            pairs += 1
            aa = (boxes[a][2]-boxes[a][0])*(boxes[a][3]-boxes[a][1])
            ab = (boxes[b][2]-boxes[b][0])*(boxes[b][3]-boxes[b][1])
            worst = max(worst, ov / min(aa, ab))
    return pairs, round(worst, 3)


def sig(project):
    return [(i.text, round(i.x, 2), round(i.y, 2), round(i.size, 2), i.direction) for i in project.items]


def main():
    registry.scan(force=False)
    print("=== 默认 18 候选 ===", flush=True)
    for n in (24, 90):
        prj = build(n, "irregular_collage")
        t = time.perf_counter()
        res = engine.generate(prj, "irregular_collage", seed=20261129, candidates=18)
        dt = time.perf_counter() - t
        print(f"n={n:>3} {dt:5.1f}s score={res.score:5.1f} pairs/worst={max_overlap(res.project)} "
              f"unplaced={len(res.unplaced)} seeds={res.project.generator.get('candidates')}", flush=True)

    print("=== 确定性（同种子同结果）===", flush=True)
    p1 = build(24)
    p2 = build(24)
    r1 = engine.generate(p1, seed=42, candidates=6)
    r2 = engine.generate(p2, seed=42, candidates=6)
    print(f"deterministic={sig(r1.project) == sig(r2.project)}", flush=True)

    print("=== 局部重设计不重叠 ===", flush=True)
    prj = build(30, "dense_newspaper")
    res = engine.generate(prj, "dense_newspaper", seed=7, candidates=6)
    base = res.project
    for idx in (0, 5, 12):
        it = base.items[idx]
        new = engine.redesign(base, it.id, fields=["position", "size", "direction", "rotation"], seed=9)
        trial = base.model_copy(deep=True)
        trial.items[idx] = new
        print(f"  redesign {it.display_name()[:8]}: pairs/worst={max_overlap(trial)}", flush=True)


if __name__ == "__main__":
    main()
