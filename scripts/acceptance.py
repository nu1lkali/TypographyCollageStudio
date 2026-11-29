"""按需求文档第二十节跑一遍可自动化的验收测试。

用法：python scripts/acceptance.py
退出码 0 表示全部通过。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.models import ExportOptions, TextItem  # noqa: E402
from backend.exporters import export_project  # noqa: E402
from backend.fonts import textlayout  # noqa: E402
from backend.fonts.registry import registry  # noqa: E402
from backend.layout import engine  # noqa: E402
from backend.layout.scoring import overlap_area, rotated_aabb  # noqa: E402
from backend.projects import store  # noqa: E402

SAMPLE = [
    "山海之间", "旧书店的午后", "我们终将重逢", "复古电影海报", "城市记忆档案",
    "一九九七年的夏天", "光的形状", "CITY MEMORY", "在那个没有空调的夏天",
    "所有关于南方的想象", "胶片质感", "印刷实验", "旧日光影", "一个人的电影院",
    "风从海上来", "关于时间的一次练习", "海报设计研究所", "纸上展览", "南方潮湿",
    "回声", "视觉档案", "夜里三点的收音机", "慢一点也没关系", "第三期",
]

results: list[tuple[bool, str, str]] = []


def check(ok: bool, name: str, detail: str = "") -> None:
    results.append((ok, name, detail))


def build(preset: str = "dense_newspaper") -> object:
    prj = store.new_project("验收", 1000, 400, 150, preset)
    for i, line in enumerate(SAMPLE):
        tier = 1 if i == 0 else (2 if i in (1, 2, 3) else 3)
        prj.items.append(TextItem(text=line, tier=tier, z=i + 1))
    return prj


def max_overlap(project) -> float:
    boxes = [
        rotated_aabb(i.x, i.y, i.w, i.h, i.rotation)
        for i in project.items
        if i.text.strip() and not i.hidden and i.w > 0
    ]
    worst = 0.0
    for a in range(len(boxes)):
        for b in range(a + 1, len(boxes)):
            ov = overlap_area(boxes[a], boxes[b])
            if ov <= 0:
                continue
            small = min(
                (boxes[a][2] - boxes[a][0]) * (boxes[a][3] - boxes[a][1]),
                (boxes[b][2] - boxes[b][0]) * (boxes[b][3] - boxes[b][1]),
            )
            worst = max(worst, ov / max(1.0, small))
    return worst


def main() -> int:
    registry.scan(force=False)
    t0 = time.time()

    # 1 文字准确性
    prj = build()
    res = engine.generate(prj, "irregular_collage", seed=111, candidates=10)
    got = [i.text for i in res.project.items]
    check(sorted(got) == sorted(SAMPLE), "测试1 文字准确性", f"{len(got)}/{len(SAMPLE)} 条，缺字条目 {len(res.missing)}")

    # 2 字体与缺字回退
    rare = TextItem(text="龘靐𪚥", tier=2, z=99)
    prj2 = build()
    prj2.items.append(rare)
    res2 = engine.generate(prj2, "dense_newspaper", seed=7, candidates=4)
    kept = any(i.text == "龘靐𪚥" for i in res2.project.items)
    check(kept, "测试2 缺字处理", f"生僻字条保留={kept}，缺字报告={len(res2.missing)} 条")

    # 3 随机排版差异化 + 无丢失 + 无严重遮挡
    a = engine.generate(build(), "irregular_collage", seed=111, candidates=8).project
    b = engine.generate(build(), "irregular_collage", seed=222, candidates=8).project
    moved = sum(
        1
        for ia, ib in zip(sorted(a.items, key=lambda i: i.text), sorted(b.items, key=lambda i: i.text))
        if abs(ia.x - ib.x) > a.canvas.px_w * 0.01 or abs(ia.y - ib.y) > a.canvas.px_h * 0.01
    )
    ov = max_overlap(a)
    check(moved >= len(SAMPLE) * 0.5, "测试3 换种子差异", f"{moved}/{len(SAMPLE)} 条位置变化，最大重叠 {ov:.1%}")
    check(ov < 0.25 and len(a.items) == len(SAMPLE), "测试3b 无严重遮挡", f"最大重叠 {ov:.1%}")

    # 4 单对象编辑不影响其他对象
    base = engine.generate(build(), "dense_newspaper", seed=55, candidates=6).project
    target = base.items[8]
    snapshot = {
        i.id: (round(i.x, 2), round(i.y, 2), round(i.size, 2), i.font_id, i.color.hex())
        for i in base.items
    }
    engine.redesign(base, target.id, ["color", "size"], seed=9)
    changed_others = [
        i.id
        for i in base.items
        if i.id != target.id
        and (round(i.x, 2), round(i.y, 2), round(i.size, 2), i.font_id, i.color.hex()) != snapshot[i.id]
    ]
    check(not changed_others, "测试4 单对象编辑", f"其他对象被改动 {len(changed_others)} 个")

    # 5 锁定后重新生成
    prj5 = build()
    first = engine.generate(prj5, "dense_newspaper", seed=11, candidates=4).project
    title = next(i for i in first.items if i.tier == 1)
    title.locked = True
    before = (round(title.x, 2), round(title.y, 2), round(title.size, 2), round(title.rotation, 2))
    after_prj = engine.generate(first, "dense_newspaper", seed=999, candidates=6).project
    after_title = next(i for i in after_prj.items if i.id == title.id)
    after = (round(after_title.x, 2), round(after_title.y, 2), round(after_title.size, 2), round(after_title.rotation, 2))
    moved_others = sum(
        1
        for i in after_prj.items
        if i.id != title.id and i.id in {x.id for x in first.items}
        and abs(i.x - next(y for y in first.items if y.id == i.id).x) > 1
    )
    check(before == after, "测试5 锁定保持", f"锁定对象 {before} → {after}，其余 {moved_others} 条被重排")

    # 6 项目存取
    p6 = engine.generate(build("retro_poster"), "retro_poster", seed=31, candidates=6).project
    saved = store.save(p6, "acceptance.tcs")
    loaded, warns = store.load(saved)
    same = (
        len(loaded.items) == len(p6.items)
        and [i.text for i in loaded.items] == [i.text for i in p6.items]
        and all(abs(x.x - y.x) < 0.01 and abs(x.y - y.y) < 0.01 for x, y in zip(loaded.items, p6.items))
        and loaded.canvas.dpi == p6.canvas.dpi
        and loaded.preset == p6.preset
    )
    check(same, "测试6 项目恢复", f"{len(loaded.items)} 条文字，字体警告 {len(warns)} 条")

    # 7 CMYK TIFF
    p7 = engine.generate(build(), "dense_newspaper", seed=77, candidates=4).project
    p7.color_mode = "cmyk"
    t = export_project(p7, ExportOptions(format="tiff", color_mode="cmyk", include_bleed=True))
    from PIL import Image

    with Image.open(t.path) as im:
        mode, size, dpi, has_icc = im.mode, im.size, im.info.get("dpi"), bool(im.info.get("icc_profile"))
    check(
        mode == "CMYK" and has_icc and round(dpi[0]) == 150,
        "测试7 印刷色彩",
        f"{mode} {size[0]}×{size[1]} {dpi[0]}dpi ICC={has_icc}",
    )

    # 8 印刷 PDF
    pdf = export_project(p7, ExportOptions(format="pdf", color_mode="cmyk", include_bleed=True, crop_marks=True))
    import pikepdf

    with pikepdf.open(pdf.path) as doc:
        page = doc.pages[0]
        has_trim = "/TrimBox" in page
        has_oi = "/OutputIntents" in doc.Root
        cmyk_img = False
        for _, xobj in (page.Resources.get("/XObject", {}) or {}).items():
            if str(xobj.get("/ColorSpace")) == "/DeviceCMYK":
                cmyk_img = True
    check(has_trim and has_oi, "测试8 印刷 PDF", f"TrimBox={has_trim} OutputIntent={has_oi} CMYK图像={cmyk_img}")

    ok_all = all(r[0] for r in results)
    print(f"字体 {len(registry.all())} 个（中文 {len(registry.cjk_fonts())} 个）\n")
    for ok, name, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name:<16} {detail}")
    print(f"\n{'全部通过' if ok_all else '存在失败项'}，用时 {time.time() - t0:.1f}s")
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
