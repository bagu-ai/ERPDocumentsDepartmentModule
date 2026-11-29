from odoo import api, fields, models

from .qa_fla_utils import PLACEHOLDER, normalize_key


class QaFlaStandard(models.Model):
    """标样：一个标样号一条；同一物料允许有多份合法标样；历史号原样保留。"""

    _name = "qa.fla.standard"
    _description = "香精标样"
    _order = "name desc"

    name = fields.Char(string="标样号", required=True, index=True)
    series = fields.Char(string="号段", default=PLACEHOLDER, help="年份/批次段，解决跨年重号")
    origin_no = fields.Char(string="原文号")
    material_id = fields.Many2one("qa.fla.material", string="物料", index=True)
    material_code = fields.Char(string="原料编号")
    material_name = fields.Char(string="原料名称", required=True)
    name_key = fields.Char(compute="_compute_keys", store=True, index=True)
    match_key = fields.Char(compute="_compute_keys", store=True, index=True)
    generated_key = fields.Char(string="本系统新增标样匹配键", index=True)
    production_date = fields.Date(string="标样生产日期")
    source_id = fields.Many2one("qa.fla.source", string="历史标样原件")
    source_sheet = fields.Char(string="原表工作表")
    source_row = fields.Integer(string="原表行号")
    # 免出不在标样档：一笔来料/一张执行单才可能免出，见 qa.fla.incoming / qa.fla.production
    state = fields.Selection(
        [("active", "在用"), ("void", "作废")], default="active", required=True
    )
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    department_id = fields.Many2one("plat.department", default=lambda self: self.env.user.department_id)
    active = fields.Boolean(default=True)
    global_uid = fields.Char()
    note = fields.Char()

    _no_uniq = models.Constraint(
        "unique (company_id, series, name)", "同一公司同一号段内标样号不能重复"
    )

    @api.depends("material_name", "material_code")
    def _compute_keys(self):
        for rec in self:
            rec.name_key = normalize_key(rec.material_name)
            rec.match_key = "%s|%s" % (normalize_key(rec.material_code), rec.name_key)
