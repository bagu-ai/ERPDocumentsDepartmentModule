
# -*- coding: utf-8 -*-
"""成分 × 禁用清单 判定引擎（桌面版 src/normalize.py + src/matcher.py 的移植）。

纯函数 + 两个小类，不碰 Odoo：清单先从库里读出来建成 BanList，再逐行判定。
这样口径可以用离线脚本对着桌面版的旧输出校，Odoo 侧只负责装载与留痕。

刻意保持与桌面版一致的口径，因为它已经对着 2026-11-24 的真实输出校准过：
  1. CAS 号一致              → 命中
  2. 中文名归一化后完全一致  → 命中
  3. 英文名一致              → 命中
  4. 名称包含：只差位次号 → 命中；多出取代基/官能团 → 疑似；是盐或酯 → 疑似(重点关注)
  5. 高相似度(>=0.88)        → 疑似
与桌面版的唯一差别：同一个成分重复出现几行时，每一行都写自己的结论
（桌面版只把「像」标在该名字的首行，其余行写「不在名单里」，容易被当成没问题）。
"""
import re
import unicodedata
from difflib import SequenceMatcher

FUZZY_CUTOFF = 0.88
MIN_CONTAIN_LEN = 3

GREEK_MAP = {"甲位": "α", "乙位": "β", "丙位": "γ", "丁位": "δ",
             "阿尔法": "α", "贝塔": "β", "伽马": "γ", "德尔塔": "δ"}

PREFIX_PAT = re.compile(
    r"^(巴斯夫|奇华顿|芬美意|IFF|德之馨|高砂|长谷川|森馨|华宝|爱普|"
    r"天然|合成|食品级|工业级|进口|国产)\s*", re.I)

CAS_RE = re.compile(r"\b(\d{2,7}-\d{2}-\d)\b")

SYNONYMS = {
    "辛癸酸甘油三酯": ["MCT", "辛癸酸甘油酯", "中链甘油三酯"],
    "L-薄荷醇": ["L-薄荷脑", "巴斯夫L-薄荷脑", "巴斯夫L薄荷脑", "巴斯夫-薄荷脑",
                 "巴斯夫-L-薄荷脑", "巴斯夫-L薄荷脑", "左旋薄荷醇"],
    "D,L-薄荷醇": ["D,L-薄荷脑", "DL-薄荷醇", "dl-薄荷醇"],
    "N,2,3-三甲基-2-异丙基丁酰胺": ["WS-23", "WS23", "凉味剂WS-23"],
    "顺式-3-己烯-1-醇乙酸酯": ["乙酸叶醇酯", "乙酸顺-3-己烯酯", "3-己烯醇乙酸酯"],
    "4-羟基-2,5-二甲基-3(2H)呋喃酮": ["呋喃酮", "HDMF", "呋喃酮醇"],
    "β-二氢大马酮": ["乙位突厥酮", "二氢大马酮"],
    "β-大马酮": ["突厥烯酮", "大马酮"],
    "压榨柠檬油": ["柠檬油"], "压榨白柠檬油": ["白柠檬油"],
    "压榨圆柚油": ["圆柚油", "西柚油", "葡萄柚油"],
    "2,6-二甲基-5-庚烯醛": ["甜瓜醛", "西瓜醛"],
    "1,2-丙二醇": ["丙二醇", "PG", "丙二醇(PG)"],
    "八角茴香提取物及油": ["大茴香油"], "2-己烯醛": ["反-2-己烯醛"],
    "L-香芹酮": ["左旋香芹酮", "香芹酮", "l-香芹酮"],
    "反式-大茴香醚": ["大茴香脑"], "γ-壬内酯": ["椰子醛"], "杨梅醛": ["草莓醛"],
    "顺式-6-壬烯-1-醇": ["顺-6-壬烯醇"], "顺式-6-壬烯醛": ["顺-6-壬烯醛"],
    "中国肉桂皮油": ["桂皮油", "肉桂油"], "对甲氧基苯甲醛": ["大茴香醛"],
    "薄荷酰胺": ["WS-3", "WS3"], "甲基环戊烯醇酮": ["MCP"],
    "6-甲基-5-庚烯-2-酮": ["甲基庚烯酮"], "2-乙酰吡嗪": ["2-乙酰基吡嗪"],
    "香兰素1,2-丙二醇缩醛": ["香兰素PGA", "香兰素丙二醇缩醛"],
    "乙基香兰素1,2-丙二醇缩醛": ["乙基香兰素PGA", "乙基香兰素丙二醇缩醛"],
    "肉桂醛": ["桂醛"], "D,L-香茅醇": ["香茅醇", "dl-香茅醇"],
    "5-甲基-2-庚烯-4-酮": ["榛子酮"], "姜油": ["生姜油"],
    "棕榈酸": ["十六酸"], "棕榈酸乙酯": ["十六酸乙酯"], "桉树油": ["桉叶油"],
    "肉豆蔻酸": ["十四酸"], "氧化异佛尔酮": ["茶香酮", "氧化异氟尔酮"],
    "2-乙酰噻唑": ["2-乙酰基噻唑"], "月桂酸乙酯": ["十二酸乙酯"],
    "天竺葵油": ["香叶油"], "桃醛": ["桃醛(γ-十一烷内酯)", "γ-十一内酯"],
    "5-甲基-2-苯基-2-己烯醛": ["可卡醛"], "β-石竹烯": ["石竹烯"],
    "8-巯基薄荷酮": ["硫代薄荷酮"], "肉桂酸乙酯": ["桂酸乙酯"],
    "仙客来醛": ["兔耳草醛"], "4-甲基-5-羟乙基噻唑": ["硫噻唑"],
    "反-2-己烯醛丙二醇缩醛": ["反-2-己烯醛PGA"],
    "4,5-二甲基-3-羟基-2,5-二氢呋喃-2-酮": ["糖内酯"],
    "乙偶姻": ["3-羟基-2-丁酮"], "l-薄荷酮甘油缩酮": ["薄荷酮甘油缩酮"],
    "2-萘乙酮": ["乙位萘乙酮"], "三乙酸甘油酯": ["三醋酸甘油酯"],
    "乳酸-l-薄荷酯": ["乳酸薄荷酯"], "2,3-丁二酮": ["丁二酮"],
    "异丁酸肉桂酯": ["异丁酸桂酯"], "肉桂酸甲酯": ["桂酸甲酯"],
    "水杨酸乙酯": ["柳酸乙酯"], "乙酸肉桂酯": ["乙酸桂酯"],
    "2-羟基异佛尔酮": ["3,5,5-三甲基-1,2-环己二酮"],
    "反式-2-顺式-6-壬二烯醛": ["反-2-顺-6-壬二烯醛"], "乙酸": ["冰乙酸"],
    "2-己烯醇": ["反-2-己烯醇"], "乙基麦芽酚": ["乙基麦牙酚"],
}


