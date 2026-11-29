"""20.0.2.0.0：报检单改单头+行（单号在单头），别名唯一改按厂家区分。

- 去掉旧的 unique(company_id, receipt_no)：一单多行会冲突；
- 去掉旧的别名唯一（不含厂家）：改为表达式唯一索引（含 COALESCE(supplier_id,0)）。
"""

DROPS = [
    ("qa_fla_incoming", "qa_fla_incoming_receipt_uniq"),
    ("qa_fla_material_alias", "qa_fla_material_alias_alias_uniq"),
]


def migrate(cr, version):
    if not version:
        return
    for table, constraint in DROPS:
        cr.execute(
            'ALTER TABLE "%s" DROP CONSTRAINT IF EXISTS "%s"' % (table, constraint)
        )
