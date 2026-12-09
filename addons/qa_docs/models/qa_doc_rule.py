import io
import os

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

_MODULE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 内置版式：模板记录没建、或者建了但没挂附件，就退回这几份（模块自带，与工作台同一批字节）
BUILTIN_DOCX = {
    "coa": "coa.docx",
    "tds_customer": "tds_customer.docx",
    "tds_customs": "tds_customs.docx",
    "pct_customer": "pct_customer.docx",
    "pct_customs": "pct_customs.docx",
    "msds_customer_ch": os.path.join("msds", "msds_customer_ch.docx"),
    "msds_customer_en": os.path.join("msds", "msds_customer_en.docx"),
    "msds_customs_ch": os.path.join("msds", "msds_customs_ch.docx"),
    "msds_customs_en": os.path.join("msds", "msds_customs_en.docx"),
}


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
            ("msds_customer_ch", "MSDS 客户版中文"),
            ("msds_customer_en", "MSDS 客户版英文"),
            ("msds_customs_ch", "MSDS 海关版中文"),
            ("msds_customs_en", "MSDS 海关版英文"),
            ("other", "其他"),
        ],
        required=True,
        index=True,
    )
    version = fields.Char(default="v1", required=True)
    partner_id = fields.Many2one(
        "res.partner", string="客户/发货商", index=True, ondelete="cascade",
        help="空=通用版式（谁都能用）；填了就只给这一家出，同一 doc_type 下它优先于通用版式",
    )
    attachment_id = fields.Many2one("ir.attachment", string="模板文件")
    anchor_schema = fields.Json(string="锚点结构")
    state = fields.Selection(
        [("active", "在用"), ("archived", "已归档")], default="active", required=True
    )
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    note = fields.Char()

    # 版本唯一要按「客户/发货商」分开算：通用版式 partner 为空，用 COALESCE 兜住 NULL
    _uniq_partner = models.UniqueIndex(
        "(doc_type, version, COALESCE(partner_id, 0))",
        "同类型 + 同客户/发货商 + 同一版本只能一条",
    )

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

    # ---- 取版式：客户/发货商专属 → 通用 → 内置 ---------------------------- #
    @api.model
    def builtin_path(self, doc_type):
        """这一类文档的模块内置版式路径（找不到就把该放哪说清楚）。"""
        rel = BUILTIN_DOCX.get(doc_type)
        path = os.path.join(_MODULE_DIR, "static", "docx", rel) if rel else ""
        if not path or not os.path.exists(path):
            raise UserError(
                "找不到 %s 的模板文件：%s\n\n"
                "要么在「文档模板」里给这一型模板挂上附件（可按客户/发货商挂专属版式），"
                "要么把工作台那份版式放到这个路径。"
                % (doc_type, path or "（这一类还没有内置版式）")
            )
        return path

    @api.model
    def resolve(self, doc_type, partner=None):
        """这一版到底用哪份模板：该客户/发货商的专属版式 → 通用版式 → 内置版式。

        返回 (src, 说明, 记录)：
          src  —— 模板记录挂了附件时是 BytesIO（直接喂 python-docx），否则是内置文件路径；
          说明 —— 写进产物的 template_text，回头能回答「这份按谁的版式印的」；
          记录 —— 命中的 qa.doc.template（走内置时是空记录）。
        """
        if doc_type not in BUILTIN_DOCX:
            raise UserError("不认识的模板类型：%s" % doc_type)
        for owner in ([partner, False] if partner else [False]):
            tpl = self.search(
                [
                    ("doc_type", "=", doc_type),
                    ("state", "=", "active"),
                    ("company_id", "=", self.env.company.id),
                    ("partner_id", "=", owner.id if owner else False),
                ],
                order="version desc, id desc",
                limit=1,
            )
            if not (tpl and tpl.attachment_id and tpl.attachment_id.raw):
                continue
            if owner:
                label = "「%s」专用版式 %s（%s）" % (owner.display_name, tpl.name, tpl.version)
            else:
                label = "%s（%s）" % (tpl.name, tpl.version)
            return io.BytesIO(tpl.attachment_id.raw), label, tpl
        path = self.builtin_path(doc_type)
        return path, "内置版式（%s）" % os.path.basename(path), self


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
