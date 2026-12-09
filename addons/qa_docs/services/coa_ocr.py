r"""第④步前置：认那两张记录表（图一「胶囊检测记录表」、图二「标识管理记录表」）。

移植自成分合规工作台 src/coa_ocr.py（2026-12-04）：两张表都是「左标签、右数值」
的格子，所以不做整表还原——按标签找值：

  1. 先找写着标签的那块字（标签常被认缺一笔，比如「径均值（mm」少了「粒」，
     所以一个字段给几种写法）；
  2. 值的取法：同一行、在标签右边最近的那块；标签和值认成一整块时
     （「生产日期2026/10/20」「产品颜色：青绿色（同BY-0320）」）就地切开。

识别只用本地 PP-OCR（services/base_ocr.py），不联网、不上传。
"""

from __future__ import annotations

import difflib
import re

from . import base_ocr as ocr
from .docx_writer import coa

# 图一：胶囊检测记录表。左列是单粒重/压力/粒径，右列是粒径/颜色/粒形/人员。
LAB_FIELDS = [
    ("name", ["名称/编号", "名称"]),
    ("code", ["编号"]),
    ("mfg", ["生产日期"]),
    ("weight_10", ["10粒平均值", "10 粒平均值"]),
    ("weight_single", ["单粒平均值", "单粒平均"]),
    ("click_avg", ["压力值均值"]),
    ("click_rate", ["压力值合格率"]),
    ("click_spec", ["压力值范围"]),
    ("diameter_avg", ["粒径均值", "径均值"]),
    ("diameter_rate", ["粒径合格率", "径合格率", "拉径合格率"]),
    ("diameter_spec", ["粒径范围1", "粒径范围 1", "粒径范围"]),
    ("diameter_spec2", ["粒径范围2", "粒径范围 2"]),
    ("break_result", ["压陷量"]),
    ("shape_result", ["粒形"]),
    ("color", ["颜色"]),
    ("inspector", ["检测员"]),
    ("inspect_date", ["检测日期"]),
]

# 图二：标识管理记录表。
IDENT_FIELDS = [
    ("name", ["产品名称"]),
    ("code", ["产品编号"]),
    ("lot", ["生产批次"]),
    ("mfg", ["生产日期"]),
    ("pack_spec", ["小包装规格"]),
    ("color", ["产品颜色"]),
    ("carton_spec", ["箱包装规格"]),
    ("shelf_life", ["Shelf Life"]),
]

# 页面上那张可改的表：CoA 上的行 / 字段名 / 两张表上叫什么（顺序 = 文档从上到下）。
FIELDS = [
    ("product_code", "PRODUCT CODE", "产品编号"),
    ("lot", "LOT NUMBER", "生产批次"),
    ("description", "DESCRIPTION", "品名（香型 + 剂型）"),
    ("appearance", "Appearance (Visual)", "外观（颜色 + 剂型）"),
    ("odor", "Odor (Olfactory)", "气味"),
    ("click_avg", "Average Resistance To Click(N)", "压力值均值"),
    ("click_spec", "Resistance To Click · 规格列", "压力值范围"),
    ("click_rate", "Resistance To Click · 实测列", "压力值合格率%"),
    ("diameter_avg", "Average Diameter(mm)", "粒径均值"),
    ("diameter_spec", "Filter Additive Diameter · 规格列", "粒径范围1"),
    ("diameter_rate", "Filter Additive Diameter · 实测列", "粒径合格率%"),
    ("weight_result", "Weights Of Each Capsule(mg) · 实测", "10粒平均值"),
    ("per_kg", "Number of capsules per kilogram", "每公斤粒数"),
    ("diameter_spec2", "Qualified Rate of Diameter · 规格列（第二档）", "粒径范围2"),
    ("diameter_rate2", "Qualified Rate of Diameter · 实测列（第二档）", "粒径合格率%（第二档）"),
    ("shape_result", "Shape Ratio", "粒形"),
    ("break_spec", "Distance At Breakage(mm) · 规格列", "压陷量·规格列"),
    ("break_result", "Distance At Breakage(mm)", "压陷量"),
    ("mfg", "Manufacturing Date", "生产日期"),
    ("shelf_life", "Shelf Life", "保质期"),
    ("packaging", "Standard Packaging", "小包装规格"),
    ("issue", "Issue Date", "签发日期"),
    ("lister", "Lister", "制表人"),
    ("audit", "Audit", "审核人"),
]
FIELD_KEYS = tuple(k for k, _en, _cn in FIELDS)

# 这几格的值本来就是文字（颜色、检测员、品名…），没有数字也照收
_TEXT_KEYS = {"color", "inspector", "name", "shape_result", "pack_spec",
              "carton_spec", "shelf_life", "break_result"}

