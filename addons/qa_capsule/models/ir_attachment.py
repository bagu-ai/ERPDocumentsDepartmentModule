from odoo import fields, models


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    capsule_image_state = fields.Selection(
        [("new", "待识别"), ("measurement", "检测数据"), ("skipped", "非检测图"), ("error", "识别失败")],
        string="图片识别状态",
        default="new",
    )
    capsule_image_note = fields.Char(string="识别说明")
