"""20.0.1.205.0：文档模板按「客户/发货商」分版式。

- qa.doc.template 新增 partner_id（空 = 通用版式），唯一约束从
  unique(doc_type, version) 换成表达式唯一索引
  unique(doc_type, version, COALESCE(partner_id, 0))；
- Odoo 不会自动删除「模型里已不存在的表对象」，旧约束
  qa_doc_template_uniq 必须在这里先删掉，否则同一 doc_type+version
  只能存一条，永远绑不了第二个客户的版式。

回滚步骤（降级回 20.0.1.204.0 之前需要手工执行）：
1. 先删掉每条 (doc_type, version) 只保留一条的记录：
   DELETE FROM qa_doc_template a USING qa_doc_template b
   WHERE a.doc_type = b.doc_type AND a.version = b.version AND a.id > b.id;
   （或把多余的行改成 status='archived' 之外的方式先导出备份）
2. DROP INDEX IF EXISTS qa_doc_template_uniq_partner;
3. ALTER TABLE qa_doc_template ADD CONSTRAINT qa_doc_template_uniq
   UNIQUE (doc_type, version);
4. ALTER TABLE qa_doc_template DROP COLUMN IF EXISTS partner_id;
5. 把 ir_model_fields / ir_model_data 里 partner_id 相关残留清掉（或直接
   用降级后的模块版本跑一次 -u qa_docs，Odoo 会自己清理字段）。
"""

DROPS = [
    ("qa_doc_template", "qa_doc_template_uniq"),
]


def _table_exists(cr, table):
    cr.execute(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_name = %s",
        (table,),
    )
    return bool(cr.fetchone())


def migrate(cr, version):
    if not version:
        return
    for table, constraint in DROPS:
        if not _table_exists(cr, table):
            continue
        cr.execute(
            'ALTER TABLE "%s" DROP CONSTRAINT IF EXISTS "%s"' % (table, constraint)
        )
