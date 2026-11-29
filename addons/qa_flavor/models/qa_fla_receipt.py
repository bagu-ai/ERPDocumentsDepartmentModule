from odoo import api, fields, models


class QaFlaReceipt(models.Model):
    """报检单头：整单一个号；行在 qa.fla.incoming，按（单头, 行号）唯一。

    原件没有单号时由平台序列发号，原单号存 origin_receipt_no；同单多行不会各发一个号。
    """

    _name = "qa.fla.receipt"
    _description = "香精来料报检单"
    _order = "receipt_no desc"
    _rec_name = "receipt_no"

    name = fields.Char(required=True, default="New", index=True)
    receipt_no = fields.Char(string="报检号", required=True, index=True)
    origin_receipt_no = fields.Char(string="原单号", index=True)
    source_id = fields.Many2one("qa.fla.source", string="原件版本", index=True)
    supplier_id = fields.Many2one("res.partner", string="供应商")
    report_department_id = fields.Many2one("plat.department", string="报检部门")
    document_date = fields.Date(string="报检日期")
    received_date = fields.Date(string="到货日期")
    line_ids = fields.One2many("qa.fla.incoming", "receipt_id", string="报检行")
    line_count = fields.Integer(compute="_compute_line_count")
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("submitted", "已报检"),
            ("testing", "检测中"),
            ("judged", "已判定"),
            ("closed", "已关闭"),
            ("cancelled", "已作废"),
        ],
        default="draft",
        required=True,
    )
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    department_id = fields.Many2one("plat.department", default=lambda self: self.env.user.department_id)
    active = fields.Boolean(default=True)
    global_uid = fields.Char()
    origin_type = fields.Char(default="incoming_report")
    origin_id = fields.Integer()
    origin_name = fields.Char()
    note = fields.Text()

    _no_uniq = models.Constraint("unique (company_id, receipt_no)", "同一公司报检号不能重复")

    @api.depends("line_ids")
    def _compute_line_count(self):
        for rec in self:
            rec.line_count = len(rec.line_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("receipt_no"):
                vals["receipt_no"] = self.env["plat.sequence"].next(
                    "fla.receipt", name="来料报检单", prefix="FLA/IN/%(year)s/", padding=4
                )
            vals["name"] = vals["receipt_no"]
        return super().create(vals_list)

    @api.model
    def _get_or_create(self, receipt_no=False, receipt_key=False, **vals):
        """导入用：按单号（或临时分组键）取或建单头。"""
        Receipt = self.env["qa.fla.receipt"]
        if receipt_no:
            found = Receipt.search([("receipt_no", "=", receipt_no)], limit=1)
            if found:
                return found
        if receipt_key:
            found = Receipt.search([("origin_receipt_no", "=", receipt_key)], limit=1)
            if found:
                return found
            vals.setdefault("origin_receipt_no", receipt_key)
        return Receipt.create(vals)
