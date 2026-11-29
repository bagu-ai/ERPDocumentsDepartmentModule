from odoo import fields, models


class QaSpec(models.Model):
    """内控规格（表头）：版本化，判定引用 spec.line 并快照版本。"""

    _name = "qa.spec"
    _description = "内控规格"
    _order = "product_id, version desc"

    product_id = fields.Many2one("product.product", index=True)
    customer_id = fields.Many2one("res.partner", string="客户")
    customer_name = fields.Char(string="客户名称（导入）")
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )
    # 原文列：只给人看，判定不读
    diameter_text = fields.Char(string="粒径原文")
    pressure_text = fields.Char(string="压力原文")
    ratio_text = fields.Char(string="压缩比原文")
    indentation_text = fields.Char(string="压陷量原文")
    order_diameter = fields.Float(string="订单粒径(mm)", digits=(6, 2))
    actual_diameter = fields.Float(string="实际粒径(mm)", digits=(6, 2))
    # 胶囊限值（过渡期保留；P2 迁到 qa.spec.line）
    diameter = fields.Float(string="粒径(mm)", digits=(6, 2))
    diameter_tol = fields.Float(string="粒径公差(mm)", default=0.1, digits=(6, 2))
    diameter_pass_min = fields.Float(string="粒径合格率下限(%)", default=95.0)
    pressure_min = fields.Float(string="压力下限")
    pressure_max = fields.Float(string="压力上限")
    ratio_min = fields.Float(string="压缩比下限")
    ratio_max = fields.Float(string="压缩比上限")
    min_particles = fields.Integer(string="与客户核算最少")
    particles_per_kg = fields.Integer(string="单公斤粒数")
    version = fields.Char(default="v1", required=True)
    state = fields.Selection(
        [("draft", "草稿"), ("approved", "已批准"), ("archived", "已归档")],
        default="approved",
        required=True,
    )
    approved_by = fields.Many2one("res.users", string="批准人")
    approved_at = fields.Datetime(string="批准时间")
    date_from = fields.Date(default=fields.Date.context_today)
    date_to = fields.Date()
    active = fields.Boolean(default=True)
    spec_line_ids = fields.One2many("qa.spec.line", "spec_id", string="规格行")
    note = fields.Text()
    security_level = fields.Integer(default=2, string="密级")