# 什么表：标题里带这几个字就认。
_TITLES = [("lab", ("胶囊检测记录表", "检测记录表")), ("ident", ("标识管理记录表", "标识管理"))]

# CoA 是英文的，颜色得换过来。长的先换（青绿色 要在 绿色 之前）。
_COLOR_EN = [
    ("青绿色", "Light green"), ("墨绿色", "Dark green"), ("深绿色", "Dark green"),
    ("浅绿色", "Light green"), ("翠绿色", "Emerald green"), ("黄绿色", "Yellow green"),
    ("绿色", "Green"), ("米白色", "Off-white"), ("乳白色", "Milky white"),
    ("白色", "White"), ("淡黄色", "Light yellow"), ("黄色", "Yellow"),
    ("橙色", "Orange"), ("红色", "Red"), ("蓝色", "Blue"), ("紫色", "Purple"),
    ("褐色", "Brown"), ("棕色", "Brown"), ("灰色", "Grey"), ("黑色", "Black"),
]

_LABEL_TAIL = re.compile(r"[：:]\s*$")
_PAREN = re.compile(r"[（(][^）)]*[）)]")
_HINT = re.compile(r"图\s*[一二三四1-9]")
_NUMISH = re.compile(r"^[\d\s.,%+\-±≥≤/]+$")
_FUZZY = 0.75
_DATE_RE = re.compile(r"\d{4}\s*[/.\-年]\s*\d{1,2}\s*[/.\-月]\s*\d{1,2}\s*日?")


def _norm(text) -> str:
    return ocr._norm(text)


def sheet_kind(tokens) -> str:
    """看标题认出是哪张表。"""
    head = " ".join(_norm(t.get("t")) for t in tokens[:40])
    for kind, words in _TITLES:
        if any(w in head for w in words):
            return kind
    return ""


def _tol(tokens) -> float:
    hs = sorted(t["h"] for t in tokens if t.get("h", 0) > 4) or [24.0]
    med = hs[len(hs) // 2]
    return max(14.0, 0.78 * med)


def _is_label_like(text: str) -> bool:
    """这块字像不像「标签」而不是「值」：以冒号结尾、或本身就是个字段名。"""
    t = text.strip()
    if not t:
        return True
    if _LABEL_TAIL.search(t):
        return True
    if re.search(r"(规格|批次|名称|日期|编号|颜色标识|数量|位置|备注)[：:]?$", t):
        return True
    return False


def _value_ok(text: str, allow_text: bool = False) -> bool:
    """这块字像不像「值」：带数字，或者就是几个英文词。"""
    t = (text or "").strip()
    if not t:
        return False
    if t[0] in "([（【":
        return False
    if re.search(r"\d", t):
        return True
    if allow_text and re.fullmatch(r"[\u4e00-\u9fa5（）()A-Za-z][\u4e00-\u9fa5A-Za-z0-9 ]{1,20}", t):
        return not _is_label_like(t)
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z .,/&+-]{2,}", t))


def _row_values(tokens, lab, tol, skip=(), allow_text: bool = False):
    """同一行、标签右边那些块字，从左到右排好。"""
    out = []
    for t in tokens:
        if t is lab or id(t) in skip:
            continue
        if abs(t["cy"] - lab["cy"]) > tol:
            continue
        if t["x0"] < lab["x1"] - 6:
            continue
        s = _norm(t["t"])
        if not _value_ok(s, allow_text) or _is_label_like(s):
            continue
        out.append(t)
    out.sort(key=lambda t: t["x0"])
    return out


def _right_of(tokens, lab, tol, skip=(), allow_text: bool = False):
    """同一行、在标签右边最近的那块字。"""
    vals = _row_values(tokens, lab, tol, skip=skip, allow_text=allow_text)
    return vals[0] if vals else None


def _clean_value(text: str) -> str:
    s = _norm(text)
    s = re.sub(r"^[：:、,，\s]+", "", s)
    s = re.sub(r"[\s]+$", "", s)
    if _NUMISH.match(s) and re.search(r"\d", s):
        s = re.sub(r"(?<=\d)[ \u3000]+(?=\d)", ".", s)
        s = s.replace(" ", "")
    return s


def _value_of_rest(rest: str) -> str:
    """标签和值粘成一块时，切掉标签剩下那段里先把「图1」这种号剔掉再判断。"""
    r = _HINT.sub("", _clean_value(rest))
    if re.fullmatch(r"\d", r):
        # 「粒径范围2」剔完只剩个「2」——那是表上标的号，不是值
        return ""
    if r and _value_ok(r) and not _is_label_like(r):
        return r
    return ""


