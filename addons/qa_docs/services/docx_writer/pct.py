"""产品成分分析表（PCT）写入器：把配方填进固定版式的两份 docx。

移植自成分合规工作台 src/fill_form.py（2026-12-03），行为逐条对齐：

  表0 产品标识：只换每次都变的那四项——商品名或俗名 / 香型 / 粒径 / 单粒重；
  表1 成分组成：基础料那几行照模板保留（琼脂/洁冷胶/色素，合计 10%），
                香精那一段整套换成当前配方的成分，逐行写
                主要成分 / 英文名称 / 浓度% / CAS号；
  页眉：写「编码：PCT-<编号>-<生产日期>-<批次>-KH|HG」。

浓度直接取配方里的「成品 %」（已乘过投放率），不重算——重算一次就可能和 Excel
差一点点，两处对不上时没人知道该信哪边。
"""

from __future__ import annotations

import copy
import io
import re
from dataclasses import dataclass, field

from docx import Document
from docx.table import _Row

from . import cells, naming

# 基础料的名称词表：命中这些名字的行视为「保留不动」（色素按产品变，由模板承载）。
BASE_MATERIALS = (
    "琼脂",
    "洁冷胶",
    "结冷胶",
    "二氧化硅",
    "亮蓝",
    "柠檬黄",
    "苋菜红",
    "日落黄",
    "胭脂红",
    "诱惑红",
    "靛蓝",
    "赤藓红",
    "二氧化钛",
)

# 校验容差：基础料合计应约等于 10，香精成分合计应约等于 90
TOLERANCE = 0.05

# 表0「产品标识」里每次都要换的四项：ident 的键 → 模板里的标签文字
IDENT_FIELDS = (
    ("product", "商品名或俗名"),
    ("flavor", "香型"),
    ("diameter", "粒径"),
    ("weight", "单粒重"),
)


class PctError(ValueError):
    """这份模板填不了（结构不对、格找不到、一行成分都没有）。"""


@dataclass
class FormRow:
    name_cn: str
    name_en: str
    ratio: float
    cas: str


@dataclass
class FillResult:
    product: str
    base_total: float
    flavor_total: float
    rows: int
    base_n: int
    base_rows: list = field(default_factory=list)   # 基础料那几行（照模板或页面填的）
    warnings: list = field(default_factory=list)

    @property
    def grand_total(self) -> float:
        return round(self.base_total + self.flavor_total, 3)

    def as_dict(self) -> dict:
        return {
            "product": self.product,
            "base_total": self.base_total,
            "flavor_total": self.flavor_total,
            "grand_total": self.grand_total,
            "rows": self.rows,
            "base_n": self.base_n,
            "base_rows": [[r.name_cn, r.name_en, r.ratio, r.cas] for r in self.base_rows],
            "warnings": list(self.warnings),
        }


# ------------------------------------------------------------------ 单粒重 / 粒径

SIZE_WEIGHT = (("3.50", "21.00±1.50"), ("3.00", "13.50±1.50"))


def size_key(text) -> str:
    """「3.50mm」「3.5 mm」「3.50」→「3.50」；读不出数就是空串。"""
    m = re.search(r"\d+(?:\.\d+)?", str(text or ""))
    try:
        return "%.2f" % float(m.group(0)) if m else ""
    except ValueError:
        return ""


def weight_key(text) -> str:
    """「21.00±1.50mg」「21±1.5」→「21.00±1.50」；读不出就是空串。"""
    s = re.sub(r"\s+", "", str(text or ""))
    nums = re.findall(r"\d+(?:\.\d+)?", s)
    if not nums:
        return ""
    if ("±" in s or "+-" in s) and len(nums) >= 2:
        return "%.2f±%.2f" % (float(nums[0]), float(nums[1]))
    return "%.2f" % float(nums[0])


def flavor_text(text) -> str:
    """「Apple 香」→「Apple香」：香型末尾那个「香」不跟空格。

    工作台是从品名推香型的（fill_form.flavor_from_product：去掉编号与「胶囊」后
    直接补「香」，中间不留空格），所以表上印的是「Apple香」。库里人手填可能带空格，
    打印前收一下，两边才是同一张纸。
    """
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if not s:
        return ""
    return re.sub(r"\s*香$", "香", s)


def weight_with_unit(text) -> str:
    """「13.50±1.50」→「13.50±1.50mg」；已经带 mg 的不重复加。"""
    v = str(text or "").strip()
    if not v:
        return ""
    if re.search(r"mg\s*$", v, re.I):
        return v
    return v + "mg"


