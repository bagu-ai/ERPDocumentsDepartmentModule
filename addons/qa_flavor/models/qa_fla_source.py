from odoo import fields, models


class QaFlaSource(models.Model):
    """资料版本：一份原始文件（车间台账/报检单/厂家汇总/标样表）的一次登记。"""

    _name = "qa.fla.source"
    _description = "香精资料版本"
    _order = "received_at desc, id desc"

    name = fields.Char(string="资料名称/版本", required=True)
    kind = fields.Selection(
        [
            ("workshop_ledger", "车间台账"),
            ("arrival_ledger", "到货检测台账"),
            ("incoming_report", "来料报检单"),
            ("supplier_summary", "厂家报告汇总"),
            ("standard_list", "标样清单"),
            ("sensory", "感官评价"),
            ("other", "其他"),
        ],
        required=True,
        default="workshop_ledger",
        index=True,
    )
    attachment_id = fields.Many2one(
        "ir.attachment", string="原件", required=True, ondelete="restrict"
    )
    file_name = fields.Char(required=True)
    file_size = fields.Integer()
    mime_type = fields.Char()
    file_sha256 = fields.Char(string="文件 SHA-256", required=True, index=True)
    version_label = fields.Char(
        string="版本标注", help="如 车间台账-20261120、厂家汇总-20260615；回查时带出版本"
    )
    received_at = fields.Datetime(default=fields.Datetime.now, required=True)
    state = fields.Selection(
        [("active", "在用"), ("archived", "已归档")], default="active", required=True
    )
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    department_id = fields.Many2one("plat.department", default=lambda self: self.env.user.department_id)
    active = fields.Boolean(default=True)
    global_uid = fields.Char()
    note = fields.Text()

    _sha_uniq = models.Constraint(
        "unique (company_id, file_sha256)", "同一公司同一文件内容只能登记一个版本"
    )
