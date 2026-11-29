"""轻量 SFNT 读取器。

fontTools 的 TTFont.getBestCmap() 会顺带把 2 万多个字形名全部物化，
单个中文字体要 250-400ms。排版只需要「码位 -> 字形号」和步进宽度，
所以这里直接解析 sfnt 表目录，跳过字形名。

需要轮廓时（SVG 转曲、PDF）再回落到 fontTools，代价只在真正用到时付一次。
"""
from __future__ import annotations

import struct
from pathlib import Path
from typing import Optional


class Sfnt:
    def __init__(self, path: str, index: int = 0):
        self.path = path
        self.index = index
        self._fh = open(path, "rb")
        try:
            head = self._fh.read(12)
            if head[:4] == b"ttcf":
                self._fh.seek(12 + 4 * index)
                off = int.from_bytes(self._fh.read(4), "big")
                self._fh.seek(off)
                head = self._fh.read(12)
            num_tables = int.from_bytes(head[4:6], "big")
            dirs = self._fh.read(16 * num_tables)
            self.tables: dict[bytes, tuple[int, int]] = {}
            for i in range(num_tables):
                base = i * 16
                tag = dirs[base : base + 4]
                toff = int.from_bytes(dirs[base + 8 : base + 12], "big")
                tlen = int.from_bytes(dirs[base + 12 : base + 16], "big")
                self.tables[tag] = (toff, tlen)
            self._fh.seek(0, 2)
            self.size = self._fh.tell()
        except Exception:
            try:
                self._fh.close()
            except Exception:
                pass
            raise

    def read(self, tag: bytes) -> Optional[bytes]:
        if tag not in self.tables:
            return None
        off, length = self.tables[tag]
        self._fh.seek(off)
        return self._fh.read(length)

    def close(self) -> None:
        try:
            self._fh.close()
        except Exception:
            pass


def _u16(b: bytes, o: int) -> int:
    return struct.unpack_from(">H", b, o)[0]


def _i16(b: bytes, o: int) -> int:
    return struct.unpack_from(">h", b, o)[0]


def _u32(b: bytes, o: int) -> int:
    return struct.unpack_from(">I", b, o)[0]


def read_basics(sf: Sfnt) -> dict:
    out = {"upem": 1000, "num_glyphs": 0, "ascent": 880, "descent": -120, "num_hmetrics": 0, "num_vmetrics": 0}
    head = sf.read(b"head")
    if head and len(head) >= 54:
        out["upem"] = _u16(head, 18) or 1000
    maxp = sf.read(b"maxp")
    if maxp and len(maxp) >= 6:
        out["num_glyphs"] = _u16(maxp, 4)
    hhea = sf.read(b"hhea")
    if hhea and len(hhea) >= 36:
        out["ascent"] = _i16(hhea, 4)
        out["descent"] = _i16(hhea, 6)
        out["num_hmetrics"] = _u16(hhea, 34)
    vhea = sf.read(b"vhea")
    if vhea and len(vhea) >= 36:
        out["num_vmetrics"] = _u16(vhea, 34)
    os2 = sf.read(b"OS/2")
    if os2 and len(os2) >= 74:
        typo_asc = _i16(os2, 68)
        typo_desc = _i16(os2, 70)
        if out["ascent"] <= 0 and typo_asc:
            out["ascent"] = typo_asc
        if out["descent"] >= 0 and typo_desc:
            out["descent"] = typo_desc
    if out["ascent"] <= 0:
        out["ascent"] = int(out["upem"] * 0.88)
    if out["descent"] >= 0:
        out["descent"] = -int(out["upem"] * 0.12)
    return out


def _parse_cmap_format4(b: bytes, off: int) -> dict[int, int]:
    seg2 = _u16(b, off + 6)
    seg = seg2 // 2
    ends = off + 14
    starts = ends + seg2 + 2
    deltas = starts + seg2
    ranges = deltas + seg2
    out: dict[int, int] = {}
    for i in range(seg):
        end = _u16(b, ends + i * 2)
        if end == 0xFFFF:
            start = _u16(b, starts + i * 2)
            if start == 0xFFFF:
                continue
        start = _u16(b, starts + i * 2)
        delta = _i16(b, deltas + i * 2)
        ro = _u16(b, ranges + i * 2)
        if start > end:
            continue
        for cp in range(start, end + 1):
            if ro == 0:
                gid = (cp + delta) & 0xFFFF
            else:
                gi = ranges + i * 2 + ro + (cp - start) * 2
                if gi + 1 >= len(b):
                    continue
                g = _u16(b, gi)
                gid = 0 if g == 0 else (g + delta) & 0xFFFF
            if gid:
                out[cp] = gid
    return out


