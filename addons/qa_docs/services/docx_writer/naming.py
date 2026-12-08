"""英文名规范化与文件编码（移植自成分合规工作台 src/naming.py，2026-12-03）。

两件事，都是「印在纸上给人看」的口径：

1. 英文成分名统一「每个词首字母大写、其余小写」——最终表那列是供应商清单抄来的，
   有的整套全大写（EUGENOL），有的只大写词首（Ethyl Vanillin），同一张 PCT 上
   看着像两个人填的；实物那份是一律词首大写（Eugenol / β-Ionone）。
2. 文件名与页眉编码：PCT-<编号>-<生产日期>-<批次>-<KH|HG>，页眉写「编码：…」。
"""

from __future__ import annotations

import re

from docx.enum.table import WD_ALIGN_VERTICAL, WD_ROW_HEIGHT_RULE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, Twips

CN = "CH"          # 中文版后缀是 CH（沿实物写法），不是 CN
EN = "EN"
CUSTOMS = "报关资料"

# 页眉前缀：中文件「编码：」，英文件与 CoA / TDS「Code：」
_PREFIX = {
    "PCT": "编码：",
    "MSDS-CH": "编码：",
    "MSDS-EN": "Code：",
    "COA": "Code：",
    "TDS": "Code：",
}

_LANG_ALIAS = {"CN": CN, "CH": CN, "中文": CN, "中": CN, "EN": EN, "英文": EN, "英": EN}

# 编号后面可能还挂一截变体后缀：HU-72165-2B（同一产品的另一个香精/包装），
# 那截是产品名的一部分，砍掉就印成了别的货。
_CODE_RE = re.compile(r"([A-Z]{1,4}-\d+(?:-\d+)?(?:[A-Z]{0,3}\d{0,3})?)")


# 标题式大写里「不首字母大写」的小词（介词/冠词/连词）。
# 用户 2026-12-08 明确：to / of 这类词不要首字母大写，例如 Oil of Lemon。
_MINOR_WORDS = {
    "a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "into",
    "nor", "of", "on", "onto", "or", "over", "per", "so", "the", "to", "up",
    "via", "with", "within", "without",
}


def en_name(text) -> str:
    """英文成分名：标题式大写（实词首字母大写，to/of/and 等小词不大写）。

    968  → 2,5-Dimethylpyrazine；L-MENTHOL → L-Menthol；3(2H)-FURANONE → 3(2H)-Furanone；
    LEMON OIL, EXPRESSED → Lemon Oil, Expressed；OIL OF LEMON → Oil of Lemon。
    第一个词一律大写（哪怕是 of/the）；数字/希腊字母/连字符/括号原样。
    没有英文字母（纯中文）不动。
    """
    s = str(text or "").strip()
    if not s or not re.search(r"[A-Za-z]", s):
        return s
    seen_word = [False]

    def _fix(m):
        word = m.group(0)
        low = word.lower()
        is_first = not seen_word[0]
        seen_word[0] = True
        # 连字符/斜杠里的小词按整段判断：-of- 里的 of 也不大写
        if not is_first and low in _MINOR_WORDS:
            return low
        return word[:1].upper() + word[1:].lower()

    return re.sub(r"[A-Za-z]+", _fix, s)


def code_of(text) -> str:
    """「TB-71149 Spearmint胶囊」→「TB-71149」；带变体后缀的整串留着。"""
    m = _CODE_RE.search(str(text or ""))
    return m.group(1) if m else ""


def code_base(text) -> str:
    """编号去掉末尾变体后缀：HU-72165-2B → HU-72165-2。"""
    return re.sub(r"(?<=-\d)[A-Z]{1,3}\d{0,3}$", "", str(text or "").strip())


def base_code(text) -> str:
    """「HU-72260-2B」→「HU-72260-2」：去掉末尾 A/B/C/D 这类同产品不同批的后缀。

    资料部口径（用户 2026-12-04 明确）：HU-72260-2B 是 HU-72260-2 的另一批生产，
    成分一模一样；成分表里只见得到 HU-72260-2，所以对编号时要按前面那串比。
    """
    return code_base(code_of(text) or str(text or ""))


def same_code(a, b) -> bool:
    """两个编号算不算同一批货（只放宽「同一串多了个后缀」）。"""
    x = re.sub(r"\s+", "", str(a or "")).upper()
    y = re.sub(r"\s+", "", str(b or "")).upper()
    if not x or not y:
        return False
    return x == y or code_base(x) == code_base(y)


def code_conflict(printed, product_code) -> str:
    """页眉编号与产品编号对不上时给一句人话；一致（含变体后缀）或有一边为空则返回空串。

    2026-12-07 的实例：作业单上是 HU-72318-2B，PCT 页眉却印成 HIU72318-20
    （识别/手抄把 - 认成 I、B 认成 0），所以生成前要拦一下。
    """
    p = base_code(printed)
    q = base_code(product_code)
    if not p or not q or p == q:
        return ""
    return (
        "页眉编号「%s」和产品编号「%s」对不上——像是识别或手抄串了"
        "（例如 HU 读成 HIU、2B 读成 20）。\n\n"
        "先把作业单的「商品名或俗名」或产品编号核对正确，再生成这份文件。"
        % (printed, product_code)
    )