def pair_weight_for_size(text) -> str:
    """粒径 → 单粒重（3.50mm → 21.00±1.50）。表里没有就返回空串——不猜。"""
    k = size_key(text)
    for size, weight in SIZE_WEIGHT:
        if k and k == size_key(size):
            return weight
    return ""


def pair_size_for_weight(text) -> str:
    """单粒重 → 粒径（21.00±1.50 → 3.50mm）。表里没有就返回空串。"""
    k = weight_key(text)
    for size, weight in SIZE_WEIGHT:
        if k and k == weight_key(weight):
            return size + "mm"
    return ""


# ------------------------------------------------------------------ 产品标识

def write_ident(doc, ident: dict) -> list:
    """把那四项换成本次的；返回没找到的那几格（空 = 全都写进去了）。

    「商品名或俗名」那格只写编号：那格窄，带上英文品名就折成两行。
    """
    missing = []
    for key, label in IDENT_FIELDS:
        value = str((ident or {}).get(key) or "").strip()
        if not value:
            continue
        # 「商品名或俗名」照调用方给的原文写：默认是编号（已 code_of 过），
        # 作业单上手改了 trade_name 就印用户写的那串
        if key == "weight":
            value = weight_with_unit(value)
        if not cells.set_label(doc, label, value):
            missing.append(label)
    return missing


# ------------------------------------------------------------------ 成分行

def _write_row(row, item: FormRow) -> None:
    """一条成分写进一行：中文 / 英文 / 浓度 / CAS，四列照模板位次。

    英文名一律过一遍 naming.en_name（词首大写、其余小写），与 TDS 同一套写法。
    """
    cs = row.cells
    cells.set_cell(cs[0], item.name_cn)
    if len(cs) > 1:
        cells.set_cell(cs[1], naming.en_name(item.name_en))
    if len(cs) > 2:
        cells.set_cell(cs[2], "%.3f" % item.ratio)
    if len(cs) > 3:
        cells.set_cell(cs[3], item.cas)


def _apply_rows(table, items, old_rows, style_row, before=None) -> list:
    """把 items 写成一段行：先改现成那几行，不够照 style_row 加，多出来的删掉。"""
    used = list(old_rows[: len(items)])
    for row, item in zip(used, items):
        _write_row(row, item)
    rest = items[len(used):]
    if rest:
        prev = None
        for item in rest:
            new_tr = copy.deepcopy(style_row._tr)
            if before is not None:
                before.addprevious(new_tr)
            elif old_rows:
                (prev or old_rows[-1]._tr).addnext(new_tr)
            else:
                (prev or style_row._tr).addnext(new_tr)
            prev = new_tr
            row = _Row(new_tr, table)
            _write_row(row, item)
            used.append(row)
    for row in old_rows[len(items):]:
        row._tr.getparent().remove(row._tr)
    return used


def _row_of(row) -> FormRow:
    cs = (cells.row_text(row) + ["", "", "", ""])[:4]
    return FormRow(cs[0], cs[1], cells.num(cs[2]) or 0.0, cs[3])


def describe(template_path) -> dict:
    """只读地认一遍模板：产品编号、中文名、香型、基础料几行、合计多少、香精段几行。"""
    doc = _load(template_path)
    if len(doc.tables) < 2:
        raise PctError("只有 %d 张表，不是「产品成分分析表」" % len(doc.tables))
    table = doc.tables[1]
    _head, base, flavor = cells.data_rows(table, BASE_MATERIALS)
    base_rows = [_row_of(r) for r in base]
    return {
        "code": naming.code_of(cells.label_value(doc, "商品名")),
        "name_cn": cells.label_value(doc, "中文名"),
        "flavor": cells.label_value(doc, "香型"),
        "base_rows": len(base_rows),
        "base_total": round(sum(b.ratio for b in base_rows), 3),
        "tpl_flavor_rows": len(flavor),
        "rows_total": len(table.rows),
    }


def template_base_rows(template_path, base_names=BASE_MATERIALS) -> list:
    """模板里那几行基础料（「照模板」时印的就是它们）。给前端那个窗口看用的。"""
    doc = _load(template_path)
    if len(doc.tables) < 2:
        raise PctError("只有 %d 张表，不是「产品成分分析表」" % len(doc.tables))
    _head, base, _flavor = cells.data_rows(doc.tables[1], tuple(base_names or BASE_MATERIALS))
    out = []
    for row in base:
        one = _row_of(row)
        out.append({"cn": one.name_cn, "en": one.name_en, "pct": "%.3f" % one.ratio, "cas": one.cas})
    return out


