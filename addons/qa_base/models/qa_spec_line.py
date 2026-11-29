from odoo import fields, models


class QaSpecLine(models.Model):
    """规格行：按测量项给限值。判定必须引用这里（或胶囊旧宽表）的快照。"""

    _name = "qa.spec.line"
    _description = "规格行（按测量项）"
    _order = "spec_id, measure_id"

    spec_id = fields.Many2one("qa.spec", required=True, ondelete="cascade", index=True)
    measure_id = fields.Many2one("qa.measure", required=True, index=True)
    limit_min = fields.Float(string="下限", digits=(12, 4))
    limit_max = fields.Float(string="上限", digits=(12, 4))
    limit_text = fields.Char(string="限值原文", help="如 1.40±0.60kg.f≥95%、0.5～0.7")
    pass_rate_min = fields.Float(string="合格率下限(%)", digits=(6, 2))
    direction = fields.Selection(
        [("range", "区间"), ("min", "≥下限"), ("max", "≤上限"), ("equal", "等于"), ("none", "不判定")],
        help="留空则继承测量项",
    )
    gate_release = fields.Boolean(string="参与放行", default=True)
    note = fields.Char()

    _uniq = models.Constraint("unique (spec_id, measure_id)", "同一规格同一测量项只能有一行")
