from odoo import fields, models


class PlatProductAlias(models.Model):
    """产品编号别名：一个产品在 TB / PM / HU / 客户 / 供应商 各有编号，统一映射到 product.product。

    平台主键永远以 product.product.id 为准；各体系的编号只做别名，不参与键。
    """

    _name = "plat.product.alias"
    _description = "产品编号别名"
    _order = "product_id, system"

    product_id = fields.Many2one("product.product", required=True, ondelete="cascade", index=True)
    system = fields.Selection(
        [
            ("tb", "TB 胶囊编号"),
            ("pm", "PM 客户编号"),
            ("hu", "HU 资料部编号"),
            ("customer", "客户产品编号"),
            ("supplier", "供应商编号"),
            ("internal", "内部编号"),
        ],
        required=True,
        default="tb",
    )
    code = fields.Char(string="编号", required=True, index=True)
    partner_id = fields.Many2one("res.partner", string="所属客户/供应商")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    note = fields.Char()

    _alias_uniq = models.Constraint(
        "unique (company_id, system, code)", "同一公司同一体系内编号不能重复"
    )
