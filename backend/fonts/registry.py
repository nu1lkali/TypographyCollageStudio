"""系统字体扫描、缓存、分类与缺字检测。

设计要点：
* 扫描结果落盘缓存，靠 (路径, 文件大小, mtime) 判断是否失效；
* 每个字体的字符覆盖以 BMP 位图压缩存储，判断“有没有这个字”是纯内存运算；
* 字体真正参与排版/渲染时才会被 metrics 模块以 TTFont 形式加载。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time
import zlib
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Iterable, Optional

from fontTools.ttLib import TTFont

from ..core import config

BMP_BITS = 0x10000
BMP_BYTES = BMP_BITS // 8

CJK_SAMPLE = (
    "的一是在不了有和人这中大为上个国我以要他时来用们生到作地于出就分对成会可主发年动同工也能下过子说产种面而方后多定行学法所民得经十三之进着等部度家电力里如水化高自二理起小物现实加量都两体制机当使点从业本去把性好应开它合还因由其些然前外天政四日那社义事平形相全表间样与关各重新线内数正心反你明看原又么利比或但质气第向道命此变条只没结解问意建月公无系军很情者最立代想已通并提直题党程展五果料象员革位入常文总次品式活设及管特件长求老头基资边流路级少图山统接知较将组见计别她手角期根论运农指几九区强放决西被干做必战先回则任取据处队南给色光门即保治北造百规热领七海口东导器压志世金增争济阶油思术极交受联什认六共权收证改清己美再采转更单风切打白教速花带安场身车例真务具万每目至达走积示议声报斗完类八离华名确才科张信马节话米整空元况今集温传土许步群广石记需段研界拉林律叫且究观越织装影算低持音众书布复容儿须际商非验连断深难近矿千周委素技备半办青省列习响约支般史感劳便团往酸历市克何除消构府称太准精值号率族维划选标写存候毛亲快效斯院查江型眼王按格养易置派层片始却专状育厂京识适属圆包火住调满县局照参红细引听该铁价严龙飞"
)
LATIN_SAMPLE = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"

CATEGORY_LABELS = {
    "song": "宋体",
    "hei": "黑体",
    "kai": "楷体",
    "fangsong": "仿宋",
    "serif": "衬线",
    "sans": "无衬线",
    "other": "其他",
}

_CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("fangsong", ("仿宋", "fangsong", "stfangsong", "stsong-fangsong")),
    ("kai", ("楷", "kaiti", "kaiti", "stkaiti", "kai", "楷体")),
    ("song", ("宋", "simsun", "song", "nsimsun", "stsong", "ming", "明体", "明朝", "msung", "songti")),
    ("hei", ("黑", "simhei", "hei", "gothic", "yahei", "雅黑", "dengxian", "deng", "等线", "stheiti", "lantinghei")),
    ("serif", ("serif", "times", "georgia", "garamond", "baskerville", "book", "roman", "playfair", "didot", "宋")),
    ("sans", ("sans", "arial", "helvetica", "roboto", "inter", "segoe", "verdana", "tahoma", "futura", "montserrat")),
]


@dataclass
class FontEntry:
    id: str
    path: str
    index: int
    family: str
    family_local: str
    style: str
    full_name: str
    ps_name: str
    weight: int
    upem: int
    ascent: int
    descent: int
    glyph_count: int
    is_cjk: bool
    cjk_ratio: float
    category: str
    is_bold: bool
    is_variable: bool
    source: str
    file_size: int
    mtime: float
    coverage: str = field(default="", repr=False)
    _bits: Optional[bytes] = field(default=None, repr=False, compare=False)

    def bits(self) -> bytes:
        if self._bits is None:
            if not self.coverage:
                self._bits = b""
            else:
                self._bits = zlib.decompress(base64.b64decode(self.coverage))
        return self._bits

    def has_char(self, ch: str) -> bool:
        cp = ord(ch)
        if cp >= BMP_BITS:
            return False
        bits = self.bits()
        if not bits:
            return False
        return bool(bits[cp >> 3] & (1 << (cp & 7)))

    def public(self) -> dict:
        d = asdict(self)
        d.pop("coverage", None)
        d.pop("_bits", None)
        d["category_label"] = CATEGORY_LABELS.get(self.category, "其他")
        d["display_name"] = self.display
        d["filename"] = Path(self.path).name
        return d

    @property
    def display(self) -> str:
        name = self.family_local or self.family
        if self.style and self.style.lower() not in ("regular", "normal", ""):
            return f"{name} {self.style}"
        return name


def _pick_name(names, name_id: int) -> str:
    want = []
    for rec in names:
        if rec.nameID != name_id:
            continue
        try:
            val = rec.toUnicode()
        except Exception:
            continue
        if not val:
            continue
        want.append((rec.platformID, rec.langID, val))
    if not want:
        return ""
    want.sort(key=lambda x: (0 if (x[0] == 3 and x[1] in (0x409,)) else 1, 0 if x[0] == 3 else 1))
    return want[0][2]


def _pick_local_name(names, name_id: int) -> str:
    for rec in names:
        if rec.nameID != name_id:
            continue
        if rec.platformID == 3 and rec.langID in (0x804, 0x404, 0x404):
            try:
                return rec.toUnicode()
            except Exception:
                continue
    return ""


def _make_id(path: str, index: int) -> str:
    raw = f"{os.path.normcase(path)}|{index}".encode("utf-8", "ignore")
    return hashlib.md5(raw).hexdigest()[:12]


def _classify(family: str, style: str, weight: int, is_cjk: bool) -> tuple[str, bool]:
    hay = f"{family} {style}".lower()
    is_bold = weight >= 600 or any(k in hay for k in ("bold", "heavy", "black", "粗", "extrabold", "semibold"))
    if is_cjk:
        for cat, keys in _CATEGORY_RULES:
            if cat in ("serif", "sans"):
                continue
            if any(k in hay for k in keys):
                return cat, is_bold
        if any(k in hay for k in ("serif", "times", "song")):
            return "song", is_bold
        if any(k in hay for k in ("sans", "hei", "gothic")):
            return "hei", is_bold
        return "other", is_bold
    for cat, keys in _CATEGORY_RULES:
        if cat in ("song", "hei", "kai", "fangsong"):
            continue
        if any(k in hay for k in keys):
            return cat, is_bold
    return ("serif" if any(k in hay for k in ("serif", "roman")) else "sans"), is_bold


def _build_coverage(cmap: dict[int, str]) -> tuple[str, float]:
    bits = bytearray(BMP_BYTES)
    cjk_hit = 0
    for cp in cmap.keys():
        if cp < BMP_BITS:
            bits[cp >> 3] |= 1 << (cp & 7)
    for ch in CJK_SAMPLE:
        cp = ord(ch)
        if cp < BMP_BITS and (bits[cp >> 3] & (1 << (cp & 7))):
            cjk_hit += 1
    ratio = cjk_hit / len(CJK_SAMPLE)
    packed = base64.b64encode(zlib.compress(bytes(bits), 6)).decode("ascii")
    return packed, ratio


def _collection_size(path: Path) -> int:
    """TTC/OTC 里真正有几个子字体。直接读文件头，避免用异常试探导致重复打开同一字体。"""
    try:
        with open(path, "rb") as fh:
            head = fh.read(12)
        if len(head) >= 12 and head[:4] == b"ttcf":
            return max(1, min(64, int.from_bytes(head[8:12], "big")))
    except Exception:
        pass
    return 1


def _iter_sfnts(path: Path):
    """逐个产出 (index, TTFont)。TTC 只遍历真实存在的子字体。"""
    for index in range(_collection_size(path)):
        try:
            font = TTFont(str(path), lazy=True, fontNumber=index)
        except Exception:
            break
        try:
            yield index, font
        finally:
            try:
                font.close()
            except Exception:
                pass


def _describe(path: Path, index: int, font, source: str) -> Optional[FontEntry]:
    """优先用轻量 sfnt 读取器（不物化字形名，比 fontTools 快一个数量级）。"""
    try:
        from . import sfnt as sfntmod

        sf = sfntmod.open_sfnt(path, index)
        if sf is not None:
            try:
                basics = sfntmod.read_basics(sf)
                names = sfntmod.read_names(sf)
                cmap = sfntmod.read_cmap(sf)
                is_var = b"fvar" in sf.tables
            finally:
                sf.close()
        else:
            names, cmap, basics, is_var = [], {}, {}, False
        if not names:
            names = [
                {"nameID": r.nameID, "platformID": r.platformID, "langID": r.langID, "value": r.toUnicode()}
                for r in font["name"].names
                if r.nameID in (1, 2, 4, 6, 16, 17)
            ]
        if not cmap:
            cmap = {cp: 1 for cp in (font.getBestCmap() or {})}

        def pick(nid: int, prefer_lang: bool = False) -> str:
            cands = [n for n in names if n["nameID"] == nid]
            if not cands:
                return ""
            cands.sort(
                key=lambda n: (
                    0 if (prefer_lang and n["platformID"] == 3 and n["langID"] in (0x804, 0x404)) else 1,
                    0 if (n["platformID"] == 3 and n["langID"] == 0x409) else 1,
                    0 if n["platformID"] == 3 else 1,
                )
            )
            return cands[0]["value"]

        family = pick(16) or pick(1) or path.stem
        family_cn = pick(16, True) or pick(1, True)
        style = pick(17) or pick(2) or "Regular"
        full = pick(4) or family
        ps = pick(6) or full
        weight = 400
        try:
            if "OS/2" in font:
                weight = getattr(font["OS/2"], "usWeightClass", 400) or 400
        except Exception:
            pass
        upem = int(basics.get("upem") or 1000)
        ascent = int(basics.get("ascent") or upem * 0.88)
        descent = int(basics.get("descent") or -upem * 0.12)
        glyph_count = int(basics.get("num_glyphs") or (font["maxp"].numGlyphs if "maxp" in font else 0))
        coverage, ratio = _build_coverage(cmap)
        is_cjk = ratio >= 0.55
        category, is_bold = _classify(f"{family} {full}", style, weight, is_cjk)
        stat = path.stat()
        return FontEntry(
            id=_make_id(str(path), index),
            path=str(path),
            index=index,
            family=family,
            family_local=family_cn,
            style=style,
            full_name=full,
            ps_name=ps,
            weight=int(weight),
            upem=upem,
            ascent=ascent,
            descent=-abs(descent),
            glyph_count=int(glyph_count),
            is_cjk=is_cjk,
            cjk_ratio=round(ratio, 4),
            category=category,
            is_bold=is_bold,
            is_variable=is_var,
            source=source,
            file_size=stat.st_size,
            mtime=stat.st_mtime,
            coverage=coverage,
        )
    except Exception:
        return None


class FontRegistry:
    def __init__(self) -> None:
        self.entries: dict[str, FontEntry] = {}
        self._by_path: dict[tuple[str, int], str] = {}
        self.loaded = False
        self.last_scan: float = 0.0
        self.scan_error: str = ""

    # ---------- 持久化 ----------
    def _load_cache(self) -> dict:
        f = config.FONT_CACHE_FILE
        if not f.exists():
            return {}
        try:
            with open(f, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return {}

    def _save_cache(self) -> None:
        data = {
            "scanned_at": self.last_scan,
            "fonts": [asdict(e) for e in self.entries.values()],
        }
        tmp = config.FONT_CACHE_FILE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        tmp.replace(config.FONT_CACHE_FILE)

    # ---------- 扫描 ----------
    def scan(self, force: bool = False) -> list[FontEntry]:
        cache = self._load_cache()
        cached: dict[tuple[str, int], dict] = {}
        for row in cache.get("fonts", []):
            try:
                cached[(os.path.normcase(row["path"]), int(row.get("index", 0)))] = row
            except Exception:
                continue

        files: list[tuple[Path, str]] = []
        for d in config.system_font_dirs():
            source = "user" if d == config.USER_FONT_DIR else "system"
            try:
                for p in d.rglob("*"):
                    if p.suffix.lower() in config.FONT_EXTENSIONS and p.is_file():
                        files.append((p, source))
            except Exception:
                continue

        entries: dict[str, FontEntry] = {}
        for path, source in files:
            try:
                stat = path.stat()
            except Exception:
                continue
            probe_key = (os.path.normcase(str(path)), 0)
            hit = cached.get(probe_key)
            if (
                hit
                and not force
                and hit.get("file_size") == stat.st_size
                and abs(hit.get("mtime", 0) - stat.st_mtime) < 0.001
            ):
                # 命中缓存：先放 0 号，其余子字体稍后按同一 mtime 补
                pass
            for index, font in _iter_sfnts(path):
                key = (os.path.normcase(str(path)), index)
                row = cached.get(key)
                if (
                    row
                    and not force
                    and row.get("file_size") == stat.st_size
                    and abs(row.get("mtime", 0) - stat.st_mtime) < 0.001
                ):
                    try:
                        entry = FontEntry(**{k: v for k, v in row.items() if k in FontEntry.__dataclass_fields__})
                        entries[entry.id] = entry
                        continue
                    except Exception:
                        pass
                entry = _describe(path, index, font, source)
                if entry:
                    entries[entry.id] = entry

        self.entries = entries
        self._by_path = {(os.path.normcase(e.path), e.index): e.id for e in entries.values()}
        self.loaded = True
        self.last_scan = time.time()
        try:
            self._save_cache()
        except Exception as exc:  # 缓存写入失败不影响使用
            self.scan_error = str(exc)
        return list(entries.values())

    def ensure_loaded(self) -> None:
        if not self.loaded:
            self.scan()

    def reload(self) -> None:
        self.entries.clear()
        self.loaded = False
        self.scan(force=True)

    # ---------- 查询 ----------
    def all(self) -> list[FontEntry]:
        self.ensure_loaded()
        return list(self.entries.values())

    def get(self, font_id: str) -> Optional[FontEntry]:
        self.ensure_loaded()
        return self.entries.get(font_id)

    def by_path(self, path: str, index: int = 0) -> Optional[FontEntry]:
        self.ensure_loaded()
        fid = self._by_path.get((os.path.normcase(path), index))
        return self.entries.get(fid) if fid else None

    def search(
        self,
        q: str = "",
        category: str = "",
        cjk_only: bool = False,
        limit: int = 400,
    ) -> list[FontEntry]:
        items = self.all()
        if cjk_only:
            items = [e for e in items if e.is_cjk]
        if category:
            items = [e for e in items if e.category == category]
        if q:
            needle = q.strip().lower()
            items = [
                e
                for e in items
                if needle in e.family.lower()
                or needle in e.family_local.lower()
                or needle in e.full_name.lower()
                or needle in e.ps_name.lower()
                or needle in Path(e.path).name.lower()
            ]
        items.sort(key=lambda e: (not e.is_cjk, CATEGORY_LABELS.get(e.category, ""), e.family.lower(), e.weight))
        return items[:limit]

    def cjk_fonts(self) -> list[FontEntry]:
        return [e for e in self.all() if e.is_cjk]

    def missing_chars(self, font: FontEntry, text: str) -> list[str]:
        seen: dict[str, None] = {}
        out: list[str] = []
        for ch in text:
            if ch in "\r\n\t ":
                continue
            if ch in seen:
                continue
            seen[ch] = None
            if not font.has_char(ch):
                out.append(ch)
        return out

    def resolve_chain(self, text: str, preferred: Iterable[str]) -> tuple[list[str], list[str]]:
        """给定文字，返回可用字体链（首选在前）与最终仍缺的字。"""
        self.ensure_loaded()
        ids: list[str] = []
        for fid in preferred:
            if fid and fid in self.entries and fid not in ids:
                ids.append(fid)
        missing: list[str] = []
        for ch in text:
            if ch in "\r\n\t " or ch in missing:
                continue
            if any(self.entries[i].has_char(ch) for i in ids if i in self.entries):
                continue
            missing.append(ch)
        chain: list[str] = []
        for ch in text:
            if ch in "\r\n\t ":
                continue
            for fid in ids:
                e = self.entries.get(fid)
                if e and e.has_char(ch):
                    if fid not in chain:
                        chain.append(fid)
                    break
        return chain, missing


registry = FontRegistry()
