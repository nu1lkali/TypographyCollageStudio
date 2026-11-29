"""把一套示例排版写入自动保存，方便直接打开界面看效果。

用法：python scripts/dev_seed.py [preset] [seed]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import TextItem  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.layout import engine  # noqa: E402
from backend.projects import store  # noqa: E402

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


def main() -> int:
    preset = sys.argv[1] if len(sys.argv) > 1 else "dense_newspaper"
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 20261129
    registry.scan(force=False)
    prj = store.new_project("示例项目", 1000, 400, 150, preset)
    for i, line in enumerate(SAMPLE):
        tier = 1 if i == 0 else (2 if i in (1, 2, 3) else 3)
        prj.items.append(TextItem(text=line, tier=tier, z=i + 1))
    res = engine.generate(prj, preset, seed=seed, candidates=14)
    store.autosave(res.project)
    print(f"preset={preset} seed={seed} score={res.score} items={len(res.project.items)} "
          f"unplaced={len(res.unplaced)} missing={len(res.missing)}")
    print(res.metrics)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
