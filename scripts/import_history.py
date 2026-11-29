# 历史数据导入（支持大文件：xlsx 流式 / csv 流式 / 分块提交 / 断点续跑）
# 用法（在 Odoo shell 中执行）：
#   IMPORT_FILE=/data/import/history.xlsx IMPORT_APPLY=0 IMPORT_CHUNK=500 \
#     odoo-bin shell -d odoo_qc --addons-path=... < scripts/import_history.py
# 说明：
#   - 默认 dry-run，不写库；IMPORT_APPLY=1 才写库
#   - 大文件不要走网页上传，先拷到服务器 /data/import 再用本脚本
#   - 断点：每 IMPORT_CHUNK 行写 checkpoint 文件，失败后重跑自动跳过已处理行
import csv
import json
import os
from datetime import date, datetime
from pathlib import Path

FILE = os.environ.get("IMPORT_FILE")
APPLY = os.environ.get("IMPORT_APPLY") == "1"
DEPT_CODE = os.environ.get("IMPORT_DEPT", "")
LIMIT = int(os.environ.get("IMPORT_LIMIT", "0"))
CHUNK = int(os.environ.get("IMPORT_CHUNK", "500"))
CHECKPOINT = os.environ.get("IMPORT_CHECKPOINT", "/tmp/import_checkpoint.json")

assert FILE and os.path.exists(FILE), "IMPORT_FILE 不存在"
path = Path(FILE)


def iter_rows():
    """逐行产出 dict；xlsx 用 read_only 流式读，csv 直接流式读。"""
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                yield {k.strip(): v for k, v in row.items() if k}
        return
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["批次"] if "批次" in wb.sheetnames else wb.active
    rows = ws.iter_rows(values_only=True)
    headers = [str(h).strip() if h is not None else "" for h in next(rows)]
    for row in rows:
        if not any(row):
            continue
        yield dict(zip(headers, row))
    wb.close()


def load_checkpoint():
    if not APPLY:
        return 0
    try:
        return int(json.loads(Path(CHECKPOINT).read_text()).get("last_row", 0))
    except (OSError, ValueError):
        return 0


def save_checkpoint(row_no):
    if APPLY:
        Path(CHECKPOINT).write_text(json.dumps({"last_row": row_no}))


dept = None
if DEPT_CODE:
    dept = env["plat.department"].search([("code", "=", DEPT_CODE)], limit=1)
    assert dept, f"部门编码不存在: {DEPT_CODE}"

Product = env["product.product"]
Batch = env["qa.batch"]
Test = env["qa.test"]


def parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d"):
            try:
                return datetime.strptime(value.strip(), fmt).date()
            except ValueError:
                continue
    return None


start_row = load_checkpoint()
ok = skipped = failed = 0
errors = []
processed = 0

for idx, row in enumerate(iter_rows(), start=2):
    if idx <= start_row:
        continue
    if LIMIT and processed >= LIMIT:
        break
    processed += 1
    code = str(row.get("product_code") or "").strip()
    lot = str(row.get("lot_no") or "").strip()
    pdate = parse_date(row.get("production_date"))
    try:
        qty = float(row.get("qty") or 0)
    except (TypeError, ValueError):
        qty = 0
    if not code or not lot or not pdate or qty <= 0:
        failed += 1
        errors.append(f"行{idx}: 必填缺失或数量非法")
        continue
    product = Product.search([("default_code", "=", code)], limit=1)
    if not product:
        failed += 1
        errors.append(f"行{idx}: 物料编码不存在 {code}")
        continue
    exists = Batch.search([("product_id", "=", product.id), ("lot_no", "=", lot)], limit=1)
    if exists:
        skipped += 1
        continue
    if APPLY:
        batch = Batch.create({
            "product_id": product.id,
            "lot_no": lot,
            "production_date": pdate,
            "qty": qty,
            "origin": "history-import",
            "department_id": dept.id if dept else False,
            "note": str(row.get("note") or ""),
        })
        test_type = str(row.get("test_type") or "").strip()
        if test_type:
            Test.create({
                "batch_id": batch.id,
                "test_type": test_type,
                "instrument": str(row.get("instrument") or ""),
                "note": "history-import",
            })
        if processed % CHUNK == 0:
            env.cr.commit()
            save_checkpoint(idx)
            print(f"CHECKPOINT row={idx} ok={ok} skipped={skipped} failed={failed}")
    ok += 1

print(f"IMPORT rows={processed} ok={ok} skipped={skipped} failed={failed} apply={APPLY} chunk={CHUNK}")
for e in errors[:50]:
    print("ERROR", e)
if APPLY:
    env.cr.commit()
    save_checkpoint(idx if processed else start_row)
    print("IMPORT COMMITTED")
else:
    print("DRY-RUN: 未写库，设置 IMPORT_APPLY=1 执行")