def _label_pos(s: str, w: str) -> int:
    """标签在块字里的位置；原样找不到就按「差一个字也算」找，找不到 -1。"""
    pos = s.find(w)
    if pos >= 0:
        return pos
    if len(w) < 3 or len(s) < len(w):
        return -1
    if not re.search(r"\d", w) and re.search(r"\d", s):
        # 标签不带数字、块里却有数字：多半是「100粒平均值」被当成「粒径均值」
        return -1
    best, best_pos = 0.0, -1
    for i in range(0, len(s) - len(w) + 1):
        score = difflib.SequenceMatcher(None, s[i:i + len(w)], w).ratio()
        if score > best:
            best, best_pos = score, i
    return best_pos if best >= _FUZZY else -1


def find(tokens, label_words, tol, allow_text: bool = False):
    """按标签找值：返回 (值, 说明)。找不到就是 ("", 原因)。"""
    norms = [(t, _HINT.sub("", _norm(t.get("t")))) for t in tokens]
    cands = []
    for t, s in norms:
        for i, w in enumerate(label_words):
            if not w:
                continue
            pos = _label_pos(s, w)
            if pos >= 0:
                exact = 0 if s.find(w) >= 0 else 1
                cands.append((exact, i, -len(w), t, s, w, pos))
                break
    if not cands:
        return "", "没找到标签「%s」" % label_words[0]
    cands.sort(key=lambda c: (c[0], c[1], c[2], c[3]["cy"]))
    for _e, _i, _l, lab, s, w, pos in cands:
        rest = _value_of_rest(s[pos + len(w):])
        if rest:
            return rest, ""
        nxt = _right_of(tokens, lab, tol, allow_text=allow_text)
        if nxt is not None:
            return _clean_value(_norm(nxt["t"])), ""
    return "", "标签「%s」找到了，右边没认出值" % label_words[0]


def _date_in(text) -> str:
    m = _DATE_RE.search(_norm(text))
    return m.group(0) if m else ""


def _mfg_of(tokens, label_words, tol):
    """生产日期：先看标签那块自己带没带日期，再看同一行右边、左边，最后上下两行。"""
    norms = [(t, _norm(t.get("t"))) for t in tokens]
    cands = []
    for t, s in norms:
        for i, w in enumerate(label_words):
            if w and w in s:
                cands.append((i, t, s, w))
                break
    if not cands:
        return "", "没找到标签「%s」" % label_words[0]
    cands.sort(key=lambda c: (c[0], c[1]["cy"]))
    for _i, lab, s, w in cands:
        pos = s.find(w)
        tail = _date_in(s[pos + len(w):] if pos >= 0 else "")
        if tail:
            return tail, ""
        for t in sorted((x for x in tokens
                         if x is not lab and abs(x["cy"] - lab["cy"]) <= tol
                         and x["x0"] >= lab["x1"] - 6),
                        key=lambda x: x["x0"]):
            got = _date_in(t["t"])
            if got:
                return got, ""
        for t in sorted((x for x in tokens
                         if x is not lab and abs(x["cy"] - lab["cy"]) <= tol
                         and x["x1"] <= lab["x0"] + 6),
                        key=lambda x: -x["x1"]):
            got = _date_in(t["t"])
            if got:
                return got, ""
        near = {_date_in(t["t"]) for t in tokens
                if t is not lab and abs(t["cy"] - lab["cy"]) <= tol * 2}
        near.discard("")
        if len(near) == 1:
            return near.pop(), ""
    return "", "标签「%s」找到了，可整块都没认出日期" % label_words[0]


def _lab_name_code(tokens, tol) -> dict:
    """图一左上角「名称/编号」一格两值：Apple 在前、HU-72164-2 在后。"""
    for t in tokens:
        s = _norm(t.get("t"))
        if "名称" in s and "编号" in s:
            vals = _row_values(tokens, t, tol)
            out = {}
            if vals:
                out["name"] = _clean_value(_norm(vals[0]["t"]))
            if len(vals) > 1:
                out["code"] = _clean_value(_norm(vals[1]["t"]))
            return out
    return {}


def extract(tokens, kind: str = "") -> dict:
    """一块块字 → {字段: 值}，顺带记下哪些没认到。"""
    kind = kind or sheet_kind(tokens)
    spec = LAB_FIELDS if kind == "lab" else IDENT_FIELDS if kind == "ident" else []
    tol = _tol(tokens)
    raw: dict = {}
    notes: list = []
    if kind == "lab":
        raw.update(_lab_name_code(tokens, tol))
    for key, words in spec:
        if key in raw:
            continue
        if key == "mfg":                      # 日期单独认：实拍那张印在标签左边
            val, why = _mfg_of(tokens, words, tol)
        else:
            val, why = find(tokens, words, tol, allow_text=key in _TEXT_KEYS)
        if val:
            raw[key] = val
        elif why:
            notes.append("%s：%s" % (key, why))
    return {"sheet": kind, "raw": raw, "notes": notes,
            "text": [_norm(t.get("t")) for t in tokens if _norm(t.get("t"))]}


