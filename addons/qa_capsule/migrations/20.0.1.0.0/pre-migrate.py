"""20.0.1.0.0 迁移：胶囊表前缀 qa_capsule_ → qa_cap_，香精主数据/台账归档出胶囊模块。

做三件事：
1. 表重命名（保留全部数据，Odoo 之后只补缺失列）；
2. 香精主数据/台账两张表改名为 qa_fla_legacy_*（表与数据留着，不建模型；
   由 qa_flavor 模块按《数据库架构 v1.1》重建后导入，确认无误再删）；
3. 旧序列编码 qa.capsule.order → qa.cap.order。
"""

RENAMES = [
    ("qa_capsule_order", "qa_cap_order"),
    ("qa_capsule_order_attachment_rel", "qa_cap_order_attachment_rel"),
    ("qa_capsule_schedule", "qa_cap_schedule"),
    ("qa_capsule_retention", "qa_cap_retention"),
    ("qa_capsule_label_issue", "qa_cap_label_issue"),
    ("qa_capsule_label_check", "qa_cap_label_check"),
    ("qa_capsule_particle_rule", "qa_cap_particle_rule"),
    ("qa_capsule_import", "qa_cap_import"),
    ("qa_capsule_physical_import", "qa_cap_physical_import"),
    ("qa_capsule_ledger_import", "qa_cap_ledger_import"),
    ("qa_capsule_image_import", "qa_cap_image_import"),
    ("qa_capsule_image_line", "qa_cap_image_line"),
]

ARCHIVE = [
    ("qa_capsule_flavor", "qa_fla_legacy_flavor"),
    ("qa_capsule_flavor_ledger", "qa_fla_legacy_flavor_ledger"),
]

# 模型重命名：ir_model_data 里的 model 列必须一起改，否则加载数据时会报
# "found record of different model"
MODELS = [
    ("qa.capsule.order", "qa.cap.order"),
    ("qa.capsule.schedule", "qa.cap.schedule"),
    ("qa.capsule.retention", "qa.cap.retention"),
    ("qa.capsule.label.issue", "qa.cap.label.issue"),
    ("qa.capsule.label.check", "qa.cap.label.check"),
    ("qa.capsule.particle.rule", "qa.cap.particle.rule"),
    ("qa.capsule.import", "qa.cap.import"),
    ("qa.capsule.physical.import", "qa.cap.physical.import"),
    ("qa.capsule.ledger.import", "qa.cap.ledger.import"),
    ("qa.capsule.image.import", "qa.cap.image.import"),
    ("qa.capsule.image.line", "qa.cap.image.line"),
]

ARCHIVED_MODELS = ["qa.capsule.flavor", "qa.capsule.flavor.ledger"]


def _exists(cr, table):
    cr.execute(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_name = %s",
        (table,),
    )
    return bool(cr.fetchone())


def migrate(cr, version):
    if not version:
        return
    for old, new in RENAMES + ARCHIVE:
        if _exists(cr, old) and not _exists(cr, new):
            cr.execute('ALTER TABLE "%s" RENAME TO "%s"' % (old, new))
    for old_model, new_model in MODELS:
        cr.execute(
            "UPDATE ir_model_data SET model = %s WHERE model = %s",
            (new_model, old_model),
        )
    for archived_model in ARCHIVED_MODELS:
        cr.execute("DELETE FROM ir_model_data WHERE model = %s", (archived_model,))
    cr.execute(
        "UPDATE ir_sequence SET code = 'qa.cap.order' WHERE code = 'qa.capsule.order'"
    )
