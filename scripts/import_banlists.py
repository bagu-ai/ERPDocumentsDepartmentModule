"""导入禁用清单：RU CAS 表、RU 中英对照 92 行、中国禁用成分。

运行方式（Odoo shell）：
    exec(open(r'...\\scripts\\import_banlists.py', encoding='utf-8').read())
"""

import hashlib
import os
import re

BASE_DIR = r"d:\odoo20\erp-qc"
BAN_DIR = os.path.join(BASE_DIR, "data-samples", "banlists")

FILES = [
    {
        "file": "ru_cas.xlsx",
        "list_code": "RU",
        "version": "2026-11-11",
        "name": "RU 禁用成分（CAS 表）",
        "effective_from": "2026-11-11",
        "provider": "法规",
        "parser": "ru_cas",
    },
    {
        "file": "ru_list_92.xlsx",
        "list_code": "RU92",
        "version": "2026-11-11",
        "name": "RU 禁限用物质清单（中英对照，92 行）",
        "effective_from": "2026-11-11",
        "provider": "法规",
        "parser": "ru_92",
    },
    {
        "file": "cn_ban_20260715.xlsx",
        "list_code": "CN",
        "version": "2026-07-15",
        "name": "中国禁用成分（2026-07-15）",
        "effective_from": "2026-07-15",
        "provider": "法规",
        "parser": "cn",
    },
]


def log(msg):
    print("[banlist]", msg)


def norm(value):
    return env["qa.doc.banlist"].normalize_cas(value)


def get_source(path, name, provider, version_label):
    with open(path, "rb") as f:
        content = f.read()
    digest = hashlib.sha256(content).hexdigest()
    Source = env["qa.doc.source"]
    source = Source.search([("file_sha256", "=", digest)], limit=1)
    if source:
        return source
    attachment = env["ir.attachment"].create({"name": name, "raw": content})
    return Source.create(
        {
            "name": name,
            "kind": "xlsx_banlist",
            "attachment_id": attachment.id,
            "file_name": os.path.basename(path),
            "file_sha256": digest,
            "file_size": len(content),
            "version_label": version_label,
            "provider": provider,
            "state": "active",
        }
    )


def parse_cas_sheet(ws):
    rows = []
    seen = set()
    for idx, row in enumerate(ws.iter_rows(values_only=True), 1):
        if idx < 2:
            continue
        raw = row[0] if row else None
        cas = norm(raw)
        if not cas or cas in seen:
            continue
        seen.add(cas)
        rows.append(
            {
                "seq": len(rows) + 1,
                "cas_no": cas,
                "cas_raw": str(raw).strip() if raw else False,
                "match_type": "cas",
                "source_row": idx,
            }
        )
    return rows


def parse_ru_names(ws):
    rows = []
    seen = set()
    for idx, row in enumerate(ws.iter_rows(values_only=True), 1):
        if idx < 2:
            continue
        name = str(row[0] or "").strip()
        reason = str(row[2] or "").strip()
        note = str(row[3] or "").strip()
        if not name or name == "名称":
            continue
        key = (name, reason or note)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "seq": len(rows) + 1,
                "name_cn": name,
                "reason": reason or note or False,
                "match_type": "name",
                "source_row": idx,
            }
        )
    return rows


def parse_ru_92(ws):
    rows = []
    seen = set()
    for idx, row in enumerate(ws.iter_rows(values_only=True), 1):
        if idx < 8:
            continue
        seq = str(row[0] or "").strip()
        if not re.match(r"^\d+(?:\.\d+)?$", seq):
            continue
        name_en = str(row[1] or "").strip()
        name_cn = str(row[4] or "").strip()
        raw = row[3] if len(row) > 3 else None
        cas = norm(raw)
        reason = str(row[6] or row[5] or "").strip()
        if not (name_cn or name_en):
            continue
        key = (cas or "", name_cn, name_en)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "seq": len(rows) + 1,
                "cas_no": cas or False,
                "cas_raw": str(raw).strip() if raw else False,
                "name_cn": name_cn or False,
                "name_en": name_en or False,
                "reason": reason or False,
                "match_type": "both" if cas and (name_cn or name_en) else ("cas" if cas else "name"),
                "source_row": idx,
            }
        )
    return rows


def parse_cn_names(ws):
    rows = []
    seen = set()
    for idx, row in enumerate(ws.iter_rows(values_only=True), 1):
        if idx < 2:
            continue
        name = str(row[0] or "").strip()
        if not name or name == "名称":
            continue
        if name in seen:
            continue
        seen.add(name)
        rows.append(
            {
                "seq": len(rows) + 1,
                "name_cn": name,
                "match_type": "name",
                "source_row": idx,
            }
        )
    return rows


Banlist = env["qa.doc.banlist"]
Line = env["qa.doc.banlist.line"]

for spec in FILES:
    path = os.path.join(BAN_DIR, spec["file"])
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    source = get_source(path, spec["name"], spec["provider"], spec["version"])
    existing = Banlist.search(
        [("list_code", "=", spec["list_code"]), ("version_label", "=", spec["version"])],
        limit=1,
    )
    if existing:
        log("skip existing %s/%s lines=%s" % (spec["list_code"], spec["version"], existing.line_count))
        continue

    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    if spec["parser"] == "ru_cas":
        lines = parse_cas_sheet(wb["Sheet1"])
        extra = parse_ru_names(wb["Sheet2"])
        for line in extra:
            line["seq"] += len(lines)
        lines += extra
    elif spec["parser"] == "ru_92":
        lines = parse_ru_92(wb[wb.sheetnames[0]])
    elif spec["parser"] == "cn":
        lines = parse_cas_sheet(wb["Sheet1"])
        extra = parse_cn_names(wb["Sheet2"])
        for line in extra:
            line["seq"] += len(lines)
        lines += extra
    else:
        raise ValueError(spec["parser"])

    banlist = Banlist.create(
        {
            "name": spec["name"],
            "list_code": spec["list_code"],
            "version_label": spec["version"],
            "effective_from": spec["effective_from"],
            "source_id": source.id,
            "state": "active",
            "note": "imported from %s" % spec["file"],
        }
    )
    for start in range(0, len(lines), 500):
        chunk = lines[start : start + 500]
        for line in chunk:
            line["banlist_id"] = banlist.id
        Line.create(chunk)
    log("%s/%s lines=%s" % (spec["list_code"], spec["version"], len(lines)))

env.cr.commit()
log("committed")
