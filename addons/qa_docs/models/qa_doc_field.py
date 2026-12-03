from odoo import api, fields, models
from odoo.exceptions import ValidationError


class QaDocField(models.Model):
    """字段注册表：以后新增字段只加一行，不再改表结构。

    事实 qa.doc.fact 的 field_code 必须在这里登记；投影位引用事实时也校验。
    """

    _name = "qa.doc.field"
    _description = "资料字段注册表"
    _order = "sequence, code"

    code = fields.Char(string="字段编码", required=True, index=True)
    name = fields.Char(string="字段名称", required=True)
    data_type = fields.Selection(
        [
            ("text", "文本"),
            ("number", "数值"),
            ("integer", "整数"),
            ("date", "日期"),
            ("datetime", "日期时间"),
            ("boolean", "布尔"),
            ("enum", "枚举"),
        ],
        default="text",
        required=True,
    )
    unit = fields.Char(string="单位")
    enum_values = fields.Char(string="枚举值", help="逗号分隔；data_type=enum 时使用")
    entity_scope = fields.Selection(
        [
            ("product", "产品"),
            ("batch", "批次"),
            ("test", "检验"),
            ("comp", "成分"),
            ("document", "文档"),
            ("any", "通用"),
        ],
        default="any",
        required=True,
        index=True,
    )
    required = fields.Boolean(string="必填")
    owner = fields.Char(string="负责人")
    state = fields.Selection(
        [("active", "在用"), ("deprecated", "已停用")],
        default="active",
        required=True,
        index=True,
    )
    effective_version = fields.Char(string="生效版本", default="v1")
    source_ref = fields.Char(string="来源位置", help="如 05_事实 F25 / 04_素材 S1")
    sequence = fields.Integer(default=10)
    note = fields.Text()
    active = fields.Boolean(default=True)

    _code_uniq = models.Constraint("unique (code)", "字段编码不能重复")

    @api.constrains("data_type", "enum_values")
    def _check_enum_values(self):
        for rec in self:
            if rec.data_type == "enum" and not rec.enum_values:
                raise ValidationError("枚举字段必须填写枚举值。")
