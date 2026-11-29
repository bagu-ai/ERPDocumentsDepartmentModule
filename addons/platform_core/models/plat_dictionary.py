from odoo import fields, models


class PlatDictionary(models.Model):
    _name = "plat.dictionary"
    _description = "数据字典"
    _order = "category, code"

    category = fields.Char(required=True, index=True)
    code = fields.Char(required=True)
    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    note = fields.Text()

    _code_uniq = models.Constraint(
        "unique (category, code)",
        "同一分类下编码不能重复",
    )
