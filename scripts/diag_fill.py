"""诊断填充率瓶颈：框形状（宽高比）、装箱后剩余空间、自由矩形碎片。"""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import BackgroundSpec, CanvasSpec, ColorValue, Project, RGB, TextItem  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.layout import engine, packing  # noqa: E402
from backend.layout.palettes import get_preset  # noqa: E402
from backend.layout.scoring import rotated_aabb, overlap_area  # noqa: E402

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


def main():
    registry.scan(force=False)
    for n in (24, 48, 90):
        prj = build(n, "dense_newspaper")
        res = engine.generate(prj, "dense_newspaper", seed=20261129, candidates=4)
        preset = get_preset("dense_newspaper")
        vis = [i for i in res.project.items if i.text.strip() and not i.hidden]
        cw, ch = prj.canvas.px_w, prj.canvas.px_h
        sx, sy = cw * preset.margin_ratio, ch * preset.margin_ratio
        usable = (cw - 2*sx) * (ch - 2*sy)
        # 占位框总面积 / 宽高比
        fps = [packing.footprint(i, preset) for i in vis]
        frame_area = sum(w*h for w, h in fps)
        ratios = sorted(w/h for w, h in fps)
        med_ratio = ratios[len(ratios)//2]
        # 字面框面积（真实墨区）
        glyph_area = sum(i.w*i.h for i in vis)
        # 重叠
        boxes = [rotated_aabb(i.x,i.y,i.w,i.h,i.rotation) for i in vis]
        ov = 0
        for a in range(len(boxes)):
            for b in range(a+1,len(boxes)):
                if overlap_area(boxes[a],boxes[b])>1: ov+=1
        print(f"n={n:>3} fill(frame)={frame_area/usable:.2f} fill(glyph)={glyph_area/usable:.2f} "
              f"target={engine.PACK_FILL} med_w/h={med_ratio:.1f} "
              f"ratio[p10,p90]={ratios[len(ratios)//10]:.1f},{ratios[len(ratios)*9//10]:.1f} "
              f"overlap={ov} unplaced={len(res.unplaced)}", flush=True)


if __name__ == "__main__":
    main()
