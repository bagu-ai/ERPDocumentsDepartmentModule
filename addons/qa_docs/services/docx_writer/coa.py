r"""第④步 CoA（Certificate of Analysis）：记录表 → 一份英文 CoA。

移植自成分合规工作台 src/coa.py（2026-12-04），规则一字未改。
20.0.1.211.0 起不再按「第几行第几格」写死，而是认模板里印的那行标签：

  · 内置 static/docx/coa.docx 是客户给的 HU-72164-2 版式（29 行 × 3 列）；
  · 韩国-友民给的是 43 行 × 3 列的另一套版式（多「每公斤粒数」、两条粒径、
    Raw material Analysis 段里逐个成分列百分比，没有 Expiration Date 行）；
  · 两家标签甚至叫法不同（Qualified Rate Of Filter Additive Diameter /
    Qualified Rate of Diameter、Average Resistance To Click / Average
    Bursting Strength、Weights Of Each Capsule / Capsule Weight），
    所以规则表里同一语义挂多个写法，按标签文字落格 —— 新客户再来一套版式，
    只要标签是这些词，加一行规则就能用，不必再改一份代码。

  · 只改「规格 / 结果」两列与表头三行（PRODUCT CODE / LOT NUMBER /
    DESCRIPTION），微生物、重金属、储存运输、公司名照模板原样不动。
  · 日期一律印成「20 Oct, 2026」；有效期 = 生产日期 + 365 天 - 1 天。
  · 压陷量规格随粒径走（2.8/3.0/3.5mm 三档），表里没有的粒径不猜。
  · 署名印英文（李国澳 → Guoao,Li）；模板里留的是上一批的名字，得换。
  · 成分百分比（Gellan Gum Percentage 这类行）按成分表（第②步）算：
    壳层成分 / 壳层合计、香精成分 / 香精合计，两位小数带百分号。

数值规则：结果两位小数；合格率去百分号；规格列「3.50±0.10mm,≥95.00」。
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from docx import Document
from docx.table import _Cell

_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# 标签规则：正则 -> (第一次出现的落格表, 同一标签第二次出现的落格表)。
# 落格表里 0=标签列、1=规格列、-1=结果列；模板里有这行才落，没有就当没有这个字段。
# 顺序即优先级：先把「Qualified Rate of Diameter」这类窄的写前面，
# 免得被「Average Diameter」这类宽规则先吃掉。
LABEL_RULES = [
    (r"^appearance", {"appearance": 1, "appearance_result": -1}, None),
    (r"^odor", {"odor": 1, "odor_result": -1}, None),
    (r"^average diameter", {"diameter_avg": -1}, None),
    (r"^qualified rate of (?:filter additive )?diameter",
     {"diameter_spec": 1, "diameter_rate": -1},
     {"diameter_spec2": 1, "diameter_rate2": -1}),
    (r"^average (?:resistance to click|bursting strength)", {"click_avg": -1}, None),
    (r"^qualified rate of (?:resistance to click|bursting strength)",
     {"click_spec": 1, "click_rate": -1}, None),
    (r"^(?:weights of each capsule|capsule weight|weight of each capsule)",
     {"weight_spec": 1, "weight_result": -1}, None),
    (r"^number of capsules per kilogram", {"per_kg_spec": 1, "per_kg": -1}, None),
    (r"^shape ratio", {"shape_spec": 1, "shape_result": -1}, None),
    (r"^distance at breakage", {"break_spec": 1, "break_result": -1}, None),
    (r"^shelf life", {"shelf_life": 1}, None),
    (r"^retest", {"retest": 1}, None),
    (r"^manufacturing date", {"mfg": 1}, None),
    (r"^expiration date", {"exp": 1}, None),
    (r"^issue date", {"issue": 1}, None),
    (r"^standard packaging", {"packaging": 1}, None),
]

# 签名行：两家都是「Lister：Guoao,Li ‖ Audit：Chunxue,Li」占两格（中英文冒号都有）
_SIG_RE = re.compile(r"lister|audit", re.I)
_SIG_SPLIT = re.compile(r"^(?:lister|audit)\s*[:：]\s*", re.I)

# 老版式兜底：万一模板一行标签都没认出来（版式被换成别的写法），
# 还按内置 HU 那份的行号落格，总比整份空着强。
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
    "lister": "Guoao,Li",
    "audit": "Chunxue,Li",
}

# 这些字段只在模板里印着（每家写法还不一样），数据里没有就保持模板原样，
# 既不覆盖也不报缺——覆盖等于拿上一批的规格冒充这一批。
OPTIONAL_KEYS = {
    "weight_spec", "shape_spec", "break_spec", "per_kg_spec",
    "diameter_spec2", "diameter_rate2", "exp",
}

# 压陷量（破裂距离）规格随粒径走（Specification for Capsule-PMI 三页）：
#   2.8mm 0.88-1.68 / 3.0mm 0.97-1.77 / 3.5mm 1.22-1.97
BREAK_SPEC = {"2.80": "0.88-1.68", "3.00": "0.97-1.77", "3.50": "1.22-1.97"}

# 中文名 → 英文名（CoA 是纯英文单子；工作台这份对照表在 msds.py 里）
_NAME_EN = {
    "李国澳": "Guoao,Li",
    "李春雪": "Chunxue,Li",
    "郭傲": "Guoao,Li",
    "冯善巧": "Shanqiao,Feng",
    "杨连香": "Lianxiang,Yang",
    "张丽": "Li,Zhang",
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


def _norm_label(text):
    """标签归一：小写、全角括号转半角、空白压成一个空格。"""
    s0 = _txt(text).lower().replace("（", "(").replace("）", ")")
    return " ".join(s0.split())


def _open(src):
    """模板：给路径就读文件，给流（模板记录附件的字节）就直接读流。"""
    if hasattr(src, "tables"):
        return src
    if hasattr(src, "read"):
        try:
            src.seek(0)
        except Exception:                                        # noqa: BLE001
            pass
        return Document(src)
    return Document(str(src))


def _table_of(src):
    """模板可以是路径、流，也可以是已经打开的 Document。"""
    if src is None:
        return None
    if hasattr(src, "tables"):
        return src.tables[0] if src.tables else None
    try:
        d = _open(src)
    except Exception:                                            # noqa: BLE001
        return None
    return d.tables[0] if d.tables else None


def layout(table):
    """按模板里印的标签找落格位置：(字段 -> (行号, 格号), 签名行行号或 None)。

    同一标签出现两次（友民有两条粒径）第二次落 diameter_spec2 / diameter_rate2。
    """
    spots, seen, sig = {}, {}, None
    for ri, row in enumerate(table.rows):
        cells = _real_cells(row)
        if len(cells) < 2:
            continue
        label = _norm_label(cells[0].text)
        if not label:
            continue
        if sig is None and len(cells) == 2 and _SIG_RE.match(label):
            sig = ri
            continue
        for rx, first, second in LABEL_RULES:
            if not re.match(rx, label):
                continue
            seen[rx] = seen.get(rx, 0) + 1
            targets = first if seen[rx] == 1 else (second or {})
            for key, ci in targets.items():
                ci = len(cells) - 1 if ci < 0 else ci
                if ci >= len(cells):
                    continue
                spots.setdefault(key, (ri, ci))
            break
    return spots, sig


def _legacy_spots(table):
    """标签一个都没认出来时的兜底：按内置 HU 那份的行号落格。"""
    spots = {}
    for ri, cells in ROW_FIELDS.items():
        if ri >= len(table.rows):
            continue
        for ci, key in cells.items():
            spots.setdefault(key, (ri, ci))
    sig = 28 if len(table.rows) > 28 else None
    return {k: v for k, v in spots.items() if k not in ("lister", "audit")}, sig


def _template_limits(src):
    """模板规格格里自带的合格线：3.50±0.10mm,≥95.00 -> ≥95.00。"""
    limits = {}
    tb = _table_of(src)
    if tb is None:
        return limits
    spots, _sig = layout(tb)
    for key in ("diameter_spec", "diameter_spec2", "click_spec"):
        hit = spots.get(key)
        if not hit:
            continue
        ri, ci = hit
        try:
            m = re.search(r"≥\s*\d+(?:\.\d+)?", _real_cells(tb.rows[ri])[ci].text)
        except IndexError:
            continue
        if m:
            limits[key] = m.group(0).replace(" ", "")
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


def _pct_text(v):
    """成分百分比：0.48 -> 48.00%、"48.00%" 原样认。"""
    s0 = _txt(v)
    if not re.search(r"\d", s0):
        return s0
    return num(s0.replace("%", "")) + "%"


def _packaging_text(tpl_text, value):
    """包装那格照模板的措辞（bag / bottle 是客户版式的一部分），只换重量数字。"""
    t = " ".join((tpl_text or "").split())
    if not re.search(r"bag|bottle", t, re.I) or not re.search(r"kg", t, re.I):
        return value
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|KG|Kg|公斤)", _txt(value))
    if not m:
        return value
    old = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|KG|Kg)", t)
    if old:
        try:
            if abs(float(old.group(1)) - float(m.group(1))) < 1e-9:
                return t
        except ValueError:
            pass
    return re.sub(r"\d+(?:\.\d+)?\s*(?:kg|KG|Kg)", m.group(1) + "kg", t, count=1)


def _fill_components(table, comps):
    """「Gellan Gum Percentage」这类行：按成分名去成分表里找百分比。"""
    norm = {_norm_label(k).replace(" percentage", ""): v for k, v in comps.items()}
    squashed = {re.sub(r"[^a-z0-9]", "", k): v for k, v in norm.items()}
    hits = []
    for row in table.rows:
        cells = _real_cells(row)
        if len(cells) < 3:
            continue
        m = re.match(r"^(.*?)\s*percentage$", _norm_label(cells[0].text))
        if not m:
            continue
        key = m.group(1).strip()
        v = norm.get(key) or squashed.get(re.sub(r"[^a-z0-9]", "", key))
        if not v:
            continue
        _put_cell(cells[-1], _pct_text(v))
        hits.append(key)
    return hits


def normalize(data, template):
    """把进来的数据补齐成模板要的一整套值：缺的用模板默认值。"""
    d = dict(data or {})
    comps = d.pop("components", None) or {}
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
    for k in ("diameter_rate", "diameter_rate2", "click_rate"):
        if out.get(k):
            out[k] = pct(out[k])
    # 每公斤粒数：记录表里给了就用；没给按单粒重反算（1kg≈1e6mg，14.25mg -> 70175）
    if not out.get("per_kg"):
        m = re.search(r"\d+(?:\.\d+)?", _txt(out.get("weight_result")))
        if m:
            try:
                out["per_kg"] = "%d" % round(1000000.0 / float(m.group(0)))
            except (TypeError, ValueError, ZeroDivisionError):
                out["per_kg"] = ""
    if out.get("per_kg"):
        m = re.search(r"\d+", _txt(out["per_kg"]))
        out["per_kg"] = m.group(0) if m else ""
    if out.get("shape_result"):
        s0 = _txt(out["shape_result"])
        v = float(num(s0)) if re.search(r"\d", s0) else 0.0
        out["shape_result"] = num(v / 100.0 if v > 1.5 else v)
    limits = _template_limits(template)
    for key, unit, rate in (("click_spec", "N", True),
                            ("diameter_spec", "mm", True),
                            ("diameter_spec2", "mm", True)):
        if out.get(key):
            out[key] = spec_num(out[key], unit=unit, rate=rate, limit=limits.get(key, ""))
    for key, pre in (("lister", "Lister:"), ("audit", "Audit:")):
        v = _txt(out.get(key))
        v = _SIG_SPLIT.sub("", v)
        out[key] = pre + _person_en(v)
    pk = _txt(out.get("packaging"))
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|KG|Kg|公斤)", pk)
    if m and "bag" not in pk.lower() and "bottle" not in pk.lower():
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
    out["components"] = {_norm_label(k): v for k, v in comps.items() if _txt(v)}
    return out


def fill(template, data):
    """按 data 填模板。返回 (Document, 用到的一套值, 没认到的字段)。"""
    doc = _open(template)
    vals = normalize(data, doc)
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
    tb = doc.tables[0] if doc.tables else None
    if tb is not None:
        spots, sig = layout(tb)
        if not spots and sig is None:
            spots, sig = _legacy_spots(tb)
        for key in sorted(spots):
            ri, ci = spots[key]
            if ri >= len(tb.rows):
                continue
            cells = _real_cells(tb.rows[ri])
            if ci >= len(cells):
                continue
            v = _txt(vals.get(key))
            if not v:
                if key not in OPTIONAL_KEYS:
                    missing.append(key)
                continue
            if key == "packaging":
                v = _packaging_text(cells[ci].text, v)
            _put_cell(cells[ci], v)
            used.append(key)
        if sig is not None and sig < len(tb.rows):
            cells = _real_cells(tb.rows[sig])
            for ci, key in ((0, "lister"), (1, "audit")):
                if ci >= len(cells):
                    continue
                v = _txt(vals.get(key))
                if not v:
                    missing.append(key)
                    continue
                _put_cell(cells[ci], v)
                used.append(key)
        _fill_components(tb, vals.get("components") or {})
    return doc, vals, missing
