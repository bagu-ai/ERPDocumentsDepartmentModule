# -*- coding: utf-8 -*-
"""把 YQ 52—2015 / YQ 53—2015 两份标准 PDF 的添加剂表抠成 JSON（不连 Odoo）。

运行（普通 Python，venv 里有 pypdf）：
    python scripts/parse_yq_additives.py
产物：
    data-samples/additives/yq52_2015.json
    data-samples/additives/yq53_2015.json

为什么单独留一个脚本：标准换版（2015 → 新版）时重跑它即可，导入用
import_additives.py；两段分开，换表不用改导入逻辑。

PDF 文本层是「序号 中文名称 英文名称 CAS号」的行；坑有三个：
  1. 有的物质没有 CAS（格里写「－」）——天然提取物、混合物，这是正常的，要留空不能丢；
  2. 英文名太长会折行，CAS 落到下一行——按行累加，直到认出 CAS；
  3. YQ 53 有表 A.1（序号 1..105）和表 A.2（序号又从 1 起），不按表分开会撞号；
  4. 个别 CAS 在 PDF 里丢了前导 0（4313-3-5），或校验位本身对不上——原样存 cas_raw，
     能补成合法 CAS 的补上，补不了的标 cas_ok=false，用的时候会提醒。
"""

from __future__ import annotations

import io
import json
import os
import re
import sys

import pypdf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(BASE_DIR, "data-samples", "additives")

FILES = [
    {
        "key": "yq52_2015",
        "list_code": "YQ52",
        "version": "2015",
        "name": "烟草制品许可使用的添加剂名单",
        "file": r"D:\微信\xwechat_files\wxid_pp0v4t6axikd22_5ff1\msg\file\2026-11\YQ 52—2015烟草制品许可使用的添加剂名单.pdf",
    },
    {
        "key": "yq53_2015",
        "list_code": "YQ53",
        "version": "2015",
        "name": "烟草制品临时许可使用的添加剂名单",
        "file": r"D:\微信\xwechat_files\wxid_pp0v4t6axikd22_5ff1\msg\file\2026-11\YQ 53—2015烟草制品临时许可使用的添加剂名单.pdf",
    },
]

ROW = re.compile(r"^\s*(\d{1,4})\s+(.*)$")
CAS_ANY = re.compile(r"(\d{1,7})\s*-\s*(\d{1,2})\s*-\s*(\d)\b")
CAPTION = re.compile(r"表\s*(A\.\d+)")
CJK = re.compile(r"[\u4e00-\u9fff]")
NO_CAS = ("－", "-", "—", "/", "")


def cas_valid(cas: str) -> bool:
    try:
        body, check = cas.rsplit("-", 1)
        digits = body.replace("-", "")
        total = sum((i + 1) * int(d) for i, d in enumerate(reversed(digits)))
        return total % 10 == int(check)
    except (ValueError, IndexError):
        return False


def normalize_cas(raw: str):
    """返回 (cas, ok)。丢了前导 0 的按两位补一下再验校验位。"""
    m = CAS_ANY.search(raw or "")
    if not m:
        return "", False
    a, b, c = m.group(1), m.group(2).zfill(2), m.group(3)
    cas = "%s-%s-%s" % (a, b, c)
    return cas, cas_valid(cas)


def split_cn_en(body: str):
    """「2,4-庚二烯醛 2,4-HEPTADIENAL」→ 中文名 + 英文名。"""
    body = re.sub(r"\s+", " ", body).strip()
    if not body:
        return "", ""
    if not CJK.search(body):
        return "", body
    last = None
    for m in CJK.finditer(body):
        last = m
    cut = last.end()
    # 中文名后面紧跟括号说明的，一起算中文名
    tail = body[cut:]
    mm = re.match(r"\s*[（(][^）)]*[）)]", tail)
    if mm:
        cut += mm.end() - len(tail) + (len(tail) - len(tail.lstrip()))
        tail = body[cut:]
    cn = body[:cut].strip(" ，,、;；")
    en = tail.strip(" ，,、;；")
    return cn, en


