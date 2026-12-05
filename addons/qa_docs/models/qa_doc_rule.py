from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class QaDocRule(models.Model):
    """规则：不是文字说明，是程序里的函数 + 生效版本。

    改了规则要新版本，旧文档才能回答"这批按哪版算的"。
    """

    _name = "qa.doc.rule"
    _description = "文档规则"
    _order = "code, effective_version"

    code = fields.Char(string="规则号", required=True, index=True, help="如 R1 成品浓度")
    name = fields.Char(string="输出", required=True, help="如 成品浓度")
    inputs = fields.Char(string="输入", help="如 香精内比例 × 投放率")
    algorithm = fields.Char(string="算法")
    condition = fields.Char(string="适用条件")
    code_location = fields.Char(string="程序位置", help="如 src/ingredients.py:derive_pct_finished")
    effective_version = fields.Char(string="生效版本", required=True, help="如 v3.20")
    active = fields.Boolean(default=True)
    note = fields.Char()

    _uniq = models.Constraint(
        "unique (code, effective_version)", "同一规则同一版本只能登记一条"
    )


class QaDocRuleRun(models.Model):
    """规则执行记录：哪份文档、用了哪条规则的哪一版、输入输出是什么。"""

    _name = "qa.doc.rule.run"
    _description = "规则执行记录"
    _order = "document_id, rule_id"

    document_id = fields.Many2one("qa.doc.document", required=True, ondelete="cascade", index=True)
    rule_id = fields.Many2one("qa.doc.rule", required=True, index=True)
    rule_version = fields.Char(string="执行版本", required=True)
    inputs = fields.Json(string="输入")
    output_text = fields.Char(string="输出")
    run_at = fields.Datetime(default=fields.Datetime.now, required=True)
    company_id = fields.Many2one(related="document_id.company_id", store=True, index=True)


class QaDocTemplate(models.Model):
    """模板版本：锚点 schema 跟模板一起版本化，避免模板改版后投影全错。"""

    _name = "qa.doc.template"
    _description = "文档模板"
    _order = "doc_type, version desc"

    name = fields.Char(required=True)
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
    version = fields.Char(default="v1", required=True)
    attachment_id = fields.Many2one("ir.attachment", string="模板文件")
    anchor_schema = fields.Json(string="锚点结构")
    state = fields.Selection(
        [("active", "在用"), ("archived", "已归档")], default="active", required=True
    )
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    note = fields.Char()

    _uniq = models.Constraint("unique (doc_type, version)", "同类型模板同一版本只能一条")

    def action_view(self):
        """浏览器里看模板（转 PDF）。"""
        self.ensure_one()
        if not self.attachment_id:
            raise UserError("这个模板还没有附件文件，先上传。")
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/template/%d/view" % self.id, "target": "self"}

    def action_download(self):
        """原始模板文件下载。"""
        self.ensure_one()
        if not self.attachment_id:
            raise UserError("这个模板还没有附件文件，先上传。")
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/template/%d/download" % self.id, "target": "self"}


class QaDocProjection(models.Model):
    """投影位：同一事实落到多份文档的哪个锚点。写锚点，不写行列号。"""

    _name = "qa.doc.projection"
    _description = "文档投影位"
    _order = "doc_type, anchor_part, sequence"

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
    anchor_part = fields.Char(string="锚点部分", required=True, help="如 表1 / 表2 成分区 / 页眉 3×4 表")
    anchor_field = fields.Char(string="锚点字段", required=True, help="如 Appearance / Issue Date")
    source_kind = fields.Selection(
        [("fact", "取事实"), ("rule", "取规则"), ("literal", "固定文字")],
        default="fact",
        required=True,
    )
    field_code = fields.Char(string="事实字段编码")
    rule_code = fields.Char(string="规则号")
    literal_text = fields.Char(string="固定文字")
    render_mode = fields.Char(string="渲染方式", help="直接引用 / 两行并排 / 实测+规格 / 成品浓度列")
    sequence = fields.Integer(default=10)
    template_id = fields.Many2one("qa.doc.template", index=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    note = fields.Char()

    _uniq = models.Constraint(
        "unique (template_id, anchor_part, anchor_field)", "同一模板同一锚点只能绑一个来源"
    )

    @api.constrains("source_kind", "field_code")
    def _check_field_code(self):
        for rec in self:
            if rec.source_kind != "fact" or not rec.field_code:
                continue
            exists = self.env["qa.doc.field"].search_count(
                [
                    ("code", "=", rec.field_code),
                    ("state", "=", "active"),
                    ("active", "=", True),
                ]
            )
            if not exists:
                raise ValidationError(
                    "投影位字段编码 %s 未在资料字段注册表中登记。" % rec.field_code
                )
