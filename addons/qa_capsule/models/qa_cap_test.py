from odoo import fields, models


class QaTest(models.Model):
    """胶囊对内核检验单的扩展：只加"订单"入口引用（P2 收敛到 qa.cap.test）。"""

    _inherit = "qa.test"

    order_id = fields.Many2one("qa.cap.order", string="订单", index=True)


class QaTestLine(models.Model):
    _inherit = "qa.test.line"

    order_id = fields.Many2one("qa.cap.order", related="test_id.order_id", store=True, index=True)


class QaJudgement(models.Model):
    _inherit = "qa.judgement"

    order_id = fields.Many2one("qa.cap.order", related="test_id.order_id", store=True, index=True)