def parse_pdf(spec) -> dict:
    reader = pypdf.PdfReader(spec["file"])
    items = []
    table = ""
    in_table = False        # 见到「序号 …」表头之前的小节标题（1 范围 / 2 术语…）不算行
    pending = None          # 折行没读完的那一行：(seq, body, page)
    stats = {"pages": len(reader.pages), "no_cas": 0, "bad_cas": 0, "multi_cas": 0, "skipped": 0}

    def flush(seq, body, page):
        found = list(CAS_ANY.finditer(body))
        if found:
            m = found[0]
            cas, ok = normalize_cas(body)
            rest = body[: m.start()]
            if len(found) > 1:
                stats["multi_cas"] += 1
        else:
            m = None
            cas, ok = "", True
            rest = body
        cn, en = split_cn_en(rest)
        if not CJK.search(cn or "") and not CJK.search(rest or ""):
            stats["skipped"] += 1
            return None
        if not cas:
            stats["no_cas"] += 1
        elif not ok:
            stats["bad_cas"] += 1
        return {
            "table": table or "A.1",
            "seq": seq,
            "name_cn": cn,
            "name_en": en,
            "cas_no": cas,
            "cas_raw": body[m.start():].strip() if m else "",
            "cas_ok": bool(cas) and ok,
            "page": page,
        }

    for page_no, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        for line in text.splitlines():
            cap = CAPTION.search(line)
            if cap:
                table = cap.group(1)
                in_table = True
                continue
            if "序号" in line:
                in_table = True
                table = table or "A.1"
                continue
            if not in_table or line.strip().startswith("YQ ") or not line.strip():
                continue
            m = ROW.match(line)
            if not m:
                # 折行的后半截：接到 pending 上
                if pending and line.strip():
                    pending = (pending[0], pending[1] + " " + line.strip(), pending[2])
                continue
            seq = int(m.group(1))
            body = m.group(2).strip()
            if seq > 1000:          # 页码 / 引用编号，不是行号
                stats["skipped"] += 1
                continue
            # 行里没 CAS 也没到「－」：可能是折行，先挂起
            if not CAS_ANY.search(body) and body.strip() not in NO_CAS and not body.endswith(NO_CAS):
                if pending:
                    row = flush(*pending)
                    if row:
                        items.append(row)
                pending = (seq, body, page_no)
                continue
            if pending:
                row = flush(*pending)
                if row:
                    items.append(row)
                pending = None
            row = flush(seq, body, page_no)
            if row:
                items.append(row)
    if pending:
        row = flush(*pending)
        if row:
            items.append(row)

    # 去掉第 3 列（占位），按 (表, 序号) 去重
    out = []
    seen = set()
    for row in items:
        key = (row["table"], row["seq"])
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    tables = {}
    for row in out:
        tables.setdefault(row["table"] or "附录A", []).append(row["seq"])
    return {
        "list_code": spec["list_code"],
        "version": spec["version"],
        "name": spec["name"],
        "source_file": os.path.basename(spec["file"]),
        "tables": {k: {"min": min(v), "max": max(v), "count": len(v)} for k, v in tables.items()},
        "stats": stats,
        "items": out,
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    for spec in FILES:
        if not os.path.exists(spec["file"]):
            print("缺文件：%s" % spec["file"])
            return 1
        data = parse_pdf(spec)
        path = os.path.join(OUT_DIR, spec["key"] + ".json")
        with io.open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        print("%s → %s" % (spec["list_code"], path))
        print("   表：%s" % data["tables"])
        print("   行数 %d，无 CAS %d，CAS 校验位不对 %d，一格多 CAS %d，跳过 %d，页数 %d"
              % (len(data["items"]), data["stats"]["no_cas"], data["stats"]["bad_cas"],
                 data["stats"]["multi_cas"], data["stats"]["skipped"], data["stats"]["pages"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
