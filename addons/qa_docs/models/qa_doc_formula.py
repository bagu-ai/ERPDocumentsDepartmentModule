from odoo import fields, models


class QaDocFormula(models.Model):
    """配方组：一个产品×香精×版本一套成分；投放率是正式字段（不反算）。"""

    _name = "qa.doc.formula"
    _description = "配方组"
    _order = "product_id, formula_type, variant, version desc"

    formula_type = fields.Selection(
        [
            ("aroma", "香精配方"),
            ("shell", "壁材配方"),
            ("mixed", "混合配方"),
        ],
        string="配方类型",
        default="aroma",
        required=True,
        index=True,
        help="壁材配方选 shell；香精配方选 aroma。壁材不固定 10%，按产品/版本填写。",
    )
    name = fields.Char(required=True, default="/")
    product_id = fields.Many2one("product.product", string="产品", index=True)
    flavor_code = fields.Char(
        string="香精编号",
        required=True,
        default="-",
        index=True,
        help="产品级投放率没有香精维度时用占位符 -，避免唯一键因 NULL 失效",
    )
    variant = fields.Selection(
        [("customer", "客户版"), ("customs", "海关版")],
        string="配方版本",
        default="customer",
        required=True,
    )
    dosage_rate = fields.Float(
        string="香精投放率",
        digits=(6, 4),
        help="正式字段：0.9 / 1.0 / 0.85 由香精组提供，不由资料部反算；壁材配方不使用。",
    )
    version = fields.Char(string="版本", default="v1", required=True)
    effective_from = fields.Date(default=fields.Date.context_today)
    source_id = fields.Many2one("qa.doc.source", string="成分表来源")
    state = fields.Selection(
        [("draft", "草稿"), ("approved", "已批准"), ("archived", "已归档")],
        default="draft",
        required=True,
    )
    ingredient_ids = fields.One2many("qa.doc.ingredient", "formula_id", string="成分")
    line_count = fields.Integer(string="成分行数", compute="_compute_line_count")
    approval_count = fields.Integer(string="批准次数", compute="_compute_approval_count")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    note = fields.Text()

    _uniq = models.Constraint(
        "unique (product_id, flavor_code, variant, version)", "同产品同香精同版本只能一套配方"
    )

    def _compute_line_count(self):
        for rec in self:
            rec.line_count = len(rec.ingredient_ids)

    def _compute_approval_count(self):
        """这张配方被多少张**已定论**作业单用过（客户版/海关版任一挂上就算）。"""
        Batch = self.env["qa.doc.batch"]
        for rec in self:
            rec.approval_count = Batch.search_count([
                ("state", "=", "done"),
                "|",
                ("formula_customer_id", "=", rec.id),
                ("formula_customs_id", "=", rec.id),
            ])

    def action_view_batches(self):
        """看这张配方被哪些已定论的作业单用过。"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "已批准的作业单 · %s" % (self.display_name or ""),
            "res_model": "qa.doc.batch",
            "view_mode": "list,form",
            "domain": [
                ("state", "=", "done"),
                "|",
                ("formula_customer_id", "=", self.id),
                ("formula_customs_id", "=", self.id),
            ],
            "context": {},
        }


class QaDocIngredient(models.Model):
    """成分行：成品浓度与香精内浓度各存一份（成品=香精内×投放率，但两侧都要可核对）。"""

    _name = "qa.doc.ingredient"
    _description = "成分行"
    _order = "formula_id, seq"

    formula_id = fields.Many2one("qa.doc.formula", required=True, ondelete="cascade", index=True)
    seq = fields.Integer(default=1, required=True)
    material_name_cn = fields.Char(string="中文名", required=True)
    material_name_en = fields.Char(string="英文名")
    cas_no = fields.Char(string="CAS 号", index=True, help="已规范化的 CAS")
    cas_raw = fields.Char(string="CAS 原文", help="保留 Excel 日期污染原样，便于回溯")
    pct_flavor = fields.Float(string="香精内 %", digits=(8, 3))
    pct_finished = fields.Float(string="成品 %", digits=(8, 3))
    kind = fields.Selection(
        [
            ("aroma", "香气物质"),
            ("carrier", "载体 MCT"),
            ("shell", "壁材"),
            ("other", "其他"),
        ],
        default="aroma",
        required=True,
        help="MSDS 危害加和只算香气物质；壁材必须单独可追",
    )
    rule_version = fields.Char(string="计算规则版本")
    company_id = fields.Many2one(related="formula_id.company_id", store=True, index=True)
    note = fields.Char()

    _uniq = models.Constraint("unique (formula_id, seq)", "同一配方内行号不能重复")