def base_norm(text):
    if text is None:
        return ""
    s = unicodedata.normalize("NFKC", str(text))
    s = s.replace("\n", "").replace("\r", "").replace("\u3000", "")
    s = re.sub(r"\s+", "", s)
    s = s.replace("（", "(").replace("）", ")").replace("，", ",").replace("、", ",")
    s = s.replace("：", ":").replace("；", ";").replace("－", "-").replace("—", "-")
    s = re.sub(r"\(\s*\)", "", s)
    return s.strip()


def norm_name(text):
    s = base_norm(text)
    for cn, sym in GREEK_MAP.items():
        s = s.replace(cn, sym)
    for p in PREFIX_PAT.finditer(s):
        s = s[p.end():]
    s = s.replace("-", "").replace("_", "")
    s = re.sub(r"[()\[\]{}]", "", s)
    return s.lower()


def cas_valid(cas):
    if not cas:
        return False
    try:
        body, check = cas.rsplit("-", 1)
        digits = body.replace("-", "")
        total = sum((i + 1) * int(d) for i, d in enumerate(reversed(digits)))
        return total % 10 == int(check)
    except (ValueError, IndexError):
        return False


def norm_cas(text):
    if text is None:
        return ""
    m = CAS_RE.search(unicodedata.normalize("NFKC", str(text)))
    if not m:
        return ""
    cas = m.group(1)
    return cas if cas_valid(cas) else ""


_LIST_SPLIT = re.compile(r"[;、/]|,(?!\d)")


def _clean(p):
    p = p.strip(" .:：-")
    return re.sub(r"^第[一二三四五六七八九十]+[类部分]*", "", p)


