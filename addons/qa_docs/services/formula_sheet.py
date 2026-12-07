# -*- coding: utf-8 -*-
r"""读调香师给来的成分表（汇总 / 成分明细 / 最终 三张表），按配方块取成分行。

移植自成分合规工作台 src/ingredients.py（2026-12-04），只保留「读」这一段：
   · 表头不在第一行也能认（别人家的成分表常顶着一行大标题），往下找最多 12 行；
   · 列按表头名定位，不写死列号——三张表的列序不一样（最终表 CAS 在第 6 列，
     汇总表在第 4 列）；
   · 编号与香精编号只写在每个配方块的第一行，往下都是空的，必须**按块向前填充**，
     否则会把成分挂到上一个配方名下，整张表错位；
   · 「最终」表有两列「成分比例」：第一列是调整后比例（成品占比，PCT 直接用这个），
     第二列是原料比例；
   · 读到「合计 / 小计 / 总计」停这一块（那是汇总行，不是成分）。

三张表之间的互相核对（_reconcile）没有搬过来：ERP 第①步核的是禁用清单，不是三张表
对账；需要时再单独做一块，别把两件事混在一起。

这个文件**不 import odoo**，只依赖 openpyxl，方便单测和拿真实文件跑。
"""

from __future__ import annotations

import re
import unicodedata

SHEETS = {"summary": "汇总", "detail": "成分明细", "final": "最终"}
SKIP_NAMES = {"合计", "小计", "总计"}

# 表头认不全时用来找表头行：这几个词出现的那一行就是表头
_HEAD_PROBE = ("香精中文成分", "中文成分", "英文名称", "CAS")

CAS_RE = re.compile(r"\b(\d{2,7}-\d{2}-\d)\b")
# 香精编号后缀：客户 / 海关 / （客户） / 客户版 …
_SCOPE_RE = re.compile(r"客户|海关")


def to_halfwidth(text: str) -> str:
    return unicodedata.normalize("NFKC", str(text))


def base_norm(text) -> str:
    """比对用：半角、去空白、统一标点。显示要保留空格，别用这个。"""
    if text is None:
        return ""
    s = to_halfwidth(text)
    s = s.replace("\n", "").replace("\r", "").replace("\u3000", "")
    s = re.sub(r"\s+", "", s)
    s = s.replace("（", "(").replace("）", ")").replace("，", ",").replace("、", ",")
    s = s.replace("：", ":").replace("；", ";").replace("－", "-").replace("—", "-")
    s = re.sub(r"\(\s*\)", "", s)
    return s.strip()


def disp(value) -> str:
    """显示用：只压换行与多余空格，词间空格留着（Isobutyric Acid 不能黏成一串）。"""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value).replace("\n", " ").replace("\r", " ")).strip()


def cas_valid(cas: str) -> bool:
    """CAS 校验位：从右往左第 2 位起权重 1,2,3…，加权和 mod 10 应等于末位。"""
    if not cas:
        return False
    try:
        body, check = cas.rsplit("-", 1)
        digits = body.replace("-", "")
        total = sum((i + 1) * int(d) for i, d in enumerate(reversed(digits)))
        return total % 10 == int(check)
    except (ValueError, IndexError):
        return False


def norm_cas(value) -> str:
    """只认合法 CAS（含校验位），避免把日期、批号当 CAS。

    Excel 会把 4940-11-8、2305-05-7 这种 CAS 自动认成日期，读出来是 datetime，
    这里按年月日还原，再靠校验位兜住误还原。
    """
    if value is None:
        return ""
    if hasattr(value, "year") and hasattr(value, "month") and hasattr(value, "day"):
        if 1900 <= value.year <= 9999:
            value = "%04d-%02d-%02d" % (value.year, value.month, value.day)
    m = CAS_RE.search(to_halfwidth(str(value)))
    if not m:
        return ""
    cas = m.group(1)
    return cas if cas_valid(cas) else ""


def _num(value):
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "").replace("%", "").replace("％", "").strip())
    except ValueError:
        return None


def _head_row(rows) -> int:
    for i, row in enumerate(list(rows)[:12]):
        cells = [base_norm(c) for c in (row or ())]
        if any(any(k in c for k in _HEAD_PROBE) for c in cells if c):
            return i
    return 0


def _sheet_rows(wb, sheet):
    """一张表 → 表头 + 数据行（值，不含格式）。表头认不出来就报清楚缺哪列。"""
    ws = wb[sheet]
    rows = list(ws.iter_rows(values_only=True))
    head_at = _head_row(rows)
    header = [base_norm(c) for c in (rows[head_at] if rows else ())]

    def col(*cands):
        for i, h in enumerate(header):
            if any(c in h for c in cands):
                return i
        return -1

    i_prod = col("编号及英文品名", "及英文品名", "产品编号")
    i_flavor = col("香精编号", "香精批号")
    i_cn = col("香精中文成分", "中文成分", "中文名称", "香精成分", "成分中文名",
               "中文品名", "成分名称")
    i_en = col("英文名称", "英文名", "英文成分")
    i_cas = col("CAS")
    if i_cn < 0:
        raise ValueError(
            "「%s」里找不到中文成分这一列（可叫：香精中文成分 / 中文成分 / 香精成分 / 成分名称）。"
            "现在读到的表头是：%s"
            % (sheet, " / ".join(h for h in header if h) or "（空）")
        )
    if i_prod < 0 and i_flavor < 0:
        raise ValueError(
            "「%s」里找不到「编号及英文品名」或「香精编号」这两列，认不出配方块。表头是：%s"
            % (sheet, " / ".join(h for h in header if h) or "（空）")
        )
    # 最终表有两列「成分比例」：第一列调整后（成品占比），第二列原料比例
    ratio_cols = [i for i, h in enumerate(header) if "成分比例" in h or "比例" in h or "含量" in h]
    i_adj = ratio_cols[0] if ratio_cols else -1
    i_raw = ratio_cols[1] if len(ratio_cols) > 1 else i_adj
    return rows, head_at, (i_prod, i_flavor, i_cn, i_en, i_cas, i_adj, i_raw)


