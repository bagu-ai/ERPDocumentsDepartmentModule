r"""第④步 CoA（Certificate of Analysis）：两张记录表 → 一份英文 CoA。

移植自成分合规工作台 src/coa.py（2026-12-04），规则一字未改：

   · 模板 static/docx/coa.docx 是客户给的 HU-72164-2 那份版式：29 行 × 3 列，
     最后 6 行只有 2 格（第 2 格横向合并）；结构不动，只换「规格 / 结果」两列。
   · 只改动 25 处：表头 PRODUCT CODE / LOT NUMBER / DESCRIPTION，主表 24 格，
     页眉以下的日期/包装/署名照模板留。
   · 日期一律印成「20 Oct, 2026」；有效期 = 生产日期 + 365 天 - 1 天。
   · 压陷量规格随粒径走（2.8/3.0/3.5mm 三档），表里没有的粒径不猜。
   · 署名印英文（李国澳 → Guoao,Li）；模板里留的是上一批的名字，得换。

数值规则：结果两位小数；合格率去百分号；规格列「3.50±0.10mm,≥95.00」。
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta

from docx import Document
from docx.table import _Cell

_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# 行号 -> {列号: 字段名}。模板里这几行是活的，其余（微生物、重金属、
# 储存运输、公司名）保持模板原样不动。
ROW_FIELDS = {
    2: {1: "appearance", 2: "appearance_result"},
    3: {1: "odor", 2: "odor_result"},
    4: {2: "diameter_avg"},
    5: {1: "diameter_spec", 2: "diameter_rate"},
    6: {2: "click_avg"},
    7: {1: "click_spec", 2: "click_rate"},
    8: {1: "weight_spec", 2: "weight_result"},
    9: {1: "shape_spec", 2: "shape_result"},
    10: {1: "break_spec", 2: "break_result"},
    19: {1: "shelf_life"},
    20: {1: "retest"},
    21: {1: "mfg"},
    22: {1: "exp"},
    23: {1: "packaging"},
    26: {1: "issue"},
    28: {0: "lister", 1: "audit"},
}

# 表头上面那几行（标签原名：值）
HEAD_FIELDS = [
    ("PRODUCT CODE", "product_code"),
    ("LOT NUMBER", "lot"),
    ("DESCRIPTION", "description"),
]

# 模板里写死、不跟着两张表动的默认值：只在数据里没有时兜底用
DEFAULTS = {
    "appearance_result": "Conforms",
    "odor_result": "Conforms",
    "diameter_avg": "-",
    "click_avg": "-",
    "shelf_life": "365 Days",
    "weight_spec": "21.00±1.50",
    "shape_spec": "≥0.95",
    "break_spec": "1.22-1.97",
    "lister": "Guoao,Li",
    "audit": "Chunxue,Li",
}

# 压陷量（破裂距离）规格随粒径走（Specification for Capsule-PMI 三页）：
#   2.8mm 0.88-1.68 / 3.0mm 0.97-1.77 / 3.5mm 1.22-1.97
BREAK_SPEC = {"2.80": "0.88-1.68", "3.00": "0.97-1.77", "3.50": "1.22-1.97"}

# 中文名 → 英文名（CoA 是纯英文单子；工作台这份对照表在 msds.py 里）
_NAME_EN = {
    "李国澳": "Guoao,Li",
    "李春雪": "Chunxue,Li",
    "郭傲": "Guoao,Li",
}


def _txt(v):
    return "" if v is None else str(v).strip()


def num(v, dp=2):
    """1 7 . 5 0 7 -> 17.51；认不出来就原样返回（让格子空着也别乱印）。"""
    s = _txt(v).replace(",", ".")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return s
    try:
        return ("%." + str(dp) + "f") % round(float(m.group(0)), dp)
    except (TypeError, ValueError):
        return s


def pct(v, dp=2):
    """99.75% -> 99.75；97.00% -> 97.00。"""
    return num(_txt(v).replace("%", ""), dp)


def spec_num(v, unit="", rate=True, dp=2, limit=""):
    """「17±5N≥95%」这种一格两用 -> 17.00±5.00N,≥95.00。

    记录表里规格和合格线挤在一格里（压力值范围 / 粒径范围1），
    CoA 的规格列也正好一格放两句，中间用逗号隔开。
    """
    s = (_txt(v).replace("z", "≥").replace(">=", "≥")
         .replace("士", "±").replace("土", "±").replace("+-", "±"))
    if not s:
        return ""
    left, sep, right = s.partition("≥")
    left = re.sub(r"\s+", "", left).rstrip("%")
    m = re.search(r"^(\d+(?:\.\d+)?)±(\d+(?:\.\d+)?)(.*)$", left)
    if m:
        tail = re.sub(r"[^A-Za-z℃]", "", m.group(3) or "") or unit
        left = "%.2f±%.2f%s" % (float(m.group(1)), float(m.group(2)), tail)
    elif left and unit and not re.search(r"[A-Za-z℃]$", left):
        left += unit
    if not sep:
        if limit and "±" in left:
            return "%s,%s" % (left, limit)
        return left
    r = num(right, dp) if rate else _txt(right)
    if not r:
        return left
    return ("%s,≥%s" % (left, r)) if left else "≥%s" % r


def break_spec_for(v):
    """粒径 -> 压陷量规格：3.00mm -> 0.97-1.77、3.50±0.10mm -> 1.22-1.97。"""
    m = re.search(r"(\d+(?:\.\d+)?)", _txt(v))
    if not m:
        return ""
    try:
        return BREAK_SPEC.get("%.2f" % float(m.group(1)), "")
    except (TypeError, ValueError):
        return ""


def parse_day(v):
    """2026/10/20、2026-10-20、2026年10月20日、20 Oct, 2026 都认。"""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _txt(v)
    if not s:
        return None
    s2 = s.replace("年", "-").replace("月", "-").replace("日", "")
    m = re.search(r"(\d{4})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{1,2})", s2)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s*,?\s*(\d{4})", s)
    if m:
        try:
            mon = [x.lower() for x in _MON].index(m.group(2).lower()) + 1
            return date(int(m.group(3)), mon, int(m.group(1)))
        except (ValueError, IndexError):
            pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def fmt_day(v, default=""):
    """统一成 CoA 的写法：20 Oct, 2026（跟模板一致）。"""
    d = parse_day(v)
    if not d:
        return _txt(v) or default
    return "%02d %s, %d" % (d.day, _MON[d.month - 1], d.year)


def expiry_of(mfg, days=365):
    """有效期 = 生产日期 + 365 天 - 1 天（模板里 2026/10/20 -> 2027/10/19 就是这么算的）。"""
    d = parse_day(mfg)
    if not d:
        return ""
    return fmt_day(d + timedelta(days=int(days) - 1))


def _put_par(par, text):
    """整段文字换成 text：格式跟着第一个 run 走，多余的 run 删掉。"""
    runs = par.runs
    if not runs:
        par.add_run(text)
        return
    runs[0].text = text
    for r in runs[1:]:
        r._element.getparent().remove(r._element)


def _put_cell(cell, text):
    """格子里的文字换成 text，保留第一段与第一个 run 的格式。"""
    pars = cell.paragraphs
    if not pars:
        cell.text = text
        return
    _put_par(pars[0], text)
    for p in pars[1:]:
        p._element.getparent().remove(p._element)


def _real_cells(row):
    """表格一行的真格子：r23 起右边两格是横向合并的，row.cells 会把同一格重复两遍。"""
    return [_Cell(tc, row.table) for tc in row._tr.tc_lst]


def _template_limits(template):
    """模板规格格里自带的合格线：3.50±0.10mm,≥95.00 -> ≥95.00。"""
    limits = {}
    try:
        tb = Document(str(template)).tables[0]
        for ri, key in ((5, "diameter_spec"), (7, "click_spec")):
            if ri >= len(tb.rows):
                continue
            cells = _real_cells(tb.rows[ri])
            if len(cells) < 2:
                continue
            m = re.search(r"≥\s*\d+(?:\.\d+)?", _txt(cells[1].text))
            if m:
                limits[key] = m.group(0).replace(" ", "")
    except Exception:                                            # noqa: BLE001
        pass
    return limits


def _person_en(name):
    n = (name or "").strip()
    if not n or n.isascii():
        return n
    from ..text_en import name_en as _registered

    hit = _registered(n)
    if hit:
        return hit
    return _NAME_EN.get(n, n)


def normalize(data, template):
    """把进来的数据补齐成模板要的一整套值：缺的用模板默认值。"""
    d = dict(data or {})
    out = dict(DEFAULTS)
    for k, v in d.items():
        if _txt(v):
            out[k] = _txt(v)
    mfg = out.get("mfg") or out.get("manufacturing") or ""
    if mfg:
        out["mfg"] = fmt_day(mfg)
        if not out.get("exp"):
            out["exp"] = expiry_of(mfg, 365)
        out.setdefault("retest", out["mfg"])
    for k in ("retest", "exp", "issue"):
        if out.get(k):
            out[k] = fmt_day(out[k], out[k])
    # 签发日期空着就印今天——模板里留着的是上一批的日期，照抄比空着还糟
    if not out.get("issue"):
        out["issue"] = fmt_day(date.today())
    for k in ("diameter_avg", "click_avg", "weight_result", "break_result"):
        if out.get(k) and out[k] != "-":
            out[k] = num(out[k])
    for k in ("diameter_rate", "click_rate"):
        if out.get(k):
            out[k] = pct(out[k])
    if out.get("shape_result"):
        s = _txt(out["shape_result"])
        v = float(num(s)) if re.search(r"\d", s) else 0.0
        out["shape_result"] = num(v / 100.0 if v > 1.5 else v)
    limits = _template_limits(template)
    for key, unit, rate in (("click_spec", "N", True), ("diameter_spec", "mm", True)):
        if out.get(key):
            out[key] = spec_num(out[key], unit=unit, rate=rate, limit=limits.get(key, ""))
    for key, pre in (("lister", "Lister:"), ("audit", "Audit:")):
        v = _txt(out.get(key))
        v = re.sub(r"^(?:lister|audit)\s*[:：]\s*", "", v, flags=re.I)
        out[key] = pre + _person_en(v)
    pk = _txt(out.get("packaging"))
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|KG|Kg|公斤)", pk)
    if m and "bag" not in pk.lower():
        out["packaging"] = "Food grade bag %.1fkg capsules" % float(m.group(1))
    sl = _txt(out.get("shelf_life"))
    if sl:
        m = re.search(r"(\d+)\s*(?:days?|天)", sl, re.I)
        if m:
            out["shelf_life"] = "%d Days" % int(m.group(1))
        elif re.search(r"(?:one|1)\s*year|一年", sl, re.I):
            out["shelf_life"] = "365 Days"
        elif re.search(r"(?:two|2)\s*years?|两年", sl, re.I):
            out["shelf_life"] = "730 Days"
    for k in ("appearance", "odor", "description"):
        v = _txt(out.get(k))
        if v:
            from ..text_en import appearance_en as _app_en
            from ..text_en import has_cjk as _has_cjk

            if k == "appearance" and _has_cjk(v):
                converted = _app_en(v)
                if converted and not _has_cjk(converted):
                    v = converted
            out[k] = v[:1].upper() + v[1:]
    return out


def fill(template, data):
    """按 data 填模板。返回 (Document, 用到的一套值, 没认到的字段)。"""
    vals = normalize(data, template)
    doc = Document(str(template))
    used, missing = [], []
    for par in doc.paragraphs:
        t = " ".join((par.text or "").split())
        if not t:
            continue
        for label, key in HEAD_FIELDS:
            if t.upper().startswith(label):
                v = vals.get(key) or ""
                if not v:
                    missing.append(key)
                    break
                _put_par(par, "%s:%s" % (label, v) if key == "product_code" else "%s: %s" % (label, v))
                used.append(key)
                break
    if doc.tables:
        tb = doc.tables[0]
        for ri, cells in ROW_FIELDS.items():
            if ri >= len(tb.rows):
                continue
            row = _real_cells(tb.rows[ri])
            for ci, key in cells.items():
                if ci >= len(row):
                    continue
                v = _txt(vals.get(key))
                if not v:
                    missing.append(key)
                    continue
                _put_cell(row[ci], v)
                used.append(key)
    return doc, vals, missing