def alias_variants(text):
    s = base_norm(text)
    if not s:
        return []
    out = []
    for m in re.finditer(r"\(([^()]*)\)", s):
        parts = [p for p in _LIST_SPLIT.split(m.group(1)) if p.strip()]
        if len(parts) < 2:
            continue
        for p in parts:
            if len(_clean(p)) >= 2:
                out.append(norm_name(p))
    body = re.sub(r"\([^()]*\)", "", s)
    for p in _LIST_SPLIT.split(body):
        p = _clean(p)
        if len(p) >= 2:
            out.append(norm_name(p))
    seen, uniq = set(), []
    for v in out:
        if v and v not in seen:
            seen.add(v)
            uniq.append(v)
    return uniq


_ALIAS = {}
for _canon_raw, _aliases in SYNONYMS.items():
    _c = norm_name(_canon_raw)
    _ALIAS[_c] = _c
    for _a in _aliases:
        _ALIAS[norm_name(_a)] = _c


def canon_name(text):
    n = norm_name(text)
    return _ALIAS.get(n, n)


class Entry(object):
    """清单里的一条（对应 qa.doc.banlist.line）。"""

    __slots__ = ("key", "source", "line_id", "name_cn", "name_en", "cas", "note", "ref")

    def __init__(self, key, source, line_id, name_cn="", name_en="", cas="", note="", ref=""):
        self.key = key
        self.source = source
        self.line_id = line_id
        self.name_cn = name_cn or ""
        self.name_en = name_en or ""
        self.cas = cas or ""
        self.note = note or ""
        self.ref = ref or ""

    @property
    def display(self):
        if self.name_cn:
            extra = "（%s）" % self.name_en if self.name_en else ""
            return self.name_cn + extra
        return self.cas

    @property
    def weight(self):
        """信息量：显示时优先用有名有姓的那条。"""
        return (1 if self.name_cn else 0) * 4 + (1 if self.name_en else 0) * 2 + (1 if self.cas else 0)


class BanList(object):
    def __init__(self, key, name):
        self.key = key
        self.name = name
        self.entries = []
        self.by_cas = {}
        self.by_name = {}
        self.by_en = {}
        self._by_first = {}

    def add(self, entry):
        self.entries.append(entry)
        if entry.cas:
            old = self.by_cas.get(entry.cas)
            if old is None or entry.weight > old.weight:
                self.by_cas[entry.cas] = entry
        if entry.name_cn:
            for variant in alias_variants(entry.name_cn):
                variant = canon_name(variant)
                if not variant:
                    continue
                old = self.by_name.get(variant)
                if old is None:
                    self.by_name[variant] = entry
                    self._by_first.setdefault(variant[0], []).append((variant, entry))
                elif entry.weight > old.weight:
                    self.by_name[variant] = entry
                    self._rebuild_one(variant, entry)
        if entry.name_en:
            en = norm_name(entry.name_en)
            if en:
                old = self.by_en.get(en)
                if old is None or entry.weight > old.weight:
                    self.by_en[en] = entry

    def _rebuild_one(self, variant, entry):
        bucket = self._by_first.setdefault(variant[0], [])
        for i, (v, _e) in enumerate(bucket):
            if v == variant:
                bucket[i] = (variant, entry)
                return
        bucket.append((variant, entry))

    def contains_hits(self, name_norm):
        if len(name_norm) < 3:
            return []
        out = []
        for ch in sorted(set(name_norm)):
            for variant, entry in self._by_first.get(ch, ()):
                if MIN_CONTAIN_LEN <= len(variant) < len(name_norm) and variant in name_norm:
                    out.append((variant, entry))
        return out


def _is_ester_or_salt(name, variant):
    idx = name.find(variant)
    while idx >= 0:
        right = name[idx + len(variant):]
        if right and right[-1] in "酯盐钠钾钙镁铵锌锂":
            return True
        idx = name.find(variant, idx + 1)
    return False


def _classify_contain(name, variant):
    best = ("derivative", 0.0)
    start = 0
    while True:
        idx = name.find(variant, start)
        if idx < 0:
            break
        start = idx + 1
        left, right = name[:idx], name[idx + len(variant):]
        cover = float(len(variant)) / float(len(name))
        if right:
            if best[1] == 0.0:
                best = ("derivative", cover)
            continue
        if not left or all(ch in "0123456789," for ch in left):
            return "same", cover
        if best[1] == 0.0:
            best = ("derivative", cover)
    return best


