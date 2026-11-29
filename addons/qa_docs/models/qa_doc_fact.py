from odoo import api, fields, models


class QaDocFact(models.Model):
    """事实：一个字段值一行。文档渲染只读事实，不读业务宽表。

    唯一性：同实体同字段同版本只留一条有效值（作废行不参与）。客户版/海关版行集合不同，
    所以 variant 必须进唯一键，不能由一个版本推另一个。
    """

    _name = "qa.doc.fact"
    _description = "资料事实"
    _order = "entity_type, entity_key, field_code, variant"

    entity_type = fields.Selection(
        [("product", "产品"), ("batch", "批次"), ("test", "检验"), ("document", "文档")],
        required=True,
        default="batch",
        index=True,
    )
    entity_key = fields.Char(string="业务键", required=True, index=True, help="如 HU-72164-2 或 批次键")
    field_code = fields.Char(string="字段编码", required=True, index=True, help="如 F25 压破力")
    value_text = fields.Char(string="文本值")
    value_num = fields.Float(string="数值", digits=(14, 4))
    unit = fields.Char(string="单位")
    raw_text = fields.Char(string="原文写法", help="纸上原样：20 Oct, 2026 / 17.00±5.00N,≥95.00")
    variant = fields.Selection(
        [("customer", "客户版"), ("customs", "海关版"), ("none", "不分版")],
        default="none",
        required=True,
        index=True,
    )
    null_reason = fields.Selection(
        [
            ("none", "有值"),
            ("na", "不适用"),
            ("not_detected", "未检出"),
            ("not_provided", "客户/供方未提供"),
            ("not_applicable", "非本模块职责"),
            ("technical_failure", "技术失败（OCR/ECHA 等）"),
        ],
        default="none",
        required=True,
    )
    state = fields.Selection(
        [("confirmed", "已确认"), ("pending", "待核"), ("conflict", "冲突"), ("void", "已作废")],
        default="pending",
        required=True,
        index=True,
    )
    source_id = fields.Many2one("qa.doc.source", string="来源素材", index=True)
    slice_id = fields.Many2one("qa.doc.source.slice", string="图证切片")
    confirmed_by = fields.Many2one("res.users", string="确认人")
    confirmed_at = fields.Datetime(string="确认时间")
    revision = fields.Integer(default=1, required=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    note = fields.Char()

    @api.model_create_multi
    def create(self, vals_list):
        # "先把旧值作废、再落新值"是常态操作；Odoo 的写是延迟 flush 的，
        # 不先落库会让部分唯一索引（state<>'void'）把已作废的行也算进去。
        self.env.flush_all()
        return super().create(vals_list)

    def init(self):
        """同一实体/字段/版本，只允许一条非作废事实。"""
        self.env.cr.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS qa_doc_fact_key_uniq
                ON qa_doc_fact (entity_type, entity_key, field_code, variant)
             WHERE state <> 'void'
            """
        )