def rows_from_lines(lines) -> list:
    """配方成分行 → 表单行。浓度取「成品 %」，那是已经乘过投放率的数。

    lines 可以是 qa.doc.ingredient 记录，也可以是同名字段的字典。
    """

    def pick(item, key, default=None):
        if isinstance(item, dict):
            return item.get(key, default)
        return getattr(item, key, default)

    out = []
    for item in lines:
        cn = str(pick(item, "material_name_cn", "") or "").strip()
        en = str(pick(item, "material_name_en", "") or "").strip()
        pct = pick(item, "pct_finished", None)
        cas = str(pick(item, "cas_no", "") or "").strip()
        out.append(FormRow(cn, en, float(pct or 0.0), cas))
    return out


# ------------------------------------------------------------------ 填充

def _load(src):
    """模板：给路径就读文件，给流（ir.attachment 的字节）就直接读流。"""
    if hasattr(src, "read"):
        return Document(src)
    return Document(str(src))


def fill(template_path, items, ident=None, base_rows=None,
         base_names=BASE_MATERIALS, tolerance=TOLERANCE):
    """把一份 PCT 填进内存里的 Document，返回 (docx 对象, FillResult)。不落盘。"""
    base_names = tuple(base_names or BASE_MATERIALS)
    warnings = []

    doc = _load(template_path)
    if ident:
        lost = write_ident(doc, ident)
        if lost:
            raise PctError(
                "表单里找不到「" + "」「".join(lost) + "」这几格，模板可能被改过"
            )
    if len(doc.tables) < 2:
        raise PctError("只有 %d 张表，不是「产品成分分析表」" % len(doc.tables))
    table = doc.tables[1]
    head, base, flavor = cells.data_rows(table, base_names)
    if not flavor and not base:
        raise PctError("表里一条成分行都没有，没法确定新行照谁排")

    # 基础料：传了就用那几行，没传照模板原样（模板承载色素这类按产品变的内容）
    base_used = base
    if base_rows:
        style = base[0] if base else flavor[0]
        base_used = _apply_rows(
            table, base_rows, base, style, before=(flavor[0]._tr if flavor else None)
        )
        base_total = sum(b.ratio for b in base_rows)
        if abs(base_total - 10.0) > tolerance:
            warnings.append("基础料合计 %g%%，应为 10%%" % base_total)
    else:
        base_total = sum(cells.num(cells.row_text(r)[2]) or 0 for r in base)
        if base and abs(base_total - 10.0) > tolerance:
            warnings.append("基础料合计 %g%%，应为 10%%（模板里的基础料可能没填完）" % base_total)
    base_n = len(base_rows) if base_rows else len(base)

    # 香精那一段：有旧行就拿第一行当样式、插在它前面；一条没有就接在基础料后面
    if flavor:
        style_row = flavor[0]
        for item in items:
            _write_row(cells.clone_before(table, style_row, style_row._tr), item)
    else:
        style_row = base_used[-1]
        prev = style_row._tr
        for item in items:
            new_tr = copy.deepcopy(style_row._tr)
            prev.addnext(new_tr)
            prev = new_tr
            _write_row(_Row(new_tr, table), item)
    for row in flavor:                       # 模板里的旧成分行全部删掉
        row._tr.getparent().remove(row._tr)

    flavor_total = sum(i.ratio for i in items)
    if abs(flavor_total - 90.0) > tolerance:
        warnings.append("香精成分合计 %g%%，应为 90%%" % flavor_total)
    grand = base_total + flavor_total
    if abs(grand - 100.0) > tolerance:
        warnings.append("合计 %g%%，应为 100%%" % grand)

    return doc, FillResult(
        product=naming.code_of(cells.label_value(doc, "商品名")),
        base_total=round(base_total, 3),
        flavor_total=round(flavor_total, 3),
        rows=len(items),
        base_n=base_n,
        base_rows=[_row_of(r) for r in base_used],
        warnings=warnings,
    )


def render(template_path, items, ident=None, base_rows=None, header: str = ""):
    """填好并盖上页眉编码，返回 (docx 字节, FillResult)。ERP 里直接进附件，不落盘。"""
    doc, result = fill(template_path, items, ident=ident, base_rows=base_rows)
    if header:
        naming.stamp(doc, "PCT", header)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue(), result
