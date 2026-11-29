from odoo import api, fields, models


class PlatSequence(models.Model):
    """业务单据序列：统一发号入口（底层用 ir.sequence，行锁保证并发不重号）。"""

    _name = "plat.sequence"
    _description = "业务单据序列"
    _order = "code"

    code = fields.Char(required=True, index=True, help="如 fla.incoming / qa.batch")
    name = fields.Char(required=True)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )
    prefix = fields.Char(help="如 FLA/IN/%(year)s/")
    padding = fields.Integer(default=5)
    period = fields.Selection(
        [("year", "按年重置"), ("month", "按月重置"), ("none", "不重置")],
        default="year",
        required=True,
    )
    sequence_id = fields.Many2one("ir.sequence", required=True, ondelete="cascade")
    active = fields.Boolean(default=True)
    note = fields.Char()

    _uniq = models.Constraint(
        "unique (code, company_id)", "同一公司同一序列编码只能有一条"
    )

    @api.model
    def _company(self, company_id=None):
        if company_id:
            return self.env["res.company"].browse(company_id)
        return self.env.company

    @api.model
    def ensure(self, code, name=None, prefix=None, padding=None, period=None, company_id=None):
        """取或建序列（幂等）。已有 ir.sequence（同 code）直接复用，保留历史编号。"""
        company = self._company(company_id)
        rec = self.search([("code", "=", code), ("company_id", "=", company.id)], limit=1)
        if rec:
            return rec
        seq = self.env["ir.sequence"].search(
            [("code", "=", code), ("company_id", "in", [company.id, False])], limit=1
        )
        padding = padding or 5
        period = period or "year"
        if not seq:
            seq = self.env["ir.sequence"].create(
                {
                    "name": name or code,
                    "code": code,
                    "company_id": company.id,
                    "prefix": prefix or "",
                    "padding": padding,
                    "use_date_range": False,
                }
            )
        return self.create(
            {
                "code": code,
                "name": name or seq.name or code,
                "company_id": company.id,
                "prefix": prefix or seq.prefix or "",
                "padding": padding,
                "period": period,
                "sequence_id": seq.id,
            }
        )

    @api.model
    def next(self, code, company_id=None, **kwargs):
        """取下一个号。同一公司并发安全由 ir.sequence 的 SELECT FOR UPDATE 保证。"""
        return self.ensure(code, company_id=company_id, **kwargs).sequence_id.next_by_id()
