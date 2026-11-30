"""剖析单次布局各阶段耗时。"""
from __future__ import annotations

import cProfile
import io
import pstats
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import BackgroundSpec, CanvasSpec, ColorValue, Project, RGB, TextItem  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.layout import engine  # noqa: E402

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
    prj = build(48)
    t = time.perf_counter()
    pr = cProfile.Profile()
    pr.enable()
    engine.generate(prj, "dense_newspaper", seed=20261129, candidates=1)
    pr.disable()
    dt = time.perf_counter() - t
    print(f"single candidate 48 items: {dt:.2f}s")
    s = io.StringIO()
    pstats.Stats(pr, stream=s).sort_stats("cumtime").print_stats(18)
    print(s.getvalue())


if __name__ == "__main__":
    main()
