"""docx 逐格写入的原语：只换文字、保住原格式（字体/字号/对齐/行高/底纹）。

移植自成分合规工作台 src/fill_form.py（2026-12-03）。为什么不用 cell.text = ...：
那样会重建段落，把字体/字号/对齐全丢，印出来跟模板不一致。
"""

from __future__ import annotations

import copy
import re

from docx.table import _Row


def num(text):
    """「12.500%」→ 12.5；认不出返回 None。"""
    try:
        return float(re.sub(r"[^\d.\-]", "", str(text)))
    except (ValueError, TypeError):
        return None


def set_cell(cell, text: str) -> None:
    """写单元格但保住原格式：复用第一个 run，清掉其余。"""
    paras = cell.paragraphs
    p = paras[0]
    if p.runs:
        p.runs[0].text = text
        for r in p.runs[1:]:
            r.text = ""
    else:
        p.add_run(text)
    for extra in paras[1:]:
        for r in extra.runs:
            r.text = ""


def row_text(row) -> list:
    return [c.text.strip() for c in row.cells]


def label_value(doc, label: str) -> str:
    """「标签 | 值」格子的值（「香型：」右边那一格）。"""
    for table in doc.tables:
        for row in table.rows:
            cells = row_text(row)
            for i, c in enumerate(cells):
                if label in c and i + 1 < len(cells) and cells[i + 1] and cells[i + 1] != c:
                    return cells[i + 1].split("\n")[0].strip()
    return ""


def set_label(doc, label: str, text: str) -> bool:
    """把「标签 | 值」右边那格换字；只换文字、不动格式。"""
    for table in doc.tables:
        for row in table.rows:
            cells = list(row.cells)
            for i, c in enumerate(cells):
                if label not in c.text:
                    continue
                if i + 1 >= len(cells) or cells[i + 1]._tc is c._tc:
                    continue
                set_cell(cells[i + 1], text)
                return True
    return False


def clone_before(table, src_row, anchor_tr):
    """复制一行的 XML 插到锚点前，格式（行高、底纹、字体）全部跟着走。"""
    new_tr = copy.deepcopy(src_row._tr)
    anchor_tr.addprevious(new_tr)
    return _Row(new_tr, table)


def is_header_row(cells) -> bool:
    return any("主要成分" in c for c in cells)


def is_base_row(name: str, base_names) -> bool:
    return any(b in name for b in base_names)


def data_rows(table, base_names):
    """返回 (表头行下标, 基础料行, 香精成分行)。

    基础料那几行照模板保留（琼脂/洁冷胶/色素），其余的行都算香精成分、整套换掉。
    """
    rows = list(table.rows)
    head = next((i for i, r in enumerate(rows) if is_header_row(row_text(r))), None)
    if head is None:
        raise ValueError("表单里找不到「主要成分」表头行")
    base, flavor = [], []
    for r in rows[head + 1:]:
        cells = row_text(r)
        if not cells or not cells[0]:
            continue
        (base if is_base_row(cells[0], base_names) else flavor).append(r)
    return head, base, flavor
