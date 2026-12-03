# -*- coding: utf-8 -*-
"""许可使用的添加剂名录：YQ 52—2015 / YQ 53—2015（中国烟草总公司企业标准）。

为什么要进库：配方行、基础料行常常只写中文名，CAS 空着——PCT / MSDS / CoA 都要 CAS。
这两份标准里的「附录 A」就是官方名录（序号 / 中文名称 / 英文名称 / CAS号），
把名录存下来，缺 CAS 的行就能按名字到名录里查，查不到才让人手填。

两趟数据，品种不同但结构一样：
  YQ52  烟草制品许可使用的添加剂名单      附录 A.1，序号 1..797
  YQ53  烟草制品临时许可使用的添加剂名单  表 A.1（1..178）+ 表 A.2（关注物质，1..6）

几条口径（解析时已按这个处理，库里也照这个存）：
  · 有的物质本来就没有 CAS（天然提取物、混合物，格子里写「－」）——留空，不当缺数据；
  · 个别 CAS 在 PDF 里丢了前导 0 或校验位对不上——原样存 cas_raw，cas_ok=False，
    用的时候显示「按名录原样」，不假装是合法 CAS；
  · 一格写多个 CAS（「A/B/C」）的，cas_no 存第一个，cas_raw 留整串。
"""

import re
import unicodedata

from odoo import api, fields, models

LISTS = [
    ("YQ52", "烟草制品许可使用的添加剂名单"),
    ("YQ53", "烟草制品临时许可使用的添加剂名单"),
]


class QaDocAdditiveList(models.Model):
    """一份名录（一个标准版本）。"""

    _name = "qa.doc.additive.list"
    _description = "添加剂名录"
    _order = "list_code, version desc"

    list_code = fields.Selection(LISTS, string="名录", required=True, index=True)
    name = fields.Char(string="标准名称", required=True)
    standard_no = fields.Char(string="标准号", help="如 YQ 52—2015")
    version = fields.Char(string="版本", required=True)
    published_on = fields.Date(string="发布日期")
    effective_on = fields.Date(string="实施日期")
    source_file = fields.Char(string="来源文件")
    source_sha256 = fields.Char(string="来源 SHA256")
    state = fields.Selection(
        [("active", "在用"), ("archived", "已归档")], default="active", required=True
    )
    item_ids = fields.One2many("qa.doc.additive", "list_id", string="条目")
    item_count = fields.Integer(compute="_compute_count")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    note = fields.Char()

    _uniq = models.Constraint("unique (list_code, version)", "同一名录同一版本只能一条")

    @api.depends("item_ids")
    def _compute_count(self):
        for rec in self:
            rec.item_count = len(rec.item_ids)


class QaDocAdditive(models.Model):
    """名录里的一条：序号 / 中文名 / 英文名 / CAS。"""

    _name = "qa.doc.additive"
    _description = "添加剂名录条目"
    _order = "list_id, table_code, seq"

    list_id = fields.Many2one("qa.doc.additive.list", required=True, ondelete="cascade", index=True)
    list_code = fields.Selection(related="list_id.list_code", store=True, index=True)
    table_code = fields.Char(string="表", default="A.1", required=True, help="附录 A.1 / A.2")
    seq = fields.Integer(string="序号", required=True, index=True)
    name_cn = fields.Char(string="中文名称", index=True)
    name_en = fields.Char(string="英文名称", index=True)
    cas_no = fields.Char(string="CAS号", index=True)
    cas_raw = fields.Char(string="CAS原文", help="PDF 里那一格的原样，便于回溯")
    cas_ok = fields.Boolean(string="CAS校验通过", default=True)
    page = fields.Integer(string="页码")
    company_id = fields.Many2one(related="list_id.company_id", store=True, index=True)
    note = fields.Char()

    _uniq = models.Constraint("unique (list_id, table_code, seq)", "同一声明里表+序号不能重复")

    # ---- 查 CAS ---------------------------------------------------------- #
    @api.model
    def _norm_name(self, text):
        """比对用：全半角统一、去空白与标点、小写。

        名录里一格常写多个别名（「顺式-3-己烯-1-醇；叶醇」「A/B」），
        拆开逐个比，比整串比中率高得多。
        """
        s = unicodedata.normalize("NFKC", str(text or "")).lower()
        s = re.sub(r"[\s\-_/\\.,，、；;：:（）()\[\]【】'\"·]", "", s)
        return s

    @api.model
    def _aliases(self, rec):
        """一条名录记录的别名集合。

        只按「；」「、」「/」拆，**不按 ASCII 逗号**：化学品名里的逗号是位次与异构体写法
        （「D,L-薄荷醇」「2,6,6-三甲基…」），拆开就会把 D,L-薄荷醇 认成 L-薄荷醇，
        填出一个不属于这个物质的 CAS——这种错没人看得出来，所以不拆。
        """
        out = []
        for part in re.split(r"[；;、/]", rec.name_cn or ""):
            part = part.strip()
            if part and len(self._norm_name(part)) >= 2:
                out.append(part)
        for part in re.split(r"[;]", rec.name_en or ""):
            part = part.strip()
            if part and len(self._norm_name(part)) >= 4:
                out.append(part)
        return out

    @api.model
    def cas_for(self, name_cn="", name_en=""):
        """按名字到在用名录里查 CAS，返回 (cas, 依据, 条目)。查不到返回 ("", "", 空集)。

        只做**确定性**匹配（别名以内的整串相等），不做相似度猜：
        PCT/MSDS 上的 CAS 猜错没人看得出来。相似的在 suggest() 里列给人看。
        校验位不对的条目（cas_ok=False）不参与自动填。
        """
        targets = [self._norm_name(name_cn), self._norm_name(name_en)]
        targets = [t for t in targets if t]
        if not targets:
            return "", "", self.browse()
        Additive = self.sudo()
        for rec in Additive.search([("list_id.state", "=", "active"), ("cas_no", "!=", False)]):
            if not rec.cas_ok:
                continue
            for alias in self._aliases(rec):
                if self._norm_name(alias) in targets:
                    basis = "中文名" if self._norm_name(alias) == targets[0] else "英文名"
                    return rec.cas_no, basis, rec
        return "", "", self.browse()

    @api.model
    def suggest(self, name_cn="", name_en="", limit=5):
        """查不到时给几个「像的」候选（只给人看，不自动填）。返回 [{cas, name_cn, name_en, score}]。"""
        from difflib import SequenceMatcher

        target = self._norm_name(name_cn) or self._norm_name(name_en)
        if not target:
            return []
        scored = []
        for rec in self.sudo().search([("list_id.state", "=", "active")]):
            best = 0.0
            for alias in self._aliases(rec) or [rec.name_cn or ""]:
                norm = self._norm_name(alias)
                if not norm:
                    continue
                ratio = SequenceMatcher(None, target, norm).ratio()
                if norm in target or target in norm:
                    ratio = max(ratio, 0.92)
                best = max(best, ratio)
            if best >= 0.6:
                scored.append((best, rec))
        scored.sort(key=lambda x: -x[0])
        return [
            {"id": rec.id, "list_code": rec.list_code, "seq": rec.seq, "cas_no": rec.cas_no,
             "name_cn": rec.name_cn, "name_en": rec.name_en, "score": round(score, 3)}
            for score, rec in scored[: max(1, int(limit or 5))]
        ]
