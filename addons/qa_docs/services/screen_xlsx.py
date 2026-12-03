
# -*- coding: utf-8 -*-
"""把一次核对结果排成 xlsx：主表 + 禁用明细 + 名字像的 + 概况。

版式照资料部现用的两份核对表（海关核对-*.xlsx / 客户RU核对-*.xlsx），
黄底=禁用、蓝底=像，这样人不用重新认表：桌面上怎么看的，这里还是怎么看。
"""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

VERDICT_TEXT = {"hit": "禁用", "suspect": "像，待确认", "clear": "不在名单里"}
MARKET_SHORT = {"customs": "海关", "customer": "客户RU"}

HEAD_FILL = PatternFill("solid", fgColor="D9E1F2")
HIT_FILL = PatternFill("solid", fgColor="FFF2CC")
SUS_FILL = PatternFill("solid", fgColor="DDEBF7")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEAD_FONT = Font(bold=True, size=10)
CELL_FONT = Font(size=10)
WRAP = Alignment(vertical="center", wrap_text=True)
TOP = Alignment(vertical="top", wrap_text=True)

MAIN_HEAD = ["编号及英文品名", "香精编号", "成分名称", "英文名称", "CAS号", "比例%",
             "结论", "名单里的哪一条", "怎么判的", "禁用原因/备注", "法规依据"]
MAIN_WIDTH = [22, 16, 24, 24, 13, 9, 12, 30, 40, 18, 14]

HIT_HEAD = ["香精编号", "产品", "成分名称", "英文名称", "CAS号", "比例%",
            "名单里的哪一条", "怎么判的", "禁用原因/备注"]
HIT_WIDTH = [16, 22, 24, 24, 13, 9, 32, 22, 18]

SUS_HEAD = ["哪份名单", "重要程度", "成分名称", "CAS号", "比例%", "名单里像的那条",
            "像的程度", "涉及几个香精", "涉及几行", "为什么像"]
SUS_WIDTH = [10, 10, 24, 13, 9, 28, 9, 12, 10, 52]


def _pct(value):
    if value in (None, ""):
        return ""
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return str(value)


def _write_head(ws, head, widths):
    ws.append(head)
    for i, _h in enumerate(head, start=1):
        cell = ws.cell(row=1, column=i)
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
        cell.border = BORDER
        cell.alignment = Alignment(vertical="center", wrap_text=True, horizontal="center")
        ws.column_dimensions[get_column_letter(i)].width = widths[i - 1]
    ws.row_dimensions[1].height = 22
    ws.freeze_panes = "A2"


def _fill_row(ws, row_idx, values, fill=None, start_col=1):
    for i, v in enumerate(values, start=start_col):
        cell = ws.cell(row=row_idx, column=i, value=v)
        cell.font = CELL_FONT
        cell.border = BORDER
        cell.alignment = WRAP
        if fill is not None:
            cell.fill = fill


def _suspect_aggregates(rows):
    """「名字像的」按 成分名 × 名单条目 合成一行，附带涉及几个香精、几行。"""
    out = {}
    order = []
    for r in rows:
        if r["verdict"] != "suspect":
            continue
        key = (r["canonical_name"] or r["name_cn"], r["entry_display"])
        got = out.get(key)
        if got is None:
            got = out[key] = {"name_cn": r["name_cn"], "cas_no": r["cas_no"], "pct": r["pct"],
                              "entry": r["entry_display"], "score": r["score"], "severity": r["severity"],
                              "reason": r["reason"], "flavors": [], "rows": 0}
            order.append(key)
        got["rows"] += 1
        if r["flavor_code_label"] not in got["flavors"]:
            got["flavors"].append(r["flavor_code_label"])
    return [out[k] for k in order]


