r"""第⑤步 TDS（Technical Data Sheet）：客户版 / 海关版各一份。

移植自成分合规工作台 src/tds.py（2026-12-04），规则一字未改：

  1. 标题「technical data sheet of <香型>」与「LOT NUMBER: <批号>」
  2. 表头 Name（香型）/ PRODUCT number（编号）
  3. 质检那 12 行：按项目名跟 CoA 对，多的删、少的照最后一行克隆
  4. 六段说明里「providing tastes of <香型> favours」的香型
  5. 「Product ingredients」那一段组分：行数照配方增减，格式照第一行克隆
  6. 页眉「Date:」跟着 CoA 签发日期走（模板里留着的是上一批的日子）

组分写「approx.6.253%」，三位小数；两份各自 100.000%。

要的东西只有两样：一份 CoA（读编号/批号/质检/签发日）+ 组分清单
（基础料 + 配方，英文名，成品占比）。CoA 那份由④出，或客户给的那份直接拖进来。
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from docx import Document
from docx.oxml.ns import qn

MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# CoA 里描述那一行的剂型后缀：Apple Capsule → Apple
FORM_WORDS = (
    "capsule", "capsules", "softgel", "soft gel", "softgelatin",
    "pellet", "pellets", "bead", "beads", "granule", "granules",
    "powder", "liquid", "tablet", "filter", "flavor", "flavour",
    "胶囊", "软胶囊", "爆珠", "微胶囊", "香精", "颗粒", "粉末", "液体",
)
# CoA 里那三列的抬头，逐行比对时不算质检行
HEADER_WORDS = ("project", "specification", "specifications", "result",
                "项目", "规格", "实测", "检测结果")


class TdsError(ValueError):
    """这份模板/这份 CoA 填不了。"""


@dataclass
class Coa:
    """从 CoA 里能读出来的东西：编号、批号、香型、质检行、签发日期。"""

    product_code: str = ""
    lot: str = ""
    description: str = ""
    flavor: str = ""
    qc: list = field(default_factory=list)   # [(项目, 规格, 实测)]
    issue: str = ""
    warnings: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.product_code and self.lot and self.flavor and self.qc)


@dataclass
class TdsResult:
    flavor: str = ""
    lot: str = ""
    product_code: str = ""
    qc_rows: int = 0
    ing_rows: int = 0
    tpl_ing_rows: int = 0
    ing_total: float = 0.0
    taste_fixed: int = 0
    header_date: str = ""
    warnings: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "flavor": self.flavor, "lot": self.lot, "product_code": self.product_code,
            "qc_rows": self.qc_rows, "ing_rows": self.ing_rows,
            "tpl_ing_rows": self.tpl_ing_rows, "ing_total": self.ing_total,
            "taste_fixed": self.taste_fixed, "header_date": self.header_date,
            "warnings": list(self.warnings),
        }


def _norm(s) -> str:
    return re.sub(r"\s+", " ", str("" if s is None else s)).strip()


def _key(s) -> str:
    return re.sub(r"\s+", "", str("" if s is None else s)).lower()


def _tc_text(tc) -> str:
    return "".join(t.text or "" for t in tc.iter(qn("w:t")))


def _trs(tbl) -> list:
    return list(tbl._tbl.tr_lst)


def _tcs(tr) -> list:
    return tr.findall(qn("w:tc"))


def parse_day(v):
    """2026/10/20、2026-10-20、2026年10月20日、20 Oct, 2026 都认。"""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _norm(v)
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
            return date(int(m.group(3)), [x.lower() for x in MON].index(m.group(2).lower()) + 1,
                        int(m.group(1)))
        except (ValueError, IndexError):
            pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def flavor_en(desc: str) -> str:
    """「Apple Capsule」→「Apple」：去掉剂型和前面的编号，只留香型那个词。"""
    text = _norm(desc)
    text = re.sub(r"^[A-Z]{2,}[-—\s]*\d[\w\-./]*\s*", "", text)
    low = text.lower()
    for word in sorted(FORM_WORDS, key=len, reverse=True):
        if low.endswith(word):
            text = text[: len(text) - len(word)].strip(" -_—,")
            low = text.lower()
    return text.strip()


def parse_coa(path) -> Coa:
    """读 CoA：编号/批号/描述各一行；质检在表里（项目/规格/实测 三列都有字才算）。"""
    doc = Document(str(path))
    coa = Coa()
    pat = re.compile(r"(?i)^\s*(PRODUCT\s*CODE|LOT\s*NUMBER|DESCRIPTION)\s*[:：]\s*(.*)$")
    for p in doc.paragraphs:
        m = pat.match(p.text)
        if not m:
            continue
        label = m.group(1).upper().replace(" ", "")
        value = m.group(2).strip()
        if not value:
            continue
        if label == "PRODUCTCODE":
            coa.product_code = coa.product_code or value
        elif label == "LOTNUMBER":
            coa.lot = coa.lot or value
        else:
            coa.description = coa.description or value
    coa.flavor = flavor_en(coa.description)

    heads = {_key(w) for w in HEADER_WORDS}
    for tbl in doc.tables:
        for tr in _trs(tbl):
            tcs = _tcs(tr)
            if len(tcs) != 3:
                continue
            cells = [_norm(_tc_text(tc)) for tc in tcs]
            if not all(cells):
                continue
            if any(_key(c) in heads for c in cells[:2]):
                continue
            coa.qc.append((cells[0], cells[1], cells[2]))

    for tbl in doc.tables:
        for tr in _trs(tbl):
            tcs = _tcs(tr)
            if len(tcs) < 2 or _key(_tc_text(tcs[0])) != "issuedate":
                continue
            coa.issue = _norm(_tc_text(tcs[1]))
            break
        if coa.issue:
            break

    if not coa.product_code:
        coa.warnings.append("CoA 里没读到 PRODUCT CODE")
    if not coa.lot:
        coa.warnings.append("CoA 里没读到 LOT NUMBER")
    if not coa.flavor:
        coa.warnings.append("CoA 里没读到 DESCRIPTION（香型）")
    if not coa.qc:
        coa.warnings.append("CoA 里没读到质检行（项目 / 规格 / 实测 三列都有字的那种）")
    return coa


def _set_tc(tc, text: str) -> None:
    """改一个单元格的字，留第一段的第一个 run（字体字号都还在）。"""
    paras = tc.findall(qn("w:p"))
    if not paras:
        return
    runs = list(paras[0].iter(qn("w:r")))
    if runs:
        texts = list(runs[0].iter(qn("w:t")))
        if not texts:
            el = runs[0].makeelement(qn("w:t"), {})
            runs[0].append(el)
            texts = [el]
        texts[0].text = text
        texts[0].set(qn("xml:space"), "preserve")
        for t in texts[1:]:
            t.text = ""
        for r in runs[1:]:
            r.getparent().remove(r)
    else:
        raise TdsError("这个格子里没有可写的文字片段")


def _find_table(doc):
    """TDS 那张主表：既有 SPECIFICATION 抬头，又有 Product ingredients 那一段。"""
    for tbl in doc.tables:
        text = _key("".join(_tc_text(tc) for tr in _trs(tbl) for tc in _tcs(tr)))
        if "productingredients" in text and "specification" in text:
            return tbl
    return None


def _set_title(doc, flavor: str) -> bool:
    for p in doc.paragraphs:
        if not _norm(p.text).lower().startswith("technical data sheet of"):
            continue
        runs = p.runs
        if not runs:
            p.add_run("technical data sheet of " + flavor)
            return True
        head = runs[0].text or ""
        runs[0].text = head if head.endswith(" ") else head.rstrip() + " "
        if len(runs) > 1:
            runs[1].text = flavor
            for r in runs[2:]:
                r.text = ""
        else:
            runs[0].text = "technical data sheet of " + flavor
        return True
    return False


def tds_day(v) -> str:
    """CoA 的签发日期（27 Nov, 2026）→ TDS 页眉的写法（Nov 27,2026）。"""
    d = parse_day(v)
    if not d:
        return _norm(v)
    return "%s %d,%d" % (MON[d.month - 1], d.day, d.year)


def _set_header_date(doc, when: str) -> bool:
    for sec in doc.sections:
        for tbl in sec.header.tables:
            for tr in _trs(tbl):
                for tc in _tcs(tr):
                    if not re.match(r"(?i)\s*date\s*[:：]", _tc_text(tc)):
                        continue
                    _set_tc(tc, "Date:" + when)
                    return True
    return False


def _set_lot(doc, lot: str) -> bool:
    for p in doc.paragraphs:
        if not _key(p.text).startswith("lotnumber"):
            continue
        runs = p.runs
        idx = next((i for i, r in enumerate(runs) if "lot" in _key(r.text)), None)
        if idx is None or not runs:
            if runs:
                runs[-1].text = lot
            else:
                p.add_run("LOT NUMBER: " + lot)
            return True
        tail = [i for i in range(idx + 1, len(runs)) if _norm(runs[i].text)]
        if tail:
            runs[tail[0]].text = lot
            for i in tail[1:]:
                runs[i].text = ""
        else:
            p.add_run(lot)
        return True
    return False


_TASTE_RE = re.compile(r"(providing\s+tastes\s+of\s+)(.+?)(?=\s+favou?rs)", re.I)


def _set_taste(doc, flavor: str) -> int:
    n = 0
    for tbl in doc.tables:
        for tr in _trs(tbl):
            tcs = _tcs(tr)
            if len(tcs) != 1:
                continue
            text = _tc_text(tcs[0])
            m = _TASTE_RE.search(text)
            if not m:
                continue
            _set_tc(tcs[0], text[: m.start(2)] + flavor + text[m.end(2):])
            n += 1
    return n


def fill(template, items, coa, flavor: str = "", code: str = ""):
    """照模板填一份 TDS。items = [(英文名, 成品占比%)]。返回 (Document, TdsResult)。"""
    ing = [(str(n).strip(), float(v)) for n, v in (items or []) if str(n).strip()]
    if not ing:
        raise TdsError("组分一行都没有：第②步的基础料与第①步的配方至少要有一行")

    flavor = str(flavor or "").strip() or coa.flavor
    code = str(code or "").strip() or coa.product_code
    doc = Document(template if hasattr(template, "read") else str(template))
    res = TdsResult(flavor=flavor, lot=coa.lot, product_code=code)

    if not _set_title(doc, flavor):
        raise TdsError("模板里找不到「technical data sheet of …」那一行标题")
    if not _set_lot(doc, coa.lot):
        raise TdsError("模板里找不到「LOT NUMBER: …」那一行")
    res.header_date = tds_day(coa.issue) or tds_day(date.today().isoformat())
    if not _set_header_date(doc, res.header_date):
        res.warnings.append("模板页眉里没找到「Date:」那格，日期没能换成本批的")
    res.taste_fixed = _set_taste(doc, flavor)

    tbl = _find_table(doc)
    if tbl is None:
        raise TdsError("模板里找不到那张主表（要有 SPECIFICATION 抬头和 Product ingredients 那一段）")

    # 表头：Name / PRODUCT number
    got = {"name": False, "code": False}
    for tr in _trs(tbl):
        tcs = _tcs(tr)
        if len(tcs) != 2:
            continue
        label = _key(_tc_text(tcs[0]))
        if label == "name":
            _set_tc(tcs[1], flavor)
            got["name"] = True
        elif label.startswith("productnumber"):
            _set_tc(tcs[1], code)
            got["code"] = True
    miss = [n for k, n in (("name", "Name"), ("code", "PRODUCT number")) if not got[k]]
    if miss:
        raise TdsError("模板里找不到「" + "」「".join(miss) + "」这两格")

    # 质检行：按项目名对上；CoA 多的照最后一行克隆、CoA 没有的旧行删掉
    heads = {_key(w) for w in HEADER_WORDS}
    qc_trs = []
    for tr in _trs(tbl):
        tcs = _tcs(tr)
        if len(tcs) == 1:
            if qc_trs:
                break
            continue
        if len(tcs) == 3 and _key(_tc_text(tcs[0])) not in heads:
            qc_trs.append(tr)
    if not qc_trs:
        raise TdsError("模板里找不到质检表（PROJECT / SPECIFICATION / RESULT 那几行）")
    proto_qc = copy.deepcopy(qc_trs[-1])
    pool = {}
    for tr in qc_trs:
        pool.setdefault(_key(_tc_text(_tcs(tr)[0])), tr)
    last = qc_trs[-1]
    added, dropped = [], []
    for proj, spec, result in coa.qc:
        tr = pool.pop(_key(proj), None)
        if tr is None:
            tr = copy.deepcopy(proto_qc)
            last.addnext(tr)
            _set_tc(_tcs(tr)[0], proj)
            added.append(proj)
        tcs = _tcs(tr)
        _set_tc(tcs[1], spec)
        _set_tc(tcs[2], result)
        last = tr
        res.qc_rows += 1
    for tr in pool.values():
        dropped.append(_norm(_tc_text(_tcs(tr)[0])))
        tr.getparent().remove(tr)
    if added:
        res.warnings.append("模板里没有这几项、照 CoA 补上了：" + "、".join(added))
    if dropped:
        res.warnings.append("这几项 CoA 里没有、模板里的旧行删掉了：" + "、".join(dropped))

    # 组分那段：照第一行克隆，行数按配方来
    head = None
    for tr in _trs(tbl):
        tcs = _tcs(tr)
        if len(tcs) == 1 and _key(_tc_text(tcs[0])) == "productingredients":
            head = tr
            break
    if head is None:
        raise TdsError("模板里找不到「Product ingredients」那一行")
    old = []
    cur = head.getnext()
    while cur is not None and cur.tag == head.tag and len(_tcs(cur)) == 2:
        old.append(cur)
        cur = cur.getnext()
    if not old:
        raise TdsError("模板里「Product ingredients」下面没有现成的成分行，没法照它的格式加行")
    res.tpl_ing_rows = len(old)
    proto = copy.deepcopy(old[0])
    for tr in old:
        tbl._tbl.remove(tr)

    anchor = head
    for name, pct in ing:
        clone = copy.deepcopy(proto)
        tcs = _tcs(clone)
        _set_tc(tcs[0], name)
        _set_tc(tcs[1], "approx.%.3f%%" % pct)
        anchor.addnext(clone)
        anchor = clone
        res.ing_rows += 1

    res.ing_total = round(sum(v for _n, v in ing), 3)
    if abs(res.ing_total - 100.0) > 0.05:
        res.warnings.append(
            "组分合计 %.3f%%，不是 100%%——基础料和香精那两段有一边没配齐" % res.ing_total
        )
    return doc, res