def _parse_cmap_format12(b: bytes, off: int) -> dict[int, int]:
    n = _u32(b, off + 12)
    out: dict[int, int] = {}
    for i in range(n):
        base = off + 16 + i * 12
        if base + 12 > len(b):
            break
        start, end, gid0 = _u32(b, base), _u32(b, base + 4), _u32(b, base + 8)
        if end - start > 0x30000:
            end = start + 0x30000
        for k in range(end - start + 1):
            out[start + k] = gid0 + k
    return out


def read_cmap(sf: Sfnt) -> dict[int, int]:
    b = sf.read(b"cmap")
    if not b or len(b) < 4:
        return {}
    n = _u16(b, 2)
    subs: list[tuple[int, int, int, int]] = []
    for i in range(n):
        base = 4 + i * 8
        pid = _u16(b, base)
        eid = _u16(b, base + 2)
        off = _u32(b, base + 4)
        if off + 2 > len(b):
            continue
        fmt = _u16(b, off)
        subs.append((pid, eid, fmt, off))
    # 优先 BMP 全量 + 增补平面
    order = {(3, 10): 0, (0, 6): 0, (0, 4): 1, (3, 1): 2, (0, 3): 3, (0, 2): 4, (0, 1): 5, (0, 0): 6}
    subs.sort(key=lambda s: order.get((s[0], s[1]), 9))
    merged: dict[int, int] = {}
    for pid, eid, fmt, off in subs:
        try:
            if fmt == 4:
                part = _parse_cmap_format4(b, off)
            elif fmt == 12:
                part = _parse_cmap_format12(b, off)
            else:
                continue
        except Exception:
            continue
        for k, v in part.items():
            if k not in merged:
                merged[k] = v
        if len(merged) > 40000:
            break
    return merged


def _read_advances(b: bytes, num_metrics: int, num_glyphs: int) -> list[int]:
    if not b or num_metrics <= 0:
        return []
    out = [0] * max(num_glyphs, num_metrics)
    last = 0
    for gid in range(num_metrics):
        o = gid * 4
        if o + 2 > len(b):
            break
        last = _u16(b, o)
        out[gid] = last
    for gid in range(num_metrics, len(out)):
        out[gid] = last
    return out


def read_advances(sf: Sfnt, num_hmetrics: int, num_glyphs: int) -> list[int]:
    return _read_advances(sf.read(b"hmtx"), num_hmetrics, num_glyphs)


def read_vadvances(sf: Sfnt, num_vmetrics: int, num_glyphs: int) -> list[int]:
    b = sf.read(b"vmtx")
    if not b or num_vmetrics <= 0:
        return []
    return _read_advances(b, num_vmetrics, num_glyphs)


def open_sfnt(path: str | Path, index: int = 0) -> Optional[Sfnt]:
    try:
        return Sfnt(str(path), index)
    except Exception:
        return None


def read_names(sf: Sfnt) -> list[dict]:
    """读取 name 表，返回 [{nameID, platformID, langID, value}]。"""
    b = sf.read(b"name")
    if not b or len(b) < 6:
        return []
    count = _u16(b, 2)
    str_off = _u16(b, 4)
    out: list[dict] = []
    for i in range(count):
        base = 6 + i * 12
        if base + 12 > len(b):
            break
        pid = _u16(b, base)
        eid = _u16(b, base + 2)
        lang = _u16(b, base + 4)
        nid = _u16(b, base + 6)
        length = _u16(b, base + 8)
        off = _u16(b, base + 10)
        start = str_off + off
        raw = b[start : start + length]
        if not raw:
            continue
        try:
            if pid in (0, 3):
                text = raw.decode("utf-16-be", errors="ignore")
            else:
                text = raw.decode("latin-1", errors="ignore")
        except Exception:
            continue
        if text:
            out.append({"nameID": nid, "platformID": pid, "langID": lang, "value": text})
    return out

