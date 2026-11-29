from odoo import fields, models


class QaFlaIncomingBasis(models.Model):
    """逐项取数依据：来料某测量项最终取值来自哪里（到货台账/厂家汇总/历史标样）。"""

    _name = "qa.fla.incoming.basis"
    _description = "来料逐项取数依据"
    _order = "incoming_id, measure_id, revision"

    incoming_id = fields.Many2one("qa.fla.incoming", required=True, ondelete="cascade", index=True)
    measure_id = fields.Many2one("qa.measure", required=True, index=True)
    basis_kind = fields.Selection(
        [
            ("temperature", "温度条件"),
            ("limit_range", "范围限值"),
            ("reading", "实测读数"),
            ("condition", "检测条件"),
            ("other", "其他"),
        ],
        required=True,
        default="limit_range",
    )
    source_id = fields.Many2one("qa.fla.source", string="依据文件版本", required=True, index=True)
    source_sheet = fields.Char(string="工作表")
    source_row = fields.Integer(string="行号")
    source_column = fields.Char(string="列")
    supplier_line_id = fields.Many2one("qa.fla.supplier.report.line", string="厂家识别行")
    raw_value = fields.Char(string="原文值")
    unit_text = fields.Char(string="单位")
    num_value = fields.Float(string="解析值", digits=(12, 5))
    limit_min = fields.Float(string="下限", digits=(12, 5))
    limit_max = fields.Float(string="上限", digits=(12, 5))
    compare_op = fields.Selection(
        [("eq", "="), ("le", "≤"), ("ge", "≥"), ("range", "区间"), ("none", "无")],
        default="range",
    )
    state = fields.Selection(
        [("candidate", "候选"), ("adopted", "采用"), ("superseded", "已替代")],
        default="candidate",
        required=True,
        index=True,
    )
    revision = fields.Integer(default=1, required=True)
    test_line_id = fields.Many2one("qa.test.line", string="检验明细")
    spec_version_id = fields.Char(string="规格版本")
    adopted_by = fields.Many2one("res.users", string="采用人")
    adopted_at = fields.Datetime(string="采用时间")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    department_id = fields.Many2one("plat.department", default=lambda self: self.env.user.department_id)
    active = fields.Boolean(default=True)
    global_uid = fields.Char()
    origin_type = fields.Char(default="incoming_basis")
    origin_id = fields.Integer()
    origin_name = fields.Char()
    note = fields.Char()

    _rev_uniq = models.Constraint(
        "unique (incoming_id, measure_id, basis_kind, revision)",
        "同一条来料同一测量项同一依据类型同一版本只能有一条",
    )

    def init(self):
        """同一测量项同一依据类型，同一时点只允许一条"采用"。"""
        self.env.cr.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS qa_fla_incoming_basis_adopted_uniq
                ON qa_fla_incoming_basis (incoming_id, measure_id, basis_kind)
             WHERE state = 'adopted'
            """
        )
