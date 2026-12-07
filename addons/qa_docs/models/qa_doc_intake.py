# -*- coding: utf-8 -*-
"""导入资料：把拖进来的成分表 / 记录表图片原样存进数据库，随时能查、能看、能下载。"""

import hashlib
import json

from odoo import api, fields, models

KINDS = [
    ("formula", "成分表（xlsx）"),
    ("base", "基础料（色素）"),
    ("lab", "胶囊检测记录表"),
    ("ident", "标识管理记录表"),
    ("coa", "CoA 记录"),
    ("other", "其他"),
]


class QaDocIntake(models.Model):
    _name = "qa.doc.intake"
    _description = "导入资料"
    _order = "id desc"

    work_id = fields.Many2one(
        "qa.doc.batch", string="作业单", required=True, ondelete="cascade", index=True
    )
    kind = fields.Selection(KINDS, string="类型", required=True)
    file_name = fields.Char(string="文件名")
    attachment_id = fields.Many2one("ir.attachment", string="文件", ondelete="set null")
    sha256 = fields.Char(string="SHA256")
    file_size = fields.Integer(string="字节数")
    marker = fields.Char(string="处理结果", help="预览 / 已写入配方 / 已生成 CoA 等")
    parsed = fields.Json(string="识别结果", help="OCR 或 Excel 读出来的内容，方便回头对照")
    operator_id = fields.Many2one(
        "res.users", string="导入人", default=lambda self: self.env.user
    )
    imported_at = fields.Datetime(string="导入时间", default=fields.Datetime.now)
    company_id = fields.Many2one(related="work_id.company_id", store=True)

    display_name = fields.Char(compute="_compute_display_name")

    @api.depends("kind", "file_name")
    def _compute_display_name(self):
        label = dict(KINDS)
        for rec in self:
            rec.display_name = "%s · %s" % (
                label.get(rec.kind, "导入"), rec.file_name or "未命名"
            )

    @api.model
    def archive(self, work, kind, file_name, data, parsed=None, marker=None):
        """把一次导入存起来：原文件进附件，识别结果进 parsed。返回记录。"""
        work.ensure_one()
        data = data or b""
        attachment = self.env["ir.attachment"].create({
            "name": file_name or "导入文件",
            "raw": data,
            "mimetype": "application/octet-stream",
            "res_model": "qa.doc.batch",
            "res_id": work.id,
        })
        if parsed is not None:
            # 识别结果里可能带 date/Decimal，Json 字段只收 JSON 能放的东西
            parsed = json.loads(json.dumps(parsed, ensure_ascii=False, default=str))
        return self.create({
            "work_id": work.id,
            "kind": kind,
            "file_name": file_name or "导入文件",
            "attachment_id": attachment.id,
            "sha256": hashlib.sha256(data).hexdigest(),
            "file_size": len(data),
            "parsed": parsed or {},
            "marker": marker or "",
        })

    def action_view(self):
        self.ensure_one()
        if not self.attachment_id:
            return False
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/%d" % self.attachment_id.id,
            "target": "self",
        }

    def action_download(self):
        self.ensure_one()
        if not self.attachment_id:
            return False
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/%d?download=true" % self.attachment_id.id,
            "target": "self",
        }
