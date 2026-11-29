from odoo import api, fields, models


class QaDocBanlist(models.Model):
    """禁用清单：一份文件/一个版本一条记录；支持多份、多版本、CAS + 名称双匹配。"""

    _name = "qa.doc.banlist"
    _description = "禁用清单"
    _order = "list_code, version_label desc"

    name = fields.Char(string="清单名称", required=True)
    list_code = fields.Char(
        string="清单代码", required=True, index=True, help="如 RU / CN / OTHER"
    )
    version_label = fields.Char(string="版本", required=True, index=True)
    effective_from = fields.Date(string="生效日")
    source_id = fields.Many2one(
        "qa.doc.source", string="来源文件", required=True, ondelete="restrict"
    )
    file_sha256 = fields.Char(
        related="source_id.file_sha256", store=True, index=True, string="文件校验和"
    )
    state = fields.Selection(
        [("active", "在用"), ("archived", "已归档")],
        default="active",
        required=True,
        index=True,
    )
    line_ids = fields.One2many("qa.doc.banlist.line", "banlist_id", string="条目")
    line_count = fields.Integer(compute="_compute_line_count")
    note = fields.Text()
    active = fields.Boolean(default=True)

    _uniq = models.Constraint(
        "unique (list_code, version_label)", "同一清单代码同一版本只能一条"
    )

    def _compute_line_count(self):
        for rec in self:
            rec.line_count = len(rec.line_ids)

    @api.model
    def normalize_cas(self, value):
        """CAS 规范化：去时间部分/空格/全角横线；末段去前导 0（4940-11-08 -> 4940-11-8）。"""
        if not value:
            return False
        text = str(value).strip()
        if not text or text.upper() in ("N/A", "NA", "-", "/"):
            return False
        text = text.split()[0]
        text = text.replace("－", "-").replace("—", "-").replace("–", "-")
        parts = text.split("-")
        if len(parts) == 3 and parts[2].isdigit():
            parts[2] = str(int(parts[2]))
        return "-".join(parts)

    @api.model
    def find_matches(self, cas_no=None, name_cn=None, list_codes=None):
        """按 CAS 优先、名称兜底查命中条目；返回 banlist.line 记录集。"""
        Line = self.env["qa.doc.banlist.line"]
        domain = [
            ("banlist_id.state", "=", "active"),
            ("banlist_id.active", "=", True),
            ("active", "=", True),
        ]
        if list_codes:
            domain.append(("banlist_id.list_code", "in", list_codes))
        if cas_no:
            cas = self.normalize_cas(cas_no)
            if cas:
                lines = Line.search(domain + [("cas_no", "=", cas)])
                if lines:
                    return lines
        if name_cn:
            lines = Line.search(domain + [("name_cn", "=", name_cn)])
            if not lines:
                lines = Line.search(domain + [("name_cn", "ilike", name_cn)])
            return lines
        return Line.browse()


class QaDocBanlistLine(models.Model):
    """清单条目：一行一个 CAS 或一个名称；N/A 的条目走名称匹配。"""

    _name = "qa.doc.banlist.line"
    _description = "禁用清单条目"
    _order = "banlist_id, seq"

    banlist_id = fields.Many2one(
        "qa.doc.banlist", required=True, ondelete="cascade", index=True
    )
    seq = fields.Integer(default=1, required=True)
    cas_no = fields.Char(string="CAS（规范）", index=True)
    cas_raw = fields.Char(string="CAS 原文")
    name_cn = fields.Char(string="中文名称", index=True)
    name_en = fields.Char(string="英文名称")
    reason = fields.Text(string="禁用原因/说明")
    match_type = fields.Selection(
        [("cas", "CAS"), ("name", "名称"), ("both", "CAS + 名称")],
        default="cas",
        required=True,
        index=True,
    )
    source_row = fields.Integer(string="来源行")
    active = fields.Boolean(default=True)

    _uniq = models.Constraint("unique (banlist_id, seq)", "同一清单内序号不能重复")
