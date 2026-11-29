from odoo import fields, models


class PlatDepartment(models.Model):
    _name = "plat.department"
    _description = "部门/车间"
    _parent_store = True
    _order = "code"

    name = fields.Char(required=True)
    code = fields.Char(required=True, index=True)
    parent_id = fields.Many2one("plat.department", string="上级部门", index=True)
    parent_path = fields.Char(index=True)
    company_id = fields.Many2one(
        "res.company", default=lambda self: self.env.company, required=True
    )
    active = fields.Boolean(default=True)

    _code_uniq = models.Constraint("unique (code)", "部门编码不能重复")
