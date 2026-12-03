"""资料模块第一条竖切：HU-72164-2 / 201026-004。

数据快照由 data-samples/qa_doc_pilot.json 提供，源文件哈希在快照里校验。
运行方式（Odoo shell）：
    exec(open(r'...\scripts\import_doc_pilot.py', encoding='utf-8').read())
"""

import hashlib
import json
import os

JSON_PATH = r"d:\odoo20\erp-qc\data-samples\qa_doc_pilot.json"
BASE_DIR = os.path.dirname(os.path.dirname(JSON_PATH))


def log(msg):
    print("[pilot]", msg)


with open(JSON_PATH, encoding="utf-8") as f:
    data = json.load(f)

source_data = data["source"]
source_path = source_data["path"]
if not os.path.isabs(source_path):
    source_path = os.path.join(BASE_DIR, source_path)
with open(source_path, "rb") as f:
    content = f.read()
digest = hashlib.sha256(content).hexdigest()
if digest != source_data["sha256"]:
    raise RuntimeError("源文件哈希不一致：%s != %s" % (digest, source_data["sha256"]))

Source = env["qa.doc.source"]
source = Source.search([("file_sha256", "=", source_data["sha256"])], limit=1)
if not source:
    attachment = env["ir.attachment"].create(
        {
            "name": source_data["name"],
            "raw": content,
        }
    )
    source = Source.create(
        {
            "name": source_data["name"],
            "kind": "xlsx_ingredient",
            "attachment_id": attachment.id,
            "file_name": source_data["name"],
            "file_sha256": source_data["sha256"],
            "file_size": len(content),
            "version_label": source_data["version_label"],
            "provider": "资料部",
            "state": "active",
        }
    )
log("source %s" % source.id)

product_data = data["product"]
Product = env["product.product"]
product = Product.search([("default_code", "=", product_data["key"])], limit=1)
if not product:
    product = Product.create(
        {
            "name": product_data["name"],
            "default_code": product_data["key"],
            "type": "consu",
        }
    )
Alias = env["plat.product.alias"]
for system, code in product_data["aliases"].items():
    if not Alias.search(
        [("product_id", "=", product.id), ("system", "=", system), ("code", "=", code)],
        limit=1,
    ):
        Alias.create({"product_id": product.id, "system": system, "code": code})
log("product %s %s" % (product.id, product.display_name))

batch_data = data["batch"]
Batch = env["qa.batch"]
batch = Batch.search(
    [
        ("batch_type", "=", batch_data["batch_type"]),
        ("product_id", "=", product.id),
        ("lot_no", "=", batch_data["key"]),
        ("production_date", "=", batch_data["production_date"]),
    ],
    limit=1,
)
if not batch:
    batch = Batch.create(
        {
            "batch_type": batch_data["batch_type"],
            "product_id": product.id,
            "lot_no": batch_data["key"],
            "production_date": batch_data["production_date"],
            "state": "draft",
        }
    )
log("batch %s %s" % (batch.id, batch.name))

Fact = env["qa.doc.fact"]
for item in data["facts"]:
    vals = {
        "entity_type": item["entity_type"],
        "entity_key": item["entity_key"],
        "field_code": item["field_code"],
        "variant": item["variant"],
        "value_text": item.get("value_text") or False,
        "value_num": item.get("value_num") or 0.0,
        "unit": item.get("unit") or False,
        "raw_text": item.get("raw_text") or False,
        "source_fact_no": item.get("source_fact_no") or False,
        "source_id": source.id,
        "state": "confirmed",
        "product_id": product.id,
        "batch_id": batch.id
        if item["entity_type"] in ("batch", "test", "document")
        else False,
    }
    existing = Fact.search(
        [
            ("entity_type", "=", item["entity_type"]),
            ("entity_key", "=", item["entity_key"]),
            ("field_code", "=", item["field_code"]),
            ("variant", "=", item["variant"]),
            ("state", "!=", "void"),
        ],
        limit=1,
    )
    if existing:
        existing.write(vals)
    else:
        Fact.create(vals)
log("facts %s" % len(data["facts"]))

Formula = env["qa.doc.formula"]
Ingredient = env["qa.doc.ingredient"]
for variant, fdata in data["formulas"].items():
    formula = Formula.search(
        [
            ("product_id", "=", product.id),
            ("flavor_code", "=", data["flavor_code"]),
            ("variant", "=", variant),
            ("version", "=", fdata["version"]),
        ],
        limit=1,
    )
    if not formula:
        formula = Formula.create(
            {
                "name": "%s / %s / %s"
                % (product_data["key"], variant, fdata["version"]),
                "product_id": product.id,
                "flavor_code": data["flavor_code"],
                "variant": variant,
                "dosage_rate": fdata["dosage_rate"],
                "version": fdata["version"],
                "effective_from": batch_data["production_date"],
                "source_id": source.id,
                "state": "approved",
            }
        )
    for ing in fdata["ingredients"]:
        vals = {
            "formula_id": formula.id,
            "seq": ing["seq"],
            "material_name_cn": ing["material_name_cn"],
            "pct_finished": ing["pct_finished"],
            "pct_flavor": ing["pct_flavor"],
            "kind": ing["kind"],
            "rule_version": "pilot-v1",
        }
        existing = Ingredient.search(
            [("formula_id", "=", formula.id), ("seq", "=", ing["seq"])], limit=1
        )
        if existing:
            existing.write(vals)
        else:
            Ingredient.create(vals)
    log("formula %s %s" % (variant, len(fdata["ingredients"])))

