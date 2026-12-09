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

# ---- 文档路线：这一家要出哪几份 ---------------------------------------- #
    qa_doc_route_line_ids = fields.One2many(
        "qa.doc.route.line", "partner_id", string="文档路线",
        help="一行一份文档；一份都不配 = 全量（出全套 11 份）",
    )
    qa_doc_route_text = fields.Char(
        string="路线", compute="_compute_qa_doc_route_text",
        help="一眼看出这一家出几份、哪几份（没配 = 全量）",
    )

    qa_doc_route_count = fields.Integer(
        string="份数", compute="_compute_qa_doc_route_count",
        help="这一家要出几份文档（没配路线 = 全量 10 份）",
    )

    @api.depends("qa_doc_route_line_ids.kind", "qa_doc_route_line_ids.enabled")
    def _compute_qa_doc_route_count(self):
        for rec in self:
            rec.qa_doc_route_count = len(rec._qa_doc_route_kinds()) if rec.id else 0

    @api.depends("qa_doc_route_line_ids.kind", "qa_doc_route_line_ids.enabled")
    def _compute_qa_doc_route_text(self):
        from .qa_doc_route import ALL_KINDS, KIND_LABELS

        for rec in self:
            lines = rec.qa_doc_route_line_ids
            if not lines:
                rec.qa_doc_route_text = "全量 %d 份（没配路线）" % len(ALL_KINDS)
                continue
            kinds = [line.kind for line in lines if line.enabled]
            if not kinds:
                rec.qa_doc_route_text = "一份都不出（路线全空）"
                continue
            rec.qa_doc_route_text = "%d 份：%s" % (
                len(kinds), "、".join(KIND_LABELS[k] for k in kinds),
            )

    def _qa_doc_route_kinds(self):
        """这一家要哪几份：没配 = 全量（老库/没配过的家行为不变）。"""
        self.ensure_one()
        lines = self.qa_doc_route_line_ids
        if not lines:
            from .qa_doc_route import ALL_KINDS

            return set(ALL_KINDS)
        return {line.kind for line in lines if line.enabled}

    def _qa_doc_reapply_route(self):
        """路线改了以后，把这一家已经开出来的作业单按新路线刷一遍。

        不刷的话会出现「客户路线已经改成 5 份了，手上那张单子还挂着 TDS 这一步」。
        """
        works = self.env["qa.doc.batch"].search([("customer_id", "in", self.ids)])
        if works:
            works._apply_route()
        return True

    def action_qa_doc_route_fill_full(self):
        """按全量把 10 行建出来，再逐行取消不用的（比从空开始点更省事）。"""
        self.ensure_one()
        RouteLine = self.env["qa.doc.route.line"]
        have = set(self.qa_doc_route_line_ids.mapped("kind"))
        from .qa_doc_route import ALL_KINDS

        RouteLine.create([
            {"partner_id": self.id, "kind": kind}
            for kind in ALL_KINDS if kind not in have
        ])
        return True

    def action_qa_doc_route_clear(self):
        """清空路线 = 回到全量。"""
        self.ensure_one()
        self.qa_doc_route_line_ids.unlink()
        return True

    # ---- 选客户 → 建单（「新建作业单」那一页的两个按钮） --------------------- #
    def action_qa_doc_start_work(self):
        """选这一家 → 按它这一家的路线建单，并直接打开表单。"""
        self.ensure_one()
        work = self.env["qa.doc.batch"].create({"customer_id": self.id})
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.doc.batch",
            "res_id": work.id,
            "view_mode": "form",
            "target": "current",
            "name": "%s · 作业单" % self.display_name,
        }

    def action_qa_doc_start_work_wizard(self):
        """同一件事，但要多带一个批次/柜号时走弹窗。"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.doc.new.work.wizard",
            "view_mode": "form",
            "target": "new",
            "name": "新建作业单：%s" % self.display_name,
            "context": {"default_customer_id": self.id},
        }

    @api.model
    def action_qa_doc_full_work(self):
        """全量空白单（老做法）：不选客户，五步全出。"""
        work = self.env["qa.doc.batch"].create({})
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.doc.batch",
            "res_id": work.id,
            "view_mode": "form",
            "target": "current",
            "name": "作业单",
        }

    def action_open_qa_doc_templates(self):
        """看这一家专用的版式。"""
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("qa_docs.action_qa_doc_template")
        action["domain"] = [("partner_id", "=", self.id)]
        action["context"] = {"default_partner_id": self.id}
        action["name"] = "「%s」的版式" % self.display_name
        return action
