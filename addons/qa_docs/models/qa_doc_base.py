# -*- coding: utf-8 -*-
"""基础料（色素）成分：一份表单最前面那几行。

为什么要单独存：PCT 第 2 部分 = 基础料（琼脂/洁冷胶/色素，合计 10%）+ 香精成分（合计 90%）。
香精那 90% 来自配方；前面那 10% 是**按产品和口径**配的，每批可能不同，模板里那份是
上一批留下的——照模板印就会把别人家的色素配比印到这份表上。

工作台的做法是「一份表单一份基础料」，页面上能导入 Excel、能截图识别、也能手改
（src/fill_form.py: parse_base_sheet / src/ocr.py: read_base）。这里照做：
  qa.doc.base      作业单 × 口径 → 那份基础料现在用哪几行、从哪来的
  qa.doc.base.line 逐行：中文名 / 英文名 / 浓度% / CAS号

没有记录 = 照模板（与工作台「rows 为空 = 那一份回到照模板」一致）。填 PCT 时
（qa.doc.pct.run_for_work）把它取出来交给写入器，替掉模板里那几行。
"""

from odoo import api, fields, models
from odoo.exceptions import UserError

MARKETS = [("customer", "客户版"), ("customs", "海关版")]
MARKET_LABEL = dict(MARKETS)
SOURCES = [
    ("manual", "手填"),
    ("ocr", "图片识别"),
    ("excel", "Excel 导入"),
    ("paste", "从别处粘贴"),
]
MAX_ROWS = 30
# 基础料合计应为 10%（香精 90%）：差得多了让页面看得见，但不拦着人存
BASE_TOTAL = 10.0
TOLERANCE = 0.05


def parse_rows(payload):
    """页面/接口传来的行 → 干净的四列。空行丢掉，浓度认不出就报错。"""
    if not isinstance(payload, (list, tuple)):
        raise UserError("基础料要按行传（数组）。")
    rows = []
    for seq, raw in enumerate(payload, start=1):
        if not isinstance(raw, dict):
            raise UserError("第 %d 行格式不对。" % seq)
        cn = str(raw.get("cn") or raw.get("name_cn") or "").strip()
        if not cn:
            continue
        pct_raw = raw.get("pct", raw.get("ratio"))
        try:
            ratio = float(str(pct_raw).replace("%", "").strip())
        except (TypeError, ValueError):
            raise UserError("第 %d 行「%s」的浓度认不出来：%s" % (seq, cn, pct_raw))
        if ratio < 0 or ratio > 100:
            raise UserError("第 %d 行「%s」的浓度 %g 不在 0 到 100 之间。" % (seq, cn, ratio))
        rows.append(
            {
                "name_cn": cn,
                "name_en": str(raw.get("en") or raw.get("name_en") or "").strip(),
                "ratio": round(ratio, 3),
                "cas_no": str(raw.get("cas") or raw.get("cas_no") or "").strip(),
            }
        )
    if len(rows) > MAX_ROWS:
        raise UserError("基础料一次最多 %d 行，现在有 %d 行。" % (MAX_ROWS, len(rows)))
    return rows


class QaDocBase(models.Model):
    """一份基础料：作业单 × 口径。没有记录 = 这一份照模板。"""

    _name = "qa.doc.base"
    _description = "基础料（色素）成分"
    _order = "work_id, market"

    work_id = fields.Many2one(
        "qa.doc.batch", string="作业单", required=True, ondelete="cascade", index=True
    )
    market = fields.Selection(MARKETS, string="适用版本", required=True, index=True)
    name = fields.Char(compute="_compute_name", store=True)
    source = fields.Selection(SOURCES, string="从哪来的", default="manual", required=True)
    note = fields.Char(string="说明", help="如「从「色素组成」读到 5 行」")
    line_ids = fields.One2many("qa.doc.base.line", "base_id", string="基础料行")
    line_count = fields.Integer(compute="_compute_totals")
    total_ratio = fields.Float(string="合计%", compute="_compute_totals", digits=(10, 3))
    total_ok = fields.Boolean(string="合计对得上", compute="_compute_totals")
    operator_id = fields.Many2one(
        "res.users", string="填的人", default=lambda self: self.env.user
    )
    company_id = fields.Many2one(related="work_id.company_id", store=True, index=True)

    _uniq = models.Constraint("unique (work_id, market)", "同一作业单的同一口径只留一份基础料")

    @api.depends("work_id.name", "market")
    def _compute_name(self):
        for rec in self:
            rec.name = "%s / %s 基础料" % (rec.work_id.name or "?", MARKET_LABEL.get(rec.market, ""))

    @api.depends("line_ids.ratio")
    def _compute_totals(self):
        for rec in self:
            total = sum(rec.line_ids.mapped("ratio"))
            rec.line_count = len(rec.line_ids)
            rec.total_ratio = round(total, 3)
            rec.total_ok = bool(rec.line_ids) and abs(total - BASE_TOTAL) <= TOLERANCE

    # ---- 读写 ------------------------------------------------------------ #
    @api.model
    def find_for(self, work, market):
        """这份作业单这一口径现在用的基础料（可能为空 = 照模板）。"""
        return self.search([("work_id", "=", work.id), ("market", "=", market)], limit=1)

    @api.model
    def save_rows(self, work, market, rows, source="manual", note=None):
        """整份替换：rows 为空就删掉这条记录，回到「照模板」。"""
        if market not in MARKET_LABEL:
            raise UserError("适用版本不合法：%s" % market)
        work.ensure_one()
        clean = parse_rows(rows)
        rec = self.find_for(work, market)
        if not clean:
            if rec:
                rec.unlink()
            return self.browse()
        vals = {
            "work_id": work.id,
            "market": market,
            "source": source if source in dict(SOURCES) else "manual",
            "note": (note or "").strip() or False,
        }
        if rec:
            rec.line_ids.unlink()
            rec.write(vals)
        else:
            rec = self.create(vals)
        self.env["qa.doc.base.line"].create(
            [dict(row, base_id=rec.id, seq=seq) for seq, row in enumerate(clean, start=1)]
        )
        return rec

    def form_rows(self):
        """给 PCT 写入器用的那几行（pct.FormRow）；空 = 照模板。"""
        self.ensure_one()
        from ..services.docx_writer import pct as pct_writer

        return [
            pct_writer.FormRow(line.name_cn or "", line.name_en or "", line.ratio or 0.0,
                               line.cas_no or "")
            for line in self.line_ids.sorted(lambda r: (r.seq, r.id))
        ]

    @api.model
    def form_rows_for(self, work, market):
        """作业单 × 口径 → pct.FormRow 列表；没有记录返回 None（让调用方照模板）。"""
        rec = self.find_for(work, market)
        return rec.form_rows() if rec else None


class QaDocBaseLine(models.Model):
    """基础料的一行：中文名 / 英文名 / 浓度% / CAS号。"""

    _name = "qa.doc.base.line"
    _description = "基础料明细"
    _order = "base_id, seq"

    base_id = fields.Many2one("qa.doc.base", required=True, ondelete="cascade", index=True)
    seq = fields.Integer(default=1, required=True)
    name_cn = fields.Char(string="主要成分", required=True)
    name_en = fields.Char(string="英文名称")
    ratio = fields.Float(string="浓度%", digits=(10, 3))
    cas_no = fields.Char(string="CAS号")
    company_id = fields.Many2one(related="base_id.company_id", store=True, index=True)

    _uniq = models.Constraint("unique (base_id, seq)", "同一份基础料里行号不重复")
