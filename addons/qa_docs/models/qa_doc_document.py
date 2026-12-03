from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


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
    first_issued_on = fields.Date(string="首次签发日", readonly=True, copy=False)
    issue_count = fields.Integer(string="累计签发次数", default=0, readonly=True, copy=False)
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
    signer_id = fields.Many2one(
        "res.users",
        string="签发人（系统用户）",
        help="不固定；每次签发时选择。外部/非系统用户可只填下面的姓名。",
    )
    signer_name = fields.Char(
        string="签发人姓名（快照）",
        help="签发时写入；选择系统用户时自动取用户姓名。",
    )
    signed_at = fields.Datetime(string="签发时间", readonly=True, copy=False)
    sign_note = fields.Char(string="签发/代签说明")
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

    @api.onchange("signer_id")
    def _onchange_signer_id(self):
        if self.signer_id:
            self.signer_name = self.signer_id.name

    def action_issue(self):
        """签发前校验：判定通过 + 签发人已填；签发人选择不固定，但必须留痕。"""
        can_issue = self.env.user.has_group(
            "qa_docs.group_docs_manager"
        ) or self.env.user.has_group("base.group_system")
        if not can_issue:
            raise UserError("只有资料组主管或系统管理员可以签发。")
        for doc in self:
            if doc.state != "draft":
                raise UserError("只有草稿状态的文档可以签发。")
            blocking = doc.check_ids.filtered(
                lambda c: c.result in ("fail", "pending")
                or c.null_reason == "technical_failure"
                or (
                    c.result == "na"
                    and (not c.reason or c.approval_state != "approved")
                )
            )
            if blocking:
                raise UserError(
                    "存在未通过、待核或未审批的不判定项，不能签发：%s"
                    % ", ".join(blocking.mapped("name") or ["判定"])
                )
            if not doc.signer_id and not doc.signer_name:
                raise UserError("请填写签发人后再签发。")
            if doc.signer_id:
                signer = doc.signer_id
                if not (
                    signer.has_group("qa_docs.group_docs_manager")
                    or signer.has_group("base.group_system")
                ):
                    raise UserError(
                        "签发人必须是资料组主管或系统管理员；外部签发请只填姓名并说明。"
                    )
            signer_name = doc.signer_id.name if doc.signer_id else doc.signer_name
            issued_on = doc.issued_on or fields.Date.context_today(doc)
            vals = {
                "state": "issued",
                "issued_on": issued_on,
                "signer_name": signer_name,
                "signed_at": fields.Datetime.now(),
                "issue_count": (doc.issue_count or 0) + 1,
            }
            if not doc.first_issued_on:
                vals["first_issued_on"] = issued_on
            doc.write(vals)
        return True

    def action_reissue(self):
        """重发：生成 revision+1 的新草稿，旧版作废并保留追溯链。"""
        self.ensure_one()
        doc = self
        if doc.state != "issued":
            raise UserError("只有已签发的文档可以重发。")
        if self.search_count([("supersedes_id", "=", doc.id)]):
            raise UserError("该版本已经重发过，不能重复生成新版本。")
        new = self.create(
            {
                "doc_type": doc.doc_type,
                "product_id": doc.product_id.id,
                "batch_id": doc.batch_id.id,
                "entity_key": doc.entity_key,
                "variant": doc.variant,
                "revision": doc.revision + 1,
                "state": "draft",
                "first_issued_on": doc.first_issued_on or doc.issued_on,
                "issue_count": doc.issue_count or 0,
                "template_id": doc.template_id.id,
                "rule_version_set": doc.rule_version_set,
                "supersedes_id": doc.id,
                "company_id": doc.company_id.id,
                "department_id": doc.department_id.id,
                "note": doc.note,
            }
        )
        doc.write(
            {
                "state": "void",
                "note": (doc.note or "")
                + "\n重发：%s（revision %s）" % (new.name, new.revision),
            }
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": new.id,
            "view_mode": "form",
            "target": "current",
        }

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
    banlist_id = fields.Many2one("qa.doc.banlist", string="禁用清单")
    banlist_line_id = fields.Many2one("qa.doc.banlist.line", string="命中条目")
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
    approval_state = fields.Selection(
        [("draft", "待审批"), ("approved", "已审批"), ("rejected", "已驳回")],
        default="draft",
        required=True,
        index=True,
        help="result=na 的判定必须审批通过后才能签发",
    )
    approved_by = fields.Many2one("res.users", string="审批人")
    approved_at = fields.Datetime(string="审批时间")
    approval_note = fields.Char(string="审批说明")
    company_id = fields.Many2one(related="document_id.company_id", store=True, index=True)

    def action_approve(self):
        for rec in self:
            rec.write(
                {
                    "approval_state": "approved",
                    "approved_by": self.env.user.id,
                    "approved_at": fields.Datetime.now(),
                }
            )
        return True

    def action_reject(self, reason=None):
        for rec in self:
            vals = {
                "approval_state": "rejected",
                "approved_by": self.env.user.id,
                "approved_at": fields.Datetime.now(),
            }
            if reason:
                vals["approval_note"] = reason
            rec.write(vals)
        return True

    @api.constrains("approval_state", "approved_by", "approved_at")
    def _check_approval_audit(self):
        for rec in self:
            if rec.approval_state == "approved" and (
                not rec.approved_by or not rec.approved_at
            ):
                raise ValidationError("审批通过时必须记录审批人和审批时间。")
