# -*- coding: utf-8 -*-
r"""把 YQ 52/53—2015 的添加剂名录导入 qa.doc.additive(.list)。

前置：先跑 scripts/parse_yq_additives.py 生成 data-samples/additives/*.json。

运行方式（Odoo shell）：
    exec(open(r'D:\odoo20\erp-qc\scripts\import_additives.py', encoding='utf-8').read())

幂等：同一名录同一版本再导一次是整份替换条目，不会翻倍。
"""

import hashlib
import io
import json
import os

BASE_DIR = r"D:\odoo20\erp-qc"
DATA_DIR = os.path.join(BASE_DIR, "data-samples", "additives")

FILES = [
    {"key": "yq52_2015", "standard_no": "YQ 52—2015", "published_on": "2015-01-12",
     "effective_on": "2015-02-01"},
    {"key": "yq53_2015", "standard_no": "YQ 53—2015", "published_on": "2015-01-12",
     "effective_on": "2015-02-01"},
]


def log(msg):
    print("[additives]", msg)


def load_one(spec):
    path = os.path.join(DATA_DIR, spec["key"] + ".json")
    with io.open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    with open(path, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()

    List = env["qa.doc.additive.list"]
    Item = env["qa.doc.additive"]
    lst = List.search(
        [("list_code", "=", data["list_code"]), ("version", "=", data["version"])], limit=1
    )
    vals = {
        "list_code": data["list_code"],
        "name": data["name"],
        "standard_no": spec["standard_no"],
        "version": data["version"],
        "published_on": spec["published_on"],
        "effective_on": spec["effective_on"],
        "source_file": data["source_file"],
        "source_sha256": digest,
        "state": "active",
    }
    if lst:
        lst.item_ids.unlink()
        lst.write(vals)
    else:
        lst = List.create(vals)

    rows = []
    for item in data["items"]:
        rows.append(
            {
                "list_id": lst.id,
                "table_code": item["table"] or "A.1",
                "seq": item["seq"],
                "name_cn": item["name_cn"],
                "name_en": item["name_en"],
                "cas_no": item["cas_no"] or False,
                "cas_raw": item["cas_raw"] or False,
                # 没 CAS 的条目不算「校验不过」（天然提取物本来就没有），别混成一类
                "cas_ok": bool(item["cas_ok"]) if item["cas_no"] else True,
                "page": item["page"],
            }
        )
    Item.create(rows)
    log("%s %s：%d 条（含 CAS %d，无 CAS %d，校验位不对 %d）"
        % (data["list_code"], data["version"], len(rows),
           len([r for r in rows if r["cas_no"]]),
           len([r for r in rows if not r["cas_no"]]),
           len([r for r in rows if r["cas_no"] and not r["cas_ok"]])))
    return lst


def run():
    for spec in FILES:
        load_one(spec)
    env.cr.commit()
    log("完成")


run()