def load(path, prefer: str = "final") -> dict:
    """读成分表 → 行 + 按配方块归好的组。

    返回：
      sheet      这次读的是哪张表（默认「最终」）
      sheets     文件里有哪些表
      rows       每一行：product / product_raw / flavor_raw / code / scope / cn / cn_raw /
                 en / en_raw / cas / pct_finished / pct_flavor / row
      blocks     按 (product_raw, flavor_raw) 分组后的块，带合计与缺口计数
      notes      读的时候发现的事（缺列、表名对不上、跳过合计行等）
    """
    import openpyxl

    notes = []
    try:
        wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    except PermissionError as exc:
        raise ValueError("「%s」打不开：文件正被 Excel / WPS 占着，关掉再试一次。" % path) from exc
    except Exception as exc:                                     # noqa: BLE001
        raise ValueError(
            "「%s」打不开（%s）。老格式 .xls 读不了，用 Excel/WPS 另存为 .xlsx 再来。"
            % (path, type(exc).__name__)
        ) from exc

    try:
        names = list(wb.sheetnames)
        want = SHEETS.get(prefer, "最终")
        sheet = want if want in names else ""
        if not sheet:
            for other in SHEETS.values():
                if other in names:
                    sheet = other
                    notes.append("文件里没有「%s」表，已按「%s」表读" % (want, other))
                    break
        if not sheet:
            if len(names) == 1:
                sheet = names[0]
                notes.append("文件里只有「%s」一张表，按它读" % sheet)
            else:
                raise ValueError(
                    "成分表里找不到「%s」这张表。文件里的表是：%s"
                    % (want, " / ".join(names) or "（空）")
                )
        rows, head_at, cols = _sheet_rows(wb, sheet)
        i_prod, i_flavor, i_cn, i_en, i_cas, i_adj, i_raw = cols
        out = []
        product = flavor = ""
        product_raw = ""
        flavor_raw = ""
        for r_idx, row in enumerate(rows[head_at + 1:], head_at + 2):
            if not row:
                continue
            if i_prod >= 0 and len(row) > i_prod and row[i_prod]:
                product = base_norm(row[i_prod])
                product_raw = disp(row[i_prod])
            if i_flavor >= 0 and len(row) > i_flavor and row[i_flavor]:
                flavor = base_norm(row[i_flavor])
                flavor_raw = disp(row[i_flavor])
            cn = base_norm(row[i_cn]) if i_cn >= 0 and len(row) > i_cn else ""
            if not cn or cn in SKIP_NAMES:
                continue
            scope = ""
            hit = _SCOPE_RE.search(flavor_raw.replace(" ", ""))
            if hit:
                scope = hit.group(0)
            # 香精编号去掉口径后缀与括号：SS-102203-4（客户） → SS-102203-4
            code = re.sub(r"[()（）\s]", "", base_norm(flavor_raw))
            code = re.sub(r"客户|海关|版", "", code)
            out.append(
                {
                    "product": product,
                    "product_raw": product_raw,
                    "flavor": flavor,
                    "flavor_raw": flavor_raw,
                    "code": code,
                    "scope": scope,
                    "cn": cn,
                    "cn_raw": disp(row[i_cn]),
                    "en": base_norm(row[i_en]) if i_en >= 0 and len(row) > i_en else "",
                    "en_raw": disp(row[i_en]) if i_en >= 0 and len(row) > i_en else "",
                    "cas": norm_cas(row[i_cas]) if i_cas >= 0 and len(row) > i_cas else "",
                    "pct_finished": _num(row[i_adj]) if i_adj >= 0 and len(row) > i_adj else None,
                    "pct_flavor": _num(row[i_raw]) if i_raw >= 0 and len(row) > i_raw else None,
                    "row": r_idx,
                }
            )
    finally:
        wb.close()

    if not out:
        raise ValueError("「%s」里一行成分都没读到（「香精中文成分」这一列要是中文名）。" % sheet)

    blocks = {}
    order = []
    for row in out:
        key = (row["product_raw"], row["flavor_raw"])
        if key not in blocks:
            blocks[key] = {
                "product": row["product"],
                "product_raw": row["product_raw"],
                "flavor_raw": row["flavor_raw"],
                "code": row["code"],
                "scope": row["scope"],
                "rows": [],
            }
            order.append(key)
        blocks[key]["rows"].append(row)

    block_list = []
    for key in order:
        block = blocks[key]
        lines = block["rows"]
        block.update(
            count=len(lines),
            pct_finished_sum=round(sum(r["pct_finished"] or 0 for r in lines), 3),
            pct_flavor_sum=round(sum(r["pct_flavor"] or 0 for r in lines), 3),
            missing_en=len([r for r in lines if not r["en"]]),
            missing_cas=len([r for r in lines if not r["cas"]]),
        )
        block_list.append(block)

    return {"sheet": sheet, "sheets": names, "rows": out, "blocks": block_list, "notes": notes}
