# -*- coding: utf-8 -*-
"""成分核对跑通后的「查看」小窗口：核对明细 / 产物文件二选一。

表头按钮不能嵌套下拉（Odoo 表头只允许平铺 button），所以用一个瞬时向导做弹窗，
按钮点完自动关闭并打开对应列表。
"""

from odoo import fields, models


class QaDocsPicker(models.TransientModel):
    _name = "qa.docs.picker"
    _description = "查看核对明细 / 产物文件"

    work_id = fields.Many2one("qa.doc.batch", string="作业单", required=True, ondelete="cascade")

    def open_screens(self):
        self.ensure_one()
        return self.work_id.action_open_screens()

    def open_artifacts(self):
        self.ensure_one()
        return self.work_id.action_open_artifacts()

    def open_check_artifacts(self):
        """只看①核对表产物。"""
        self.ensure_one()
        return self.work_id.action_open_artifacts(step_code="check")
