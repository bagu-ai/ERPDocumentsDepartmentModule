from odoo import fields, models


class QaJudgement(models.Model):
    """判定：一个检验单 × 测量项 × 组 一条，revision 递增表示改判历史。"""

    _name = "qa.judgement"
    _description = "检验判定（按测量项）"
    _order = "test_id, measure_id, revision"

    test_id = fields.Many2one("qa.test", required=True, ondelete="cascade", index=True)
    measure_id = fields.Many2one("qa.measure", string="测量项", index=True)
    group_no = fields.Integer(default=1)
    revision = fields.Integer(default=1, required=True)
    # 兼容列：胶囊旧判定用 indicator，P2 删除
    indicator = fields.Selection(
        [
            ("pressure", "压力"),
            ("diameter", "粒径"),
            ("ratio", "压缩比"),
            ("indentation", "压陷量"),
        ],
    )
    spec_line_id = fields.Many2one("qa.spec.line", string="采用规格行")
    spec_version = fields.Char(string="规格版本")
    n_total = fields.Integer(string="样本数")
    n_ok = fields.Integer(string="合格数")
    pass_rate = fields.Float(string="合格率(%)", digits=(6, 2))
    mean = fields.Float(string="均值", digits=(10, 4))
    sd = fields.Float(string="标准差", digits=(10, 4))
    cv = fields.Float(string="变异系数(%)", digits=(8, 2))
    maximum = fields.Float(string="最大值", digits=(12, 4))
    minimum = fields.Float(string="最小值", digits=(12, 4))
    limit_min = fields.Float(string="下限", digits=(12, 4))
    limit_max = fields.Float(string="上限", digits=(12, 4))
    limit_text = fields.Char(string="限值原文")
    result = fields.Selection(
        [("pass", "合格"), ("fail", "不合格"), ("na", "不判定"), ("pending", "待判定")],
        required=True,
        default="pending",
    )
    reason = fields.Char(string="不判定/改判原因")
    supersedes_id = fields.Many2one("qa.judgement", string="替代的判定")
    decided_by = fields.Many2one("res.users", string="确认人")
    decided_at = fields.Datetime(string="确认时间")
    note = fields.Char()

    _uniq = models.Constraint("unique (test_id, indicator)", "同一检验单同一指标只能有一条判定")
    _uniq_measure = models.Constraint(
        "unique (test_id, measure_id, group_no, revision)",
        "同一检验单同一测量项同一组同一版本只能有一条判定",
    )