def build(meta, rows):
    """meta：抬头信息；rows：逐行结论。返回 xlsx 字节。"""
    wb = Workbook()

    # ---- 主表 ----
    ws = wb.active
    ws.title = meta["sheet_name"]
    _write_head(ws, MAIN_HEAD, MAIN_WIDTH)
    for r in rows:
        verdict = r["verdict"]
        fill = HIT_FILL if verdict == "hit" else (SUS_FILL if verdict == "suspect" else None)
        how = r["basis"] if verdict == "hit" else (r["reason"] if verdict == "suspect" else "")
        note = r["reason"] if verdict == "hit" else (
            "—（名单里没有这一条，只是名字相近）" if verdict == "suspect" else "")
        _fill_row(ws, ws.max_row + 1, [
            r["product_text"], r["flavor_code_label"], r["name_cn"], r["name_en"], r["cas_no"],
            _pct(r["pct"]), VERDICT_TEXT[verdict], r["entry_display"], how, note, "",
        ], fill=fill)
    ws.auto_filter.ref = "A1:K%d" % max(ws.max_row, 1)

    # ---- 禁用明细 ----
    hits = [r for r in rows if r["verdict"] == "hit"]
    if hits:
        ws2 = wb.create_sheet("禁用明细")
        _write_head(ws2, HIT_HEAD, HIT_WIDTH)
        for r in hits:
            _fill_row(ws2, ws2.max_row + 1, [
                r["flavor_code_label"], r["product_text"], r["name_cn"], r["name_en"], r["cas_no"],
                _pct(r["pct"]), r["entry_display"], r["basis"], r["reason"] or "",
            ])
        ws2.auto_filter.ref = "A1:I%d" % ws2.max_row

    # ---- 名字像的 ----
    sus = _suspect_aggregates(rows)
    if sus:
        ws3 = wb.create_sheet("名字像的")
        _write_head(ws3, SUS_HEAD, SUS_WIDTH)
        for s in sus:
            _fill_row(ws3, ws3.max_row + 1, [
                MARKET_SHORT.get(meta["market"], meta["market"]),
                s["severity"] or "常规", s["name_cn"], s["cas_no"], _pct(s["pct"]), s["entry"],
                "%d%%" % round(s["score"] * 100), len(s["flavors"]), s["rows"], s["reason"],
            ], fill=SUS_FILL)
        ws3.auto_filter.ref = "A1:J%d" % ws3.max_row

    # ---- 概况 ----
    ws4 = wb.create_sheet("概况")
    ws4.column_dimensions["A"].width = 18
    ws4.column_dimensions["B"].width = 105
    hits_n = len(hits)
    sus_n = sum(s["rows"] for s in sus)
    clear_n = len(rows) - hits_n - sus_n
    lines = [
        ("清单", meta["list_text"]),
        ("搜索词", meta["search_word"]),
        ("搜索口径", "配方成分（数据库里的客户版/海关版配方全部行）× 清单条目：CAS 号 → 中文名 → 英文名 → 名称包含 → 高相似度"),
        ("这份表怎么排的", "一共 %d 行成分：禁用 %d 行（黄底，名单上确实有）、像 %d 行（蓝底，名字很像要人看）、不在名单里 %d 行（逐条翻过，没有这一条）"
                            % (len(rows), hits_n, sus_n, clear_n)),
        ("缺 CAS 的行", meta["cas_missing_text"]),
        ("生成时间", meta["generated_at"]),
        ("说明", "「禁用」是 CAS 号、中文名或英文名与名单完全一致，确定不能用；「像」是名字很像但没把握，"
                 "单独列在「名字像的」那一页，要人工看过再定，不能当成已排除；「不在名单里」只代表这一版清单里没有，"
                 "成分行没填 CAS 号时，名单上「只登了 CAS 号、没有名称」的那部分条目是查不到的。"),
    ]
    for label, value in lines:
        ws4.append([label, value])
        row_idx = ws4.max_row
        ws4.cell(row=row_idx, column=1).font = Font(bold=True, size=10)
        ws4.cell(row=row_idx, column=1).alignment = TOP
        cell = ws4.cell(row=row_idx, column=2)
        cell.font = CELL_FONT
        cell.alignment = TOP
        ws4.row_dimensions[row_idx].height = 46 if len(value) > 60 else 20

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