def _fuzzy(name_norm, bl):
    if len(name_norm) < 4:
        return None
    best = None
    for ch in set(name_norm):
        for variant, _entry in bl._by_first.get(ch, ()):
            if abs(len(variant) - len(name_norm)) > 4:
                continue
            sm = SequenceMatcher(None, name_norm, variant)
            if sm.quick_ratio() < FUZZY_CUTOFF:
                continue
            score = sm.ratio()
            if score >= FUZZY_CUTOFF and (best is None or score > best[1]):
                best = (variant, score)
    return best


WAY_SHORT = {"CAS 号一样": "CAS 号", "名字一模一样": "名字", "英文名一样": "英文名"}


def _basis_text(ways):
    if len(ways) == 1:
        return ways[0]
    labels = [WAY_SHORT.get(w, w) for w in ways]
    return "、".join(labels[:-1]) + "和%s都对上" % labels[-1]


def _entry_text(entry):
    if entry.name_cn:
        return entry.display
    return "CAS %s（名单无名称）" % entry.cas


class Verdict(object):
    """一个成分行对一份清单的结论。"""

    __slots__ = ("kind", "entry_display", "basis", "score", "reason", "severity", "entry_cas")

    def __init__(self, kind, entry_display="", basis="", score=0.0, reason="", severity="", entry_cas=""):
        self.kind = kind
        self.entry_display = entry_display
        self.basis = basis
        self.score = score
        self.reason = reason
        self.severity = severity
        self.entry_cas = entry_cas


def plan(name_cn, name_en, cas, bl):
    """一个成分（按 CAS+中文名+英文名 唯一化）对一份清单的判定。"""
    hits = []
    suspects = []
    ways = []

    def add(entry, basis):
        if basis not in ways:
            ways.append(basis)
        if not hits:
            hits.append(Verdict("hit", _entry_text(entry), _basis_text(ways), 1.0,
                                entry.note, "", entry.cas))
            return
        h = hits[0]
        if h.entry_cas and entry.cas and h.entry_cas != entry.cas:
            hits.append(Verdict("hit", _entry_text(entry), basis, 1.0, entry.note, "", entry.cas))
            return
        if entry.name_cn:
            h.entry_display = _entry_text(entry)
        h.basis = _basis_text(ways)

    cas_n = norm_cas(cas)
    if cas_n and cas_n in bl.by_cas:
        add(bl.by_cas[cas_n], "CAS 号一样")

    name_norm = canon_name(name_cn)
    if name_norm and name_norm in bl.by_name:
        add(bl.by_name[name_norm], "名字一模一样")

    en_norm = norm_name(name_en) if name_en else ""
    if en_norm and en_norm in bl.by_en:
        add(bl.by_en[en_norm], "英文名一样")

    if not hits and name_norm:
        for variant, entry in bl.contains_hits(name_norm):
            kind, cover = _classify_contain(name_norm, variant)
            if kind == "same":
                note = (entry.note + "；" if entry.note else "") + "成分名含「%s」，仅位次号不同" % variant
                hits.append(Verdict("hit", _entry_text(entry), "名字里包含，只差位次号", 1.0, note, "", entry.cas))
            else:
                ester = _is_ester_or_salt(name_norm, variant)
                if ester:
                    reason = ("这是「%s」的盐或酯。法规禁一条物质时常写「及其盐、酯」，"
                              "监管上一块儿算，建议当禁用处理" % entry.display)
                else:
                    reason = ("名字里有「%s」，但多了几个字，多半是另一种东西；"
                              "拿不准，请对照名单确认" % entry.display)
                suspects.append(Verdict("suspect", entry.display, "名字包含", round(cover, 3), reason,
                                        "重点关注" if ester else "常规", entry.cas))

    if not hits:
        fuzzy = _fuzzy(name_norm, bl)
        if fuzzy:
            variant, score = fuzzy
            suspects.append(Verdict("suspect", variant, "高相似度", round(score, 3),
                                    "名字跟名单上「%s」几乎一样，只差一点，请人工确认" % variant,
                                    "常规", ""))
    return hits, suspects


def new_key(name_cn, name_en, cas):
    return (norm_cas(cas), canon_name(name_cn), norm_name(name_en) if name_en else "")


class Screen(object):
    """一次核对：把成分行逐条判过去，同名只算一次。"""

    def __init__(self, lists):
        self.lists = lists          # {key: BanList}
        self._cache = {}

    def verdict(self, list_key, name_cn, name_en, cas):
        key = (list_key, new_key(name_cn, name_en, cas))
        got = self._cache.get(key)
        if got is None:
            got = self._cache[key] = plan(name_cn, name_en, cas, self.lists[list_key])
        return got