def read_tokens(tokens) -> dict:
    """一块块字 → {"sheet","raw","notes","text"}；认不出表名就返回空字段并说明。"""
    kind = sheet_kind(tokens)
    out = extract(tokens, kind)
    if not kind:
        out["notes"].insert(0, "没认出是哪张表（标题要能看到「胶囊检测记录表」或「标识管理记录表」）")
    return out


def color_en(text: str) -> str:
    """青绿色（同BY-0320）→ Light green。换不出来就留原文，别乱印。"""
    t = _PAREN.sub("", _norm(text or "")).strip()
    if not t:
        return ""
    for cn, en in _COLOR_EN:
        if cn in t:
            return en
    return t if t.isascii() else ""


def appearance_en(color: str, form: str = "capsule") -> str:
    """CoA 的 Appearance 那一格：Light green capsule。"""
    c = color_en(color)
    if not c:
        return ""
    return ("%s %s" % (c, form)).strip()


def _split_spec_rate(text):
    """「3.0±0.15mm=99.99%」这种一格两用：规格在前、合格率在后。"""
    s0 = _norm(text or "")
    if not s0:
        return "", ""
    m = re.search(r"[=＝]\s*(\d+(?:\.\d+)?)\s*%?", s0)
    if m:
        return s0[:m.start()].strip(" =＝,，"), m.group(1)
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", s0)
    if m and "±" in s0:
        return s0[:m.start()].strip(" ,，"), m.group(1)
    return s0, ""


def merge(lab: dict, ident: dict, flavor: str = "", form: str = "capsule",
          trace: dict | None = None, diameter: str = "") -> dict:
    """两张表的值合成 CoA 要的一套：图二管身份/包装/日期，图一管指标。"""
    a = dict((lab or {}).get("raw") or {})
    b = dict((ident or {}).get("raw") or {})
    tr = trace if trace is not None else {}
    out: dict = {}

    def pick(*ks):
        return next((v for v in ks if v), "")

    def put(key: str, val: str, src: str) -> None:
        if val:
            out[key] = val
            tr[key] = src

    code = pick(b.get("code"), a.get("code"))
    put("product_code", code, "ident" if b.get("code") else "lab")
    put("lot", pick(b.get("lot"), ""), "ident")
    put("mfg", pick(b.get("mfg"), a.get("mfg")), "ident" if b.get("mfg") else "lab")
    put("packaging", pick(b.get("pack_spec"), ""), "ident")
    flav = pick(flavor, a.get("name"), b.get("name"))
    flav = re.sub(r"\s*(胶囊|胶囊剂|capsule|flavor|香型|香)\s*$", "", flav, flags=re.I).strip()
    if flav:
        out["description"] = "%s %s" % (flav[:1].upper() + flav[1:], form.capitalize())
        out["odor"] = "Characteristic to %s" % (flav[:1].upper() + flav[1:])
        tr["description"] = tr["odor"] = "calc"
    put("appearance", appearance_en(pick(a.get("color"), b.get("color")), form), "calc")
    for k in ("click_avg", "click_rate", "click_spec",
              "diameter_avg", "diameter_rate", "diameter_spec",
              "break_result", "shape_result"):
        put(k, a.get(k) or "", "lab")
    spec2, rate2 = _split_spec_rate(a.get("diameter_spec2"))
    put("diameter_spec2", spec2, "lab")
    put("diameter_rate2", rate2, "lab")
    put("break_spec", coa.break_spec_for(pick(diameter, a.get("diameter_spec"))), "calc")
    put("weight_result", a.get("weight_single") or a.get("weight_10") or "", "lab")
    put("shelf_life", b.get("shelf_life") or "", "ident")
    return dict((k, v) for k, v in out.items() if v)


def build(lab: dict, ident: dict, flavor: str = "", sign: dict | None = None,
          form: str = "capsule", trace: dict | None = None, diameter: str = "") -> dict:
    """两张表的识别结果 → 可以直接交给 coa.fill 的一整套值。"""
    out = merge(lab, ident, flavor=flavor, form=form, trace=trace, diameter=diameter)
    sign = sign or {}
    by = (sign.get("by") or "").strip()
    if by:
        out["lister"] = by
    return out
