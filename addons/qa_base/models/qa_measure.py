from odoo import fields, models


class QaMeasure(models.Model):
    """测量项字典：内核唯一的"测什么"定义，胶囊/香精/资料共用同一套 code。"""

    _name = "qa.measure"
    _description = "测量项字典"
    _order = "category, code"

    code = fields.Char(required=True, index=True, help="如 cap.pressure / fla.refractive_index")
    name = fields.Char(required=True)
    category = fields.Selection(
        [("capsule", "胶囊"), ("flavor", "香精"), ("general", "通用")],
        default="general",
        required=True,
        index=True,
    )
    value_type = fields.Selection(
        [("numeric", "数值"), ("text", "文本"), ("enum", "枚举"), ("bool", "是/否")],
        default="numeric",
        required=True,
    )
    uom_id = fields.Many2one("uom.uom", string="单位")
    unit_text = fields.Char(string="单位文本", help="无标准单位时用文本，如 ℃、%、kg.f")
    direction = fields.Selection(
        [("range", "区间"), ("min", "≥下限"), ("max", "≤上限"), ("equal", "等于"), ("none", "不判定")],
        default="range",
        required=True,
    )
    decimals = fields.Integer(default=2, help="显示与舍入位数")
    method = fields.Char(string="默认方法")
    active = fields.Boolean(default=True)
    note = fields.Char()

    _code_uniq = models.Constraint("unique (code)", "测量项编码不能重复")
