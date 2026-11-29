from odoo import fields, models


class QaCapsuleLabelIssue(models.Model):
    _name = "qa.cap.label.issue"
    _description = "标签领用台账"
    _order = "issue_date desc, id desc"

    batch_id = fields.Many2one("qa.batch", required=True, ondelete="cascade", index=True)
    label_type = fields.Selection(
        [("product", "产品标签"), ("sample", "样品标签"), ("other", "其他")],
        default="product",
        required=True,
    )
    qty = fields.Float(string="领用数量")
    printer_id = fields.Many2one("res.users", string="打印人")
    checker_id = fields.Many2one("res.users", string="内部核对人")
    issue_date = fields.Date(string="领用日期", default=fields.Date.context_today)
    note = fields.Char(string="备注")

    _uniq = models.Constraint(
        "unique (batch_id, label_type)", "同一批次同一类型标签只能有一条领用记录"
    )


class QaCapsuleLabelCheck(models.Model):
    _name = "qa.cap.label.check"
    _description = "标识核对台账"
    _order = "check_date desc, id desc"

    batch_id = fields.Many2one("qa.batch", required=True, ondelete="cascade", index=True)
    check_date = fields.Date(string="核对日期", default=fields.Date.context_today)
    checker_id = fields.Many2one(
        "res.users", string="核对人", default=lambda self: self.env.user
    )
    result = fields.Selection(
        [("pass", "一致"), ("fail", "不一致"), ("na", "未核对")],
        default="pass",
        required=True,
    )
    note = fields.Char(string="备注")

    _uniq = models.Constraint("unique (batch_id)", "同一批次只能有一条标识核对记录")
