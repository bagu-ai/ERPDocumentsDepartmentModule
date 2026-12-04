# -*- coding: utf-8 -*-
"""中文 -> 英文：制表人姓名、外观描述。规则：括号写法优先，其次登记表，都没有返回空。"""
import json
import re

NAME_EN = {
    "李国澳": "Guoao,Li",
    "李国奥": "Guoao,Li",
    "张展豪": "Zhanhao,Zhang",
    "郭奥": "Guoao,Li",
}

_CACHE = {}


def _strip_paren(name):
    return re.sub(r"[（(][^)）]*[)）]", "", name or "").strip()


def name_en(name, env=None):
    n = (name or "").strip()
    if not n:
        return ""
    if n.isascii():
        return n
    cached = _CACHE.get(n)
    if cached is not None:
        return cached
    out = ""
    m = re.search(r"[(（]([A-Za-z][A-Za-z ,.-]*)[)）]", n)
    if m:
        out = m.group(1).strip()
    if not out:
        out = NAME_EN.get(_strip_paren(n), "")
    if not out and env is not None:
        try:
            ICP = env["ir.config_parameter"].sudo()
            raw = ICP.get_str("qa_docs.name_en") or ""
            table = json.loads(raw) if raw.strip().startswith("{") else {}
        except Exception:
            table = {}
        out = table.get(_strip_paren(n), "")
    _CACHE[n] = out
    return out


def appearance_en(text):
    from .docx_writer import msds as msds_writer
    return msds_writer._appearance_en(text) or (text or "")


def has_cjk(text):
    return any(u"\u4e00" <= ch <= u"\u9fff" for ch in (text or ""))