def doc_code_of(trade_name, fallback) -> str:
    """文件名/页眉用的编号：作业单上手填了「商品名或俗名」就用它（取里面的编号串），否则用兜底值。"""
    text = str(trade_name or "").strip()
    if text:
        code = code_of(text)
        if code:
            return code
        # 没编号就整串当名字，空格/斜杠换成 - 免得文件名炸
        return re.sub(r"[\s/\\:*?\"<>|]+", "-", text).strip("-")
    return str(fallback or "").strip()


def scope_tag(scope) -> str:
    """口径 → 客户 KH / 海关 HG。"""
    return "HG" if str(scope or "").strip() in ("海关", "HG", "hg") else "KH"


def lang_tag(lang) -> str:
    return _LANG_ALIAS.get(str(lang or "").strip().upper(), CN)


def doc_code(kind: str, product: str, day: str, batch: str, scope: str, lang: str = "") -> str:
    """页眉印的那一串：<类型>-<编号>-<生产日期>-<批次>[-KH|HG][-CH|EN]。

    CoA 照实物不分客户/海关，编号后面直接收尾。
    """
    parts = [kind, str(product or "").strip(), day, batch]
    if kind != "COA":
        parts.append(scope_tag(scope))
    if kind == "MSDS":
        parts.append(lang_tag(lang))
    return "-".join(p for p in parts if p)


def file_stem(kind: str, product: str, day: str, batch: str, scope: str, lang: str = "") -> str:
    """文件名（不含 .docx）：海关版再加「-报关资料」。"""
    code = doc_code(kind, product, day, batch, scope, lang)
    if kind != "COA" and scope_tag(scope) == "HG":
        code += "-" + CUSTOMS
    return code


def header_text(kind: str, product: str, day: str, batch: str, scope: str, lang: str = "") -> str:
    """页眉那一行（不带「-报关资料」）。"""
    key = kind if kind != "MSDS" else ("MSDS-EN" if lang_tag(lang) == EN else "MSDS-CH")
    return _PREFIX.get(key, "编码：") + doc_code(kind, product, day, batch, scope, lang)


def day8(value) -> str:
    """2026-11-26 / 26 Nov, 2026 / 20261126 → 20261126；认不出就是空串。"""
    s = re.sub(r"\D", "", str(value or ""))
    return s if len(s) == 8 else ""


def batch_of(lot) -> str:
    """批号 → 批次段：261126-001 → 001；没有批号（样品）就没有这一段。"""
    s = str(lot or "").strip()
    if not s:
        return ""
    tail = re.split(r"[-/\s]+", s)[-1].strip()
    return tail if tail.isdigit() else ""


def _fill_par(par, text: str) -> None:
    """一段文字换成 text：右对齐、Times New Roman 10pt、上下间距清零。"""
    for r in list(par.runs):
        r._element.getparent().remove(r._element)
    par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    pf = par.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.left_indent = Pt(0)
    pf.right_indent = Pt(0)
    pf.first_line_indent = Pt(0)
    run = par.add_run(text)
    run.font.size = Pt(10)
    run.font.name = "Times New Roman"
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is not None:
        fonts.set(qn("w:hAnsi"), "Times New Roman")
        fonts.set(qn("w:cs"), "Times New Roman")
    size = rpr.find(qn("w:szCs"))
    if size is None:
        size = rpr.makeelement(qn("w:szCs"), {})
        rpr.append(size)
    size.set(qn("w:val"), "20")


def _tail_par(header):
    """页眉最下面那一段；模板里没有页眉的（MSDS）就现建一个。"""
    if not header.paragraphs:
        header.is_linked_to_previous = False
    pars = header.paragraphs
    return pars[-1] if pars else header.add_paragraph()


def _tds_row(header, text: str) -> bool:
    """TDS：在页眉那张表下面加一行（合并整行）印编码。"""
    if not header.tables:
        return False
    tbl = header.tables[0]
    row = tbl.add_row()
    row.height = Twips(276)
    row.height_rule = WD_ROW_HEIGHT_RULE.EXACTLY
    cell = row.cells[0]
    if len(row.cells) > 1:
        cell = cell.merge(row.cells[-1])
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    par = cell.paragraphs[0] if cell.paragraphs else cell.add_paragraph()
    _fill_par(par, text)
    return True


def stamp(document, kind: str, text: str) -> bool:
    """把编码写进 docx 对象的页眉（原地改这份 Document，不存盘）。写不进去返回 False。"""
    try:
        header = document.sections[0].header
        if kind in ("TDS", "COA"):
            # 正常是在页眉表下面加一行（TDS / CoA 的页眉是表格）；表结构特殊时退回
            # "页眉末尾加一段"，不能悄悄什么都没写——页眉缺编码是用户报过的问题
            try:
                if _tds_row(header, text):
                    return True
            except Exception:                           # noqa: BLE001
                pass
            _fill_par(header.add_paragraph(), text)
            return True
        _fill_par(_tail_par(header), text)
        return True
    except Exception:                                   # noqa: BLE001
        return False