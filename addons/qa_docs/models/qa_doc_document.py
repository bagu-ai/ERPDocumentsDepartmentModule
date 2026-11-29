from odoo import api, fields, models
from odoo.exceptions import UserError


class QaDocDocument(models.Model):
    """文档：CoA / TDS / PCT / MSDS 的一份具体产出，带版本与作废链。"""

    _name = "qa.doc.document"
    _description = "品管文档"
    _order = "id desc"

    name = fields.Char(string="文档号", required=True, default="New", index=True)
    doc_type = fields.Selection(
        [
            ("coa", "CoA"),
            ("tds_customer", "TDS 客户版"),
            ("tds_customs", "TDS 海关版"),
            ("pct_customer", "PCT 客户版"),
            ("pct_customs", "PCT 海关版"),
            ("msds_cn", "MSDS 中文"),
            ("msds_en", "MSDS 英文"),
            ("other", "其他"),
        ],
        required=True,
        index=True,
    )
    product_id = fields.Many2one("product.product", string="产品", index=True)
    batch_id = fields.Many2one("qa.batch", string="批次", index=True)
    entity_key = fields.Char(string="业务键", help="固化产品/批次标识，便于事实回查")
    variant = fields.Selection(
        [("customer", "客户版"), ("customs", "海关版"), ("none", "不分版")],
        default="none",
        required=True,
    )
    revision = fields.Integer(default=1, required=True)
    state = fields.Selection(
        [("draft", "草稿"), ("issued", "已签发"), ("void", "已作废")],
        default="draft",
        required=True,
    )
    issued_on = fields.Date(string="签发日")
    expiry = fields.Date(string="到期日", help="规则 R7：生产日 +365 −1 天")
    template_id = fields.Many2one("qa.doc.template", string="模板版本")
    rule_version_set = fields.Char(string="规则版本集", help="如 R1@v3.20;R7@v3.10")
    attachment_id = fields.Many2one("ir.attachment", string="产出文件")
    verify_state = fields.Selection(
        [("pending", "未回读"), ("ok", "回读一致"), ("diff", "回读不一致")],
        default="pending",
        required=True,
        help="doc→fact 回读校验结果",
    )
    supersedes_id = fields.Many2one("qa.doc.document", string="替代的旧版")
    check_ids = fields.One2many("qa.doc.check", "document_id", string="判定")
    run_ids = fields.One2many("qa.doc.rule.run", "document_id", string="规则执行")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    department_id = fields.Many2one("plat.department", default=lambda self: self.env.user.department_id)
    active = fields.Boolean(default=True)
    global_uid = fields.Char()
    note = fields.Text()

    _uniq = models.Constraint(
        "unique (product_id, batch_id, doc_type, variant, revision)",
        "同产品同批次同类型同版本只能一份文档",
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "New":
                vals["name"] = self.env["plat.sequence"].next(
                    "qa.doc.document", name="品管文档", prefix="DOC/%(year)s/", padding=4
                )
        return super().create(vals_list)

    def action_issue(self):
        """签发前校验：存在技术失败/未通过的判定，不得签发（D17）。"""
        for doc in self:
            blocking = doc.check_ids.filtered(
                lambda c: c.result in ("fail", "pending") or c.null_reason == "technical_failure"
            )
            if blocking:
                raise UserError(
                    "存在未通过或技术失败的判定，不能签发：%s"
                    % ", ".join(blocking.mapped("name") or ["判定"])
                )
            doc.write({"state": "issued", "issued_on": doc.issued_on or fields.Date.context_today(doc)})
        return True

    def action_void(self, reason=None):
        for doc in self:
            doc.write({"state": "void", "note": (doc.note or "") + ("\n作废：%s" % reason if reason else "")})
        return True


class QaDocCheck(models.Model):
    """判定行：一个实测 × 一条限值（N:N 用行数表达）。

    限值必须带来源文件、版本与校验和，否则一年后答不出"按哪版判的"。
    """

    _name = "qa.doc.check"
    _description = "文档判定"
    _order = "document_id, id"

    name = fields.Char(string="判定项", required=True, default="New")
    document_id = fields.Many2one("qa.doc.document", required=True, ondelete="cascade", index=True)
    object_kind = fields.Selection(
        [("fact", "事实"), ("measure", "检验测点"), ("formula", "配方合计")],
        default="fact",
        required=True,
    )
    fact_id = fields.Many2one("qa.doc.fact", string="事实")
    measure_code = fields.Char(string="测量项编码", help="如 cap.pressure / fla.density")
    limit_source_id = fields.Many2one("qa.doc.source", string="限值来源文件")
    source_version = fields.Char(string="来源版本")
    limit_checksum = fields.Char(string="来源校验和", help="文件 SHA-256，回答按哪版判的")
    limit_min = fields.Float(string="下限", digits=(14, 4))
    limit_max = fields.Float(string="上限", digits=(14, 4))
    limit_text = fields.Char(string="限值原文")
    measured_num = fields.Float(string="实测值", digits=(14, 4))
    measured_text = fields.Char(string="实测原文")
    unit = fields.Char(string="单位")
    result = fields.Selection(
        [("pass", "合格"), ("fail", "不合格"), ("na", "不判定"), ("pending", "待核")],
        default="pending",
        required=True,
        index=True,
    )
    null_reason = fields.Selection(
        [
            ("none", "有值"),
            ("na", "不适用"),
            ("not_detected", "未检出"),
            ("not_provided", "未提供"),
            ("technical_failure", "技术失败"),
        ],
        default="none",
    )
    reason = fields.Char(string="说明")
    checked_at = fields.Datetime(default=fields.Datetime.now)
    company_id = fields.Many2one(related="document_id.company_id", store=True, index=True)
