# -*- coding: utf-8 -*-
"""客户/发货商：资料模块这一侧的两个便利字段。

客户本身还是 `res.partner`（品管批次、配方、作业单都挂在它上面），这里只补：
- `qa_doc_is_shipper`：这个伙伴算不算「客户/发货商」。资料模块的菜单只列这一批，
  从这里新建的伙伴默认就勾上，免得和「我的公司」「Administrator」混在一起。
- `qa_doc_template_count`：这一家单独配了几份版式，列表上一眼能看出谁配过。
"""
from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    qa_doc_is_shipper = fields.Boolean(
        string="客户/发货商",
        default=False,
        help="勾上才会出现在资料模块的「客户/发货商」菜单里；作业单上的客户下拉不受这个限制",
    )
    qa_doc_template_count = fields.Integer(
        string="专用版式",
        compute="_compute_qa_doc_template_count",
        search="_search_qa_doc_template_count",
        help="这一家单独配了几份版式（qa.doc.template 里绑到它名下的在用记录）",
    )

    @api.depends("name")
    def _compute_qa_doc_template_count(self):
        tpl = self.env["qa.doc.template"]
        for rec in self:
            rec.qa_doc_template_count = (
                tpl.search_count([("partner_id", "=", rec.id), ("state", "=", "active")])
                if rec.id else 0
            )

    def _search_qa_doc_template_count(self, operator, value):
        """让「配了专用版式」这类筛选能用（计数是算出来的，得自己翻译成 id 条件）。"""
        if operator not in ("=", "!=", ">", ">=", "<", "<="):
            raise NotImplementedError("「专用版式」只支持跟数字比")
        rows = self.env["qa.doc.template"].sudo()._read_group(
            [("state", "=", "active"), ("partner_id", "!=", False)],
            ["partner_id"],
            ["__count"],
        )
        counts = {partner.id: count for partner, count in rows}
        compare = {
            "=": lambda n: n == value, "!=": lambda n: n != value,
            ">": lambda n: n > value, ">=": lambda n: n >= value,
            "<": lambda n: n < value, "<=": lambda n: n <= value,
        }[operator]
        ids = [pid for pid, count in counts.items() if compare(count)]
        return [("id", "in", ids)]

    def action_open_qa_doc_templates(self):
        """看这一家专用的版式。"""
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("qa_docs.action_qa_doc_template")
        action["domain"] = [("partner_id", "=", self.id)]
        action["context"] = {"default_partner_id": self.id}
        action["name"] = "「%s」的版式" % self.display_name
        return action
