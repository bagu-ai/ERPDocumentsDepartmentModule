from odoo import fields, models


class QaCapsuleRetention(models.Model):
    _name = "qa.cap.retention"
    _description = "留样台账"
    _order = "retention_date desc, id desc"

    batch_id = fields.Many2one("qa.batch", required=True, ondelete="cascade", index=True)
    retention_date = fields.Date(
        string="留样日期", required=True, default=fields.Date.context_today
    )
    qty = fields.Float(string="留样数量(g)")
    location = fields.Char(string="存放地点", default="品管部留样室")
    operator_id = fields.Many2one(
        "res.users", string="留样人", default=lambda self: self.env.user
    )
    note = fields.Char(string="备注")

    _uniq = models.Constraint("unique (batch_id)", "同一批次只能有一条留样记录")
