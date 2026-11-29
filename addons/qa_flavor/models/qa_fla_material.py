from odoo import api, fields, models

from .qa_fla_utils import normalize_key


class QaFlaMaterial(models.Model):
    """物料主数据：一物一号，编号唯一；同物料的多种写法放别名表。

    与平台产品（product.product）的对应必须显式登记并留核定人：
    共享批次（qa.batch）只认 product.product，香精表只认 qa.fla.material。
    """

    _name = "qa.fla.material"
    _description = "香精物料主数据"
    _order = "code"

    code = fields.Char(string="物料编号", required=True, index=True, help="保留前导零")
    name = fields.Char(string="物料名称", required=True)
    name_key = fields.Char(compute="_compute_name_key", store=True, index=True)
    cas_no = fields.Char(string="CAS 号", index=True)
    form = fields.Selection(
        [("liquid", "液体"), ("solid", "固体"), ("other", "其他")],
        default="liquid",
        required=True,
    )
    product_id = fields.Many2one(
        "product.product",
        string="平台产品",
        index=True,
        help="建共享批次用；未核定时为空，导入时不得擅自创建",
    )
    product_confirmed_by = fields.Many2one("res.users", string="产品对应核定人")
    product_confirmed_at = fields.Datetime(string="核定时间")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    note = fields.Char()
    alias_ids = fields.One2many("qa.fla.material.alias", "material_id", string="别名")

    _code_uniq = models.Constraint("unique (company_id, code)", "同一公司物料编号不能重复")

    @api.depends("name")
    def _compute_name_key(self):
        for rec in self:
            rec.name_key = normalize_key(rec.name)

    def init(self):
        """别名的唯一性按厂家区分：同一来源编码在 A 厂和 B 厂可以是不同物料。"""
        self.env.cr.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS qa_fla_material_alias_key_uniq
                ON qa_fla_material_alias
                   (company_id, source_kind, source_code, COALESCE(supplier_id, 0))
            """
        )


class QaFlaMaterialAlias(models.Model):
    """物料别名：每个来源/厂家的编号写法各一条，解决"月桂酸两份材料编号不一致"。"""

    _name = "qa.fla.material.alias"
    _description = "香精物料别名"
    _order = "material_id, source_kind"

    material_id = fields.Many2one("qa.fla.material", required=True, ondelete="cascade", index=True)
    source_kind = fields.Selection(
        [
            ("workshop_ledger", "车间台账"),
            ("incoming_report", "来料报检"),
            ("supplier_summary", "厂家汇总"),
            ("standard_list", "标样清单"),
            ("manual", "人工确认"),
        ],
        required=True,
        default="manual",
    )
    source_code = fields.Char(string="来源编号", required=True, index=True)
    supplier_id = fields.Many2one("res.partner", string="厂家", help="留空表示不限厂家")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    note = fields.Char()
