# -*- coding: utf-8 -*-
"""新建作业单：先选客户 / 发货商。

207.0 之前「新建作业单」是直接开一张空白单，客户只能在单子里选，选完系统也不知道
这一家到底要哪几份，只能全量 10 份一起出。这里把「先选客户」摆到最前面：
选完立刻看到这一家要出哪几份（客户的文档路线），确定后再建单。

客户没配路线 = 全量 10 份（老单子行为），所以这个弹窗对老数据也是安全的。
"""
from odoo import api, fields, models


class QaDocNewWorkWizard(models.TransientModel):
    _name = "qa.doc.new.work.wizard"
    _description = "新建作业单：先选客户 / 发货商"

    customer_id = fields.Many2one(
        "res.partner", string="客户 / 发货商", required=True, ondelete="restrict",
        domain=["|", ("qa_doc_is_shipper", "=", True), ("qa_doc_template_count", ">", 0)],
        help="决定这张单出哪几份（这一家的文档路线）以及每份用谁的版式",
    )
    batch_id = fields.Many2one(
        "qa.batch", string="挂到批次（可选）",
        help="先有批次就选上；也可以稍后把批次拖到作业单上",
    )
    route_text = fields.Char(string="要出的文档", compute="_compute_preview")
    step_text = fields.Char(string="要走的步骤", compute="_compute_preview")
    note = fields.Char(string="备注", compute="_compute_preview")

    @api.depends("customer_id")
    def _compute_preview(self):
        from .qa_doc_route import ALL_KINDS, KIND_LABELS, step_is_on

        steps = [
            ("check", "① 成分核对"), ("pct", "② PCT"), ("msds", "③ MSDS"),
            ("coa", "④ CoA"), ("tds", "⑤ TDS"),
        ]
        for wiz in self:
            if not wiz.customer_id:
                wiz.route_text = "还没选客户"
                wiz.step_text = ""
                wiz.note = "这里会显示这一家要出哪几份文档；没配路线的客户按全量 10 份出。"
                continue
            kinds = wiz.customer_id._qa_doc_route_kinds()
            picked = [KIND_LABELS[k] for k in ALL_KINDS if k in kinds]
            on = [label for code, label in steps if step_is_on(code, kinds)]
            configured = bool(wiz.customer_id.qa_doc_route_line_ids)
            wiz.route_text = "、".join(picked) if picked else "一份都不出"
            wiz.step_text = "、".join(on) if on else "没有要走的步骤"
            if not configured:
                wiz.note = "这家还没配路线 → 按全量 %d 份出（老做法）。要精简就到「客户 / 发货商」里勾。" % len(ALL_KINDS)
            elif not picked:
                wiz.note = "这家的路线全是关的 → 一份都不出。请先到「客户 / 发货商」里勾上要出的文档。"
            else:
                wiz.note = "这一家出 %d 份；不满意的到「客户 / 发货商」里改路线。" % len(picked)

    def action_start(self):
        """按这一家的路线建单，然后直接进表单。"""
        self.ensure_one()
        work = self.env["qa.doc.batch"].create({
            "customer_id": self.customer_id.id,
            "batch_id": self.batch_id.id or False,
        })
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.doc.batch",
            "res_id": work.id,
            "view_mode": "form",
            "target": "current",
            "name": "作业单",
        }

    def action_full_run(self):
        """不建单，直接按全量出：给临时/一次性场合用。"""
        self.ensure_one()
        work = self.env["qa.doc.batch"].create({"batch_id": self.batch_id.id or False})
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.doc.batch",
            "res_id": work.id,
            "view_mode": "form",
            "target": "current",
            "name": "作业单",
        }

    def action_open_customers(self):
        """去维护客户列表（路线配错了就近改）。"""
        return {
            "type": "ir.actions.act_window",
            "res_model": "res.partner",
            "view_mode": "list,form",
            "domain": [("qa_doc_is_shipper", "=", True)],
            "target": "current",
            "name": "客户 / 发货商",
        }
