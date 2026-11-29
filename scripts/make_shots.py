"""生成 README 用的成品图。

按当前排版引擎跑几个预设，渲染成宽度约 1800px 的 PNG 放进 docs/screenshots/。
顺手把其中一套写进自动保存，方便随后截界面图。

用法：python scripts/make_shots.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import TextItem  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.layout import engine  # noqa: E402
from backend.projects import store  # noqa: E402
from backend.renderer import image_renderer  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"

SAMPLE = [
    "山海之间",
    "旧书店的午后",
    "我们终将重逢",
    "复古电影海报",
    "城市记忆档案",
    "一九九七年的夏天",
    "光的形状",
    "CITY MEMORY",
    "在那个没有空调的夏天",
    "所有关于南方的想象",
    "胶片质感",
    "印刷实验",
    "旧日光影",
    "一个人的电影院",
    "风从海上来",
    "关于时间的一次练习",
    "海报设计研究所",
    "纸上展览",
    "南方潮湿",
    "回声",
    "视觉档案",
    "夜里三点的收音机",
    "慢一点也没关系",
    "第三期",
]

JOBS = [
    ("irregular_collage", 20261129, "poster-collage.png"),
    ("dense_newspaper", 771027, "poster-newspaper.png"),
    ("big_headline", 431207, "poster-headline.png"),
]


def build(preset: str, seed: int):
    prj = store.new_project("示例项目", 1000, 400, 150, preset)
    for i, line in enumerate(SAMPLE):
        tier = 1 if i == 0 else (2 if i in (1, 2, 3) else 3)
        prj.items.append(TextItem(text=line, tier=tier, z=i + 1))
    return engine.generate(prj, preset, seed=seed, candidates=14)


def main() -> int:
    registry.scan(force=False)
    OUT.mkdir(parents=True, exist_ok=True)
    first = None
    for preset, seed, name in JOBS:
        res = build(preset, seed)
        if first is None:
            first = res
        img = image_renderer.render(res.project, scale=1800.0 / res.project.canvas.px_w)
        img.save(OUT / name, optimize=True)
        m = res.metrics or {}
        print(f"{name:<24} {preset:<18} {img.size[0]}x{img.size[1]} "
              f"score={res.score:.3f} unplaced={len(res.unplaced)} missing={len(res.missing)} "
              f"coverage={m.get('coverage', 0):.3f} density={m.get('density', 0):.3f} "
              f"overlap={m.get('minor_overlap', 0):.3f}")
    if first is not None:
        store.autosave(first.project)
        print("autosave 已更新为 irregular_collage，可直接截界面")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
