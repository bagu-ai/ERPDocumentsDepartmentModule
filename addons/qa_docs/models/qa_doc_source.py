from odoo import fields, models


class QaDocSource(models.Model):
    """素材：一张扫描图、一份成分表、一套禁用清单、一份模板。每个值都要追得到它。"""

    _name = "qa.doc.source"
    _description = "资料素材"
    _order = "received_at desc, id desc"

    name = fields.Char(required=True)
    kind = fields.Selection(
        [
            ("scan_image", "扫描图"),
            ("xlsx_ingredient", "成分表"),
            ("xlsx_banlist", "禁用清单"),
            ("docx_template", "Word 模板"),
            ("pdf_template", "PDF 模板"),
            ("formula_shell", "壁材配方"),
            ("other", "其他"),
        ],
        required=True,
        default="scan_image",
        index=True,
    )
    attachment_id = fields.Many2one("ir.attachment", string="原件", required=True, ondelete="restrict")
    file_name = fields.Char(required=True)
    file_sha256 = fields.Char(string="SHA-256", required=True, index=True)
    file_size = fields.Integer()
    mime_type = fields.Char()
    version_label = fields.Char(string="版本标注", help="如 禁用成分-20260715、v3.52")
    provider = fields.Char(string="提供方", help="车间质检 / 生产 / 资料部 / 法规 / 工艺")
    received_at = fields.Datetime(default=fields.Datetime.now, required=True)
    state = fields.Selection(
        [("active", "在用"), ("archived", "已归档")], default="active", required=True
    )
    slice_ids = fields.One2many("qa.doc.source.slice", "source_id", string="图证切片")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    department_id = fields.Many2one("plat.department", default=lambda self: self.env.user.department_id)
    active = fields.Boolean(default=True)
    global_uid = fields.Char()
    note = fields.Text()

    _sha_uniq = models.Constraint(
        "unique (company_id, file_sha256)", "同一公司同一文件内容只登记一次"
    )


class QaDocSourceSlice(models.Model):
    """图证切片：把"翻图复核"变成"点开定位"——页码 + 坐标 + 置信度。"""

    _name = "qa.doc.source.slice"
    _description = "素材切片"
    _order = "source_id, page_no, id"

    source_id = fields.Many2one("qa.doc.source", required=True, ondelete="cascade", index=True)
    page_no = fields.Integer(string="页码", default=1)
    bbox_x1 = fields.Float(string="X1")
    bbox_y1 = fields.Float(string="Y1")
    bbox_x2 = fields.Float(string="X2")
    bbox_y2 = fields.Float(string="Y2")
    field_code = fields.Char(string="字段编码", help="该切片对应的字段，如 F25 压破力")
    ocr_text = fields.Char(string="OCR 原文")
    confidence = fields.Float(string="置信度", digits=(5, 4))
    state = fields.Selection(
        [("ok", "可用"), ("low", "置信度低"), ("manual", "已人工确认")],
        default="ok",
        required=True,
    )
    company_id = fields.Many2one(related="source_id.company_id", store=True, index=True)
    note = fields.Char()
