r"""批量导入产品主数据（product.product），给资料部建作业单时挑。

为什么要这个脚本：产品主数据是共享层（product.product），资料部只读使用、不自己造。
生产库现在只有 2 个试点产品（HU-72164-2 / HU-72260-2B），要按真实目录建作业单，
先把产品建进去。

用法（Odoo shell）：
    exec(open(r'D:\odoo20\erp-qc\scripts\import_products.py', encoding='utf-8').read())
文件：data-samples/products.xlsx，两列：编号（default_code）| 名称（name）
    表头随便写，认「编号/编码/code」与「名称/品名/name」；读第一个 sheet。
幂等：按 default_code 认，已有就更新名称、没有才建；不会重复建。
"""

import os

import openpyxl

BASE_DIR = r"D:\odoo20\erp-qc"
PATH = os.path.join(BASE_DIR, "data-samples", "products.xlsx")


def log(msg):
    print("[products]", msg)


def read_rows(path):
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not rows:
        raise ValueError("表是空的")
    head = [str(c or "").strip() for c in rows[0]]
    i_code = next((i for i, h in enumerate(head) if any(k in h.lower() for k in ("编号", "编码", "code", "料号"))), 0)
    i_name = next((i for i, h in enumerate(head) if any(k in h.lower() for k in ("名称", "品名", "name"))), 1)
    out = []
    for row in rows[1:]:
        row = list(row) + ["", ""]
        code = str(row[i_code] or "").strip()
        name = str(row[i_name] or "").strip()
        if code or name:
            out.append((code, name))
    return out


def run():
    if not os.path.exists(PATH):
        raise SystemExit("没有 %s：放一份两列（编号 / 名称）的 xlsx 再跑" % PATH)
    rows = read_rows(PATH)
    log("读到 %d 行" % len(rows))
    Product = env["product.product"]
    made, updated, skipped = 0, 0, 0
    for code, name in rows:
        if not code and not name:
            continue
        domain = [("default_code", "=", code)] if code else [("name", "=", name)]
        found = Product.search(domain, limit=1)
        if found:
            if name and found.name != name:
                found.write({"name": name})
                updated += 1
            else:
                skipped += 1
            continue
        Product.create({"name": name or code, "default_code": code or False})
        made += 1
    env.cr.commit()
    log("新建 %d，更新 %d，已存在 %d" % (made, updated, skipped))


run()