Template = env["qa.doc.template"]
Projection = env["qa.doc.projection"]


def get_template(doc_type):
    template = Template.search(
        [("doc_type", "=", doc_type), ("version", "=", "pilot-v1")], limit=1
    )
    if not template:
        template = Template.create(
            {
                "name": "%s 模板（pilot）" % doc_type,
                "doc_type": doc_type,
                "version": "pilot-v1",
                "anchor_schema": {"sections": ["表头", "检测结果", "判定"]},
                "state": "active",
            }
        )
    return template


coa_tpl = get_template("coa")
tds_tpl = get_template("tds_customer")
anchors = [
    ("检测结果/粒径", "diameter.avg", "F22", "实测+规格"),
    ("检测结果/粒径通过率", "diameter.pass", "F24", "实测"),
    ("检测结果/压破力", "resistance", "F25", "实测+规格"),
    ("检测结果/压破力通过率", "resistance.pass", "F27", "实测"),
    ("检测结果/单粒重", "weight_pc", "F28", "实测+规格"),
    ("检测结果/高度", "break_distance", "F30", "实测+规格"),
]
for anchor_part, anchor_field, field_code, render_mode in anchors:
    if not Projection.search(
        [
            ("template_id", "=", coa_tpl.id),
            ("anchor_part", "=", anchor_part),
            ("anchor_field", "=", anchor_field),
        ],
        limit=1,
    ):
        Projection.create(
            {
                "doc_type": "coa",
                "anchor_part": anchor_part,
                "anchor_field": anchor_field,
                "source_kind": "fact",
                "field_code": field_code,
                "render_mode": render_mode,
                "template_id": coa_tpl.id,
                "sequence": 10,
            }
        )
log("templates %s %s" % (coa_tpl.id, tds_tpl.id))

Doc = env["qa.doc.document"]
Check = env["qa.doc.check"]


def get_doc(doc_type, template):
    doc = Doc.search(
        [
            ("product_id", "=", product.id),
            ("batch_id", "=", batch.id),
            ("doc_type", "=", doc_type),
            ("variant", "=", "customer"),
            ("revision", "=", 1),
        ],
        limit=1,
    )
    if not doc:
        doc = Doc.create(
            {
                "doc_type": doc_type,
                "product_id": product.id,
                "batch_id": batch.id,
                "entity_key": batch_data["key"],
                "variant": "customer",
                "template_id": template.id,
                "rule_version_set": "pilot-v1",
                "state": "draft",
            }
        )
    return doc


def ensure_pass_checks(doc):
    for item in data["checks"]["pass"]:
        fact = Fact.search(
            [
                ("batch_id", "=", batch.id),
                ("field_code", "=", item["field_code"]),
                ("state", "!=", "void"),
            ],
            limit=1,
        )
        vals = {
            "document_id": doc.id,
            "name": item["name"],
            "object_kind": "fact",
            "fact_id": fact.id if fact else False,
            "limit_text": item["limit_text"],
            "measured_num": item["measured"],
            "unit": item["unit"],
            "result": "pass",
            "null_reason": "none",
        }
        existing = Check.search(
            [("document_id", "=", doc.id), ("name", "=", item["name"])], limit=1
        )
        if existing:
            existing.write(vals)
        else:
            Check.create(vals)


def ensure_pending_checks(doc):
    for item in data["checks"]["pending"]:
        vals = {
            "document_id": doc.id,
            "name": item["name"],
            "object_kind": "measure",
            "measure_code": item["measure_code"],
            "limit_text": item["limit_text"],
            "result": "pending",
            "null_reason": "not_provided",
            "reason": item["reason"],
        }
        existing = Check.search(
            [("document_id", "=", doc.id), ("name", "=", item["name"])], limit=1
        )
        if existing:
            existing.write(vals)
        else:
            Check.create(vals)


coa = get_doc("coa", coa_tpl)
ensure_pass_checks(coa)
ensure_pending_checks(coa)
if coa.state == "draft":
    coa.signer_name = "pilot（升级前占位）"
    try:
        with env.cr.savepoint():
            coa.action_issue()
        log("CoA issued unexpectedly")
    except Exception as exc:
        log("CoA blocked as expected: %s" % exc)
else:
    log("CoA existing state %s" % coa.state)

tds = get_doc("tds_customer", tds_tpl)
ensure_pass_checks(tds)
if tds.state == "draft":
    tds.signer_name = "pilot（升级前占位）"
    tds.action_issue()
    log("TDS issued state=%s issue_count=%s" % (tds.state, tds.issue_count))
    action = tds.action_reissue()
    new_tds = Doc.browse(action["res_id"])
    log(
        "TDS reissued revision=%s old=%s new=%s"
        % (new_tds.revision, tds.state, new_tds.state)
    )
else:
    log("TDS existing state %s" % tds.state)

summary = env["qa.doc.check.summary"].search([("document_id", "=", coa.id)], limit=1)
if summary:
    log(
        "CoA summary: %s | pending=%s | %s"
        % (summary.summary_text, summary.pending_count, summary.pending_items)
    )

env.cr.commit()
log("committed")
