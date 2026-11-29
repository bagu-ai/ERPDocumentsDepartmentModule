from odoo import api, fields, models

from .qa_fla_utils import normalize_key


class QaFlaSupplierReportLine(models.Model):
    """厂家报告识别行：一行 = 汇总工作簿的一个物理行（液体 640 行、固体 47 行）。"""

    _name = "qa.fla.supplier.report.line"
    _description = "厂家报告识别行"
    _order = "source_id, source_sheet, source_row"

    source_id = fields.Many2one("qa.fla.source", required=True, ondelete="cascade", index=True)
    source_sheet = fields.Char(string="工作表", required=True)
    source_row = fields.Integer(string="行号", required=True)
    seq_no = fields.Char(string="A 列序号原文")
    material_form = fields.Selection(
        [("liquid", "液体"), ("solid", "固体"), ("other", "其他")],
        required=True,
        default="liquid",
    )
    material_id = fields.Many2one("qa.fla.material", string="物料", index=True)
    material_name = fields.Char(string="物料名称", required=True)
    name_key = fields.Char(compute="_compute_name_key", store=True, index=True)
    material_code = fields.Char(string="物料编号")
    cas_no = fields.Char(string="CAS 号", index=True)
    production_date = fields.Date(string="生产日期")
    # 折光（液体 F/G/H）
    refractive_temp_text = fields.Char(string="折光温度原文")
    refractive_reading_text = fields.Char(string="折光读数原文")
    refractive_min = fields.Float(string="折光下限", digits=(12, 5))
    refractive_max = fields.Float(string="折光上限", digits=(12, 5))
    refractive_limit_text = fields.Char(string="折光范围原文", help="保留单侧界限与比较符")
    # 密度（液体 I/J/K）
    density_temp_text = fields.Char(string="密度温度原文")
    density_reading_text = fields.Char(string="密度读数原文")
    density_min = fields.Float(string="密度下限", digits=(12, 5))
    density_max = fields.Float(string="密度上限", digits=(12, 5))
    density_limit_text = fields.Char(string="密度范围原文")
    color_text = fields.Char(string="颜色原文")
    # 含量（固体 F/G/H）
    content_reading_text = fields.Char(string="含量读数原文")
    content_num = fields.Float(string="含量读数", digits=(12, 4))
    content_requirement_text = fields.Char(string="含量要求原文")
    content_min = fields.Float(string="含量下限", digits=(12, 4))
    content_max = fields.Float(string="含量上限", digits=(12, 4))
    attachment_id = fields.Many2one("ir.attachment", string="原报告附件")
    supplier_id = fields.Many2one("res.partner", string="厂家")
    supplier_lot_no = fields.Char(string="厂家批号")
    page_no = fields.Char(string="页码")
    parse_state = fields.Selection(
        [("ok", "已解析"), ("pending", "待确认"), ("na", "不适用"), ("failed", "解析失败")],
        default="pending",
        required=True,
    )
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    department_id = fields.Many2one("plat.department", default=lambda self: self.env.user.department_id)
    active = fields.Boolean(default=True)
    global_uid = fields.Char()
    origin_type = fields.Char(default="supplier_summary")
    origin_id = fields.Integer()
    origin_name = fields.Char()
    note = fields.Char()

    _row_uniq = models.Constraint(
        "unique (company_id, source_id, source_sheet, source_row)",
        "同一来源版本同一工作表同一行只能有一条识别行",
    )

    @api.depends("material_name")
    def _compute_name_key(self):
        for rec in self:
            rec.name_key = normalize_key(rec.material_name)
