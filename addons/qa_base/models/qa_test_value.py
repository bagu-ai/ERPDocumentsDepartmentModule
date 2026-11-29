from odoo import fields, models


class QaTestValue(models.Model):
    """测点值：一次测量一行。内核唯一的实测事实源（原文另存 value_text）。"""

    _name = "qa.test.value"
    _description = "检验测点值"
    _order = "line_id, measure_id, id"

    line_id = fields.Many2one("qa.test.line", required=True, ondelete="cascade", index=True)
    test_id = fields.Many2one("qa.test", related="line_id.test_id", store=True, index=True)
    batch_id = fields.Many2one("qa.batch", related="line_id.test_id.batch_id", store=True, index=True)
    group_no = fields.Integer(related="line_id.test_id.group_no", store=True)
    measure_id = fields.Many2one("qa.measure", required=True, index=True)
    measure_code = fields.Char(related="measure_id.code", store=True, index=True)
    value_num = fields.Float(string="数值", digits=(12, 4))
    value_text = fields.Char(string="原文", help="原文保留：/、＜3、未检出、带单位数字")
    unit_text = fields.Char(string="单位文本")
    condition_num = fields.Float(string="条件值", digits=(12, 4), help="本次测量的条件，如折光 20℃")
    condition_text = fields.Char(string="条件原文")
    condition_unit = fields.Char(string="条件单位")
    parse_state = fields.Selection(
        [("ok", "已解析"), ("pending", "待确认"), ("na", "不适用"), ("failed", "解析失败")],
        default="ok",
        required=True,
    )
    note = fields.Char()

    _uniq = models.Constraint("unique (line_id, measure_id)", "同一测点行同一测量项只能有一个值")
