from odoo import api, fields, models


class QaSample(models.Model):
    """样品/抽样：批次下的一次抽样（胶囊抽检、香精来料报检各一行起步）。"""

    _name = "qa.sample"
    _description = "样品/抽样"
    _inherit = ["plat.trace.mixin"]
    _order = "batch_id, seq"

    name = fields.Char(required=True, copy=False, default="New", index=True)
    batch_id = fields.Many2one("qa.batch", required=True, ondelete="cascade", index=True)
    seq = fields.Integer(default=1, required=True)
    sample_point = fields.Char(string="抽样点/抽检对象")
    sampled_at = fields.Datetime(string="抽样时间")
    qty = fields.Float(string="抽样量", digits=(12, 3))
    uom_id = fields.Many2one("uom.uom", string="单位")
    state = fields.Selection(
        [("draft", "草稿"), ("testing", "检验中"), ("done", "已完成"), ("cancel", "已取消")],
        default="draft",
        required=True,
    )
    test_ids = fields.One2many("qa.test", "sample_id", string="检验单")
    company_id = fields.Many2one(related="batch_id.company_id", store=True, index=True)
    department_id = fields.Many2one("plat.department", default=lambda self: self.env.user.department_id)
    note = fields.Text()

    _uniq = models.Constraint("unique (batch_id, seq)", "同一批次样品序号不能重复")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "New":
                vals["name"] = self.env["plat.sequence"].next("qa.sample", name="样品", prefix="S/%(year)s/", padding=4)
        samples = super().create(vals_list)
        for sample in samples:
            self.env["plat.trace"].link(sample.batch_id, sample, "derived")
        return samples
