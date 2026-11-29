"""可用字体筛选：只把真的能覆盖这段文字的字体交给排版引擎。"""
from __future__ import annotations

import random
from functools import lru_cache
from typing import Sequence

from ..fonts.registry import registry

BAD_KEYWORDS = ("wingdings", "webdings", "marlett", "symbol", "dingbat", "emoji", "cursor", "mt extra")


def _is_bad(entry) -> bool:
    hay = f"{entry.family} {entry.full_name} {entry.path}".lower()
    return any(k in hay for k in BAD_KEYWORDS)


@lru_cache(maxsize=1024)
def candidate_pool(text: str, categories: tuple[str, ...], want_bold: bool = False) -> tuple[str, ...]:
    registry.ensure_loaded()
    needs_cjk = any(ord(c) > 0x2E80 for c in text if c.strip())
    out: list[tuple[int, str]] = []
    for e in registry.all():
        if _is_bad(e):
            continue
        if needs_cjk and (not e.is_cjk or e.cjk_ratio < 0.5):
            continue
        if categories and e.category not in categories:
            continue
        if any(not e.has_char(c) for c in text if c not in "\r\n\t "):
            continue
        rank = 2 if (categories and e.category == categories[0]) else 0
        if want_bold and e.is_bold:
            rank += 3
        if e.is_cjk:
            rank += 1
        out.append((rank, e.id))
    out.sort(key=lambda x: -x[0])
    return tuple(fid for _, fid in out[:80])


def pick(rng: random.Random, pool: Sequence[str], used: dict[str, int], allow_repeat: bool = True) -> str:
    """带多样性约束的随机取字体：优先取当前用得少的。"""
    if not pool:
        return ""
    sample = list(pool[: min(len(pool), 24)])
    lowest = min(used.get(f, 0) for f in sample)
    fresh = [f for f in sample if used.get(f, 0) <= lowest]
    return rng.choice(fresh or sample)


def covering_fonts(text: str) -> list[str]:
    registry.ensure_loaded()
    return [e.id for e in registry.all() if e.is_cjk and all(e.has_char(c) for c in text if c not in "\r\n\t ")]
