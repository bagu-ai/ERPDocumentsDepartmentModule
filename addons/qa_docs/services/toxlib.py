r"""第 11 / 12 部分的数：**先查 ECHA 卷宗，缺的再用公司毒理库补**。

口径（用户 2026-12-04 明确）：
  · 四份 MSDS（客户/海关 × 中/英）都走同一套规则，不再像工作台那样「海关版以库为准、
    客户版以 ECHA 为准」；
  · 顺序是 ECHA 优先：卷宗里有的数照卷宗；卷宗里没有（或这个 CAS 没有公开卷宗）的
    那一格，用 config 里那份「组分毒性库」补；
  · 两边都没有，留给 MSDS 写「无数据」。

库文件：@@data-samples/组分毒性库.csv@@（UTF-8 带 BOM，Excel 双击就能开）。
一行一个 CAS，六格：经口 / 经皮 / 吸入 / 鱼类 / 甲壳纲动物 / 藻类/水生植物。
"""

from __future__ import annotations

import csv
import io
import os

# 库里的六格 → 毒性记录里的键（echa.toxicity 用 oral_ch / oral_en 这套名字）
FIELDS = (
    ("oral", ("经口", "口服", "oral")),
    ("dermal", ("经皮", "dermal")),
    ("inhal", ("吸入", "inhal")),
    ("fish", ("鱼", "fish")),
    ("daph", ("甲壳", "水蚤", "daph")),
    ("algae", ("藻", "algae")),
)

_EMPTY = {"", "-", "—", "无", "无数据", "无数据。", "无资料", "n/a", "na", "no data"}

# 库里的值是中文写法（>2000mg/kg(鼠)）。英文那两份照同一批数印，只换种属。
_SPECIES_EN = (("小鼠", "Mouse"), ("大鼠", "Rat"), ("鼠", "Rat"),
               ("兔", "Rabbit"), ("身体重量", "body weight"))

_DEFAULT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data-samples", "组分毒性库.csv",
)


def to_en(value: str) -> str:
    """库里的中文值 → 英文写法（只换种属这几个词，数不动）。"""
    v = str(value or "")
    for cn, en in _SPECIES_EN:
        v = v.replace(cn, en)
    return v


def _kind(header: str) -> str:
    """表头这一列是哪一格（按关键词认，挪了位置也认得出）。"""
    t = (header or "").strip().lower()
    if not t:
        return ""
    for key, pats in FIELDS:
        if any(p in t for p in pats):
            return key
    return ""


def load(path: str | None = None) -> dict:
    """读库：CAS → {name, oral, dermal, inhal, fish, daph, algae, note}。

    文件不在、读不动，就当没有库（退回全按 ECHA），不报错——MSDS 不该因为一个
    可选数据文件打不开就跑不动。按列号读、不按名字读，并认「组分名里带英文逗号」的行。
    """
    path = path or _DEFAULT
    if not os.path.isfile(path):
        return {}
    try:
        with io.open(path, "r", encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
    except (OSError, csv.Error):
        return {}
    rows = [r for r in rows if any((c or "").strip() for c in r)]
    if len(rows) < 2:
        return {}
    head = [(c or "").strip() for c in rows[0]]
    n = len(head)
    cols = {i: _kind(h) for i, h in enumerate(head)}
    cas_idx = next((i for i, h in enumerate(head) if "cas" in h.lower() or i == 0), 0)
    name_idx = next((i for i, h in enumerate(head) if "名称" in h or "组分" in h), -1)
    note_idx = next((i for i, h in enumerate(head) if "备注" in h), -1)
    out = {}
    for row in rows[1:]:
        cells = [(c or "").strip() for c in row]
        if name_idx >= 0 and len(cells) > n:      # 名称里有英文逗号被拆开 → 拼回去
            extra = len(cells) - n
            cells = (cells[:name_idx]
                     + [",".join(cells[name_idx:name_idx + extra + 1])]
                     + cells[name_idx + extra + 1:])
        if len(cells) < n:
            cells += [""] * (n - len(cells))
        cas = cells[cas_idx] if cas_idx < len(cells) else ""
        if not cas:
            continue
        item = {"name": cells[name_idx] if name_idx >= 0 else "",
                "note": cells[note_idx] if note_idx >= 0 else ""}
        for i, key in cols.items():
            if key and i < len(cells):
                item[key] = cells[i]
        out[cas] = item
    return out


def _is_empty(v: str) -> bool:
    return (v or "").strip().lower() in _EMPTY


def merge(recs: dict, cases, lib: dict | None = None, lang: str = "ch"):
    """ECHA 优先、库补缺：返回（合并后的记录, 统计）。

    recs:  {cas: echa.toxicity(cas) 的结果}（可能缺几条）
    cases: 这一批要印的 CAS 列表（配方里出现的、去重后的顺序）
    lang:  "ch" 用 oral_ch， "en" 用 oral_en
    """
    lib = load() if lib is None else lib
    suffix = "_ch" if lang == "ch" else "_en"
    stat = {"cases": 0, "from_echa": 0, "from_lib": 0, "nodata": 0}
    out = {}
    for cas in cases:
        stat["cases"] += 1
        src = dict(recs.get(cas) or {})
        item = lib.get(cas) or {}
        rec = {}
        for key, _pats in FIELDS:
            v = str(src.get(key + suffix) or "").strip()
            if v:
                rec[key] = v
                stat["from_echa"] += 1
                continue
            lib_v = item.get(key) or ""
            if lib_v and not _is_empty(lib_v):
                rec[key] = lib_v if lang == "ch" else to_en(lib_v)
                stat["from_lib"] += 1
            else:
                stat["nodata"] += 1
        if rec:
            rec["ok"] = True
        out[cas] = rec
    return out, stat


def merge_records(recs: dict, cases, lib: dict | None = None) -> dict:
    """合成 msds.fill 要的原始记录：{cas: {oral_ch, oral_en, dermal_ch, …}}。

    口径与 merge 一样（ECHA 优先、库补缺），只是输出成「带 _ch/_en 后缀」的原始形状：
    ECHA 有哪一档就用它的中文/英文；ECHA 没有那一档，用库里的值（中文原样、
    英文换种属写法）。两边都没有就不写这个键，msds 会印「无数据」。
    """
    lib = load() if lib is None else lib
    out = {}
    for cas in cases:
        src = dict(recs.get(cas) or {})
        item = lib.get(cas) or {}
        rec = {}
        for key, _pats in FIELDS:
            v_ch = str(src.get(key + "_ch") or "").strip()
            v_en = str(src.get(key + "_en") or "").strip()
            if v_ch or v_en:
                if v_ch:
                    rec[key + "_ch"] = v_ch
                if v_en:
                    rec[key + "_en"] = v_en
                continue
            lib_v = item.get(key) or ""
            if lib_v and not _is_empty(lib_v):
                rec[key + "_ch"] = lib_v
                rec[key + "_en"] = to_en(lib_v)
        if rec:
            rec["ok"] = True
        out[cas] = rec
    return out


def merge_all(recs: dict, cases, lib: dict | None = None):
    """四份文件都要的同一套数：中英各一份（EN 值由 ECHA 的 _en 或库里换写法）。"""
    lib = load() if lib is None else lib
    ch, stat_ch = merge(recs, cases, lib=lib, lang="ch")
    en, stat_en = merge(recs, cases, lib=lib, lang="en")
    return ch, en, {"ch": stat_ch, "en": stat_en}
