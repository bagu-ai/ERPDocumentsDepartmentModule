# -*- coding: utf-8 -*-
"""客户/发货商的「文档路线」：这一家到底要出哪几份表单。

一张作业单原来固定五步、全套 11 份；可不同发货商要的东西不一样（有的只要 CoA + TDS，
有的要海关报关版，有的 MSDS 只出中文）。所以把「要哪几份」做成客户主数据上的一行行开关：

  · 这一家没配路线  → 全量（与 206.0 之前一模一样，老库升级不改任何行为）
  · 这一家配了路线  → 只出勾上的那几份；没勾的步骤在作业单里标「不适用」、按钮藏起来

路线跟「版式」是两件事：
  · 路线（这里）= 出不出这份         —— 客户级开关，一行一份文档
  · 版式（qa.doc.template）= 这份长什么样 —— 可以按客户各挂一套 docx
"""

from odoo import fields, models

# 一份「表单」= 一个产物类型；check 是第③步「成分核对」产出的核对表（客户版 / 海关版都算它）
KIND_SELECTION = [
    ("check", "③ 成分核对（核对表 / 记录表）"),
    ("pct_customer", "PCT 客户版"),
    ("pct_customs", "PCT 海关版"),
    ("msds_customer_ch", "MSDS 客户版 · 中文"),
    ("msds_customer_en", "MSDS 客户版 · 英文"),
    ("msds_customs_ch", "MSDS 海关版 · 中文"),
    ("msds_customs_en", "MSDS 海关版 · 英文"),
    ("coa", "CoA 成分分析证书"),
    ("tds_customer", "TDS 客户版"),
    ("tds_customs", "TDS 海关版"),
]
ALL_KINDS = [code for code, _label in KIND_SELECTION]
KIND_LABELS = dict(KIND_SELECTION)

# 步骤 → 它产出哪几份（任一份要，这一步就要）
STEP_KINDS = {
    "check": ("check",),
    "pct": ("pct_customer", "pct_customs"),
    "msds": ("msds_customer_ch", "msds_customer_en", "msds_customs_ch", "msds_customs_en"),
    "coa": ("coa",),
    "tds": ("tds_customer", "tds_customs"),
}

# 不适用步骤的结论前缀：改路线时靠它认回「这是系统标的，不是我写的」
ROUTE_SKIP_PREFIX = "客户路线不含此步"


def kinds_of_step(step_code):
    """这一步产出哪几份；认不出的步骤当「全量」，不误伤。"""
    return STEP_KINDS.get(step_code, tuple(ALL_KINDS))


def step_is_on(step_code, kinds):
    """这步子要不要：它产出的任何一份在路线里，就要。"""
    if not kinds:
        return False
    return any(kind in kinds for kind in kinds_of_step(step_code))


class QaDocRouteLine(models.Model):
    """客户路线的一行：一份文档，要 / 不要。"""

    _name = "qa.doc.route.line"
    _description = "客户文档路线"
    _order = "partner_id, kind"

    partner_id = fields.Many2one(
        "res.partner", string="客户/发货商", required=True, ondelete="cascade", index=True
    )
    kind = fields.Selection(KIND_SELECTION, string="文档", required=True)
    enabled = fields.Boolean(string="要这份", default=True)
    note = fields.Char(string="备注")

    _uniq = models.Constraint("unique (partner_id, kind)", "同一客户同一份文档只留一行")

    # ---- 改路线 = 这一家已经开出来的单也要跟着变 ----------------------- #
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.partner_id._qa_doc_reapply_route()
        return lines

    def write(self, vals):
        res = super().write(vals)
        if {"kind", "enabled"} & set(vals):
            self.partner_id._qa_doc_reapply_route()
        return res

    def unlink(self):
        partners = self.partner_id
        res = super().unlink()
        partners._qa_doc_reapply_route()
        return res
