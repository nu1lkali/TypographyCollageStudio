"""诊断排版重叠：用真实字面框统计各数据量下的重叠对数与比例。"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import BackgroundSpec, CanvasSpec, ColorValue, Project, RGB, TextItem  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.layout import engine  # noqa: E402
from backend.layout.scoring import overlap_area, rotated_aabb  # noqa: E402

WORDS = [
    "山海之间", "旧书店的午后", "我们终将重逢", "复古电影海报设计", "第三期",
    "城市记忆档案", "一九九七年的夏天", "光的形状", "CITY MEMORY ARCHIVE",
    "在那个没有空调的夏天", "所有关于南方的想象", "胶片质感", "印刷实验",
    "TYPOGRAPHY", "旧日光影", "一个人的电影院", "风从海上来", "关于时间的一次练习",
    "海报设计研究所", "纸上展览", "1987", "南方潮湿", "回声", "视觉档案 No.03",
    "慢慢来比较快", "散步的时速", "窗外的梧桐", "一封未寄出的信", "深夜食堂",
    "南方以南", "时间的褶皱", "拾光", "旧杂志", "汽笛与远方", "斑驳的墙",
    "共同的记忆", "巷口", "夏日午后", "留声机", "褪色", "迁徙的鸟",
    "城市边缘", "傍晚六点", "玻璃窗", "苔藓", "陈述句", "逆时针",
    "午夜场", "黑胶唱片", "电报", "铅字", "活字印刷", "纸浆",
    "装订线", "封面", "扉页", "注脚", "索引", "后记",
]


def build(n: int, preset: str) -> Project:
    bg = BackgroundSpec(color=ColorValue(rgb=RGB(r=18, g=16, b=14)))
    prj = Project(name="diag", preset=preset, seed=20261129, background=bg)
    prj.canvas = CanvasSpec(width_mm=1000, height_mm=400, dpi=150, safe_mm=10)
    for i in range(n):
        if i == 0:
            tier = 1
        elif i < 4:
            tier = 2
        elif i < 8:
            tier = 4
        else:
            tier = 3
        prj.items.append(TextItem(text=WORDS[i % len(WORDS)], tier=tier, z=i + 1))
    return prj


def stats(prj: Project, preset: str) -> dict:
    vis = [i for i in prj.items if i.text.strip() and not i.hidden]
    boxes = [rotated_aabb(i.x, i.y, i.w, i.h, i.rotation) for i in vis]
    any_ov = 0
    notable = 0
    severe = 0
    worst = 0.0
    ov_area_sum = 0.0
    for a in range(len(boxes)):
        for b in range(a + 1, len(boxes)):
            ov = overlap_area(boxes[a], boxes[b])
            if ov <= 1.0:
                continue
            any_ov += 1
            aa = max(1.0, (boxes[a][2] - boxes[a][0]) * (boxes[a][3] - boxes[a][1]))
            ab = max(1.0, (boxes[b][2] - boxes[b][0]) * (boxes[b][3] - boxes[b][1]))
            r = ov / min(aa, ab)
            ov_area_sum += ov
            worst = max(worst, r)
            if r > 0.05:
                notable += 1
            if r > 0.25:
                severe += 1
    sizes = sorted((i.size for i in vis), reverse=True)
    return {
        "n": len(vis),
        "any_overlap_pairs": any_ov,
        "notable_pairs(>5%)": notable,
        "severe_pairs(>25%)": severe,
        "worst_ratio": round(worst, 3),
        "overlap_area": round(ov_area_sum),
        "size_max": round(sizes[0], 1) if sizes else 0,
        "size_min": round(sizes[-1], 1) if sizes else 0,
        "size_ratio": round(sizes[0] / max(1, sizes[-1]), 2) if sizes else 0,
        "vertical": sum(1 for i in vis if i.direction == "v"),
        "rotated": sum(1 for i in vis if abs(i.rotation) > 0.5),
    }


def main() -> int:
    registry.scan(force=False)
    for preset in ("dense_newspaper", "irregular_collage", "ultra_dense"):
        print(f"\n===== preset: {preset} =====")
        for n in (12, 24, 48, 90):
            prj = build(n, preset)
            t = time.time()
            res = engine.generate(prj, preset, seed=20261129, candidates=8)
            dt = time.time() - t
            s = stats(res.project, preset)
            print(f"  n={n:>3}  score={res.score:5.1f}  {dt:4.1f}s  {s}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
