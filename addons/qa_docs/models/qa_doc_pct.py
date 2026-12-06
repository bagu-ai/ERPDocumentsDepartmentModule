# -*- coding: utf-8 -*-
"""② PCT：把这一批的配方成分填进两份「产品成分分析表」。

版式是死的、内容是活的：模板文件（客户版 / 海关版）整份不动，只换两处——

  第 1 部分「产品标识」：每批都变的四项，商品名或俗名 / 香型 / 粒径 / 单粒重；
  第 2 部分「成分/组成信息」：香精那一段整套换成这一版配方的成分，逐行写
                             主要成分 / 英文名称 / 浓度% / CAS号。

填法与口径照桌面版「成分合规工作台」（为什么这么填见 services/docx_writer/pct.py）。
ERP 里做的三件额外的事：
  1. 模板文件不再是程序目录里的死路径——qa.doc.template 挂了附件的用附件，
     没挂的退回 qa_docs/static/docx/ 里那份内置版式（就是工作台那两份的字节）；
  2. 每次填完登记一条 qa.doc.pct：谁、什么时候、用的哪版模板、基础料多少、香精多少、
     合不合 100、有哪些提醒，以及逐行成分；文件进附件、进产物登记；
  3. 重跑覆盖上一次（同一作业单同一版本只留最近一次），改上游配方后重跑即可。

两个编号别混：
  · 印在「商品名或俗名」格子里的是香精编号（SS-102203-4），那是这套配方的名字；
  · 文件名与页眉编码用的是产品编号（HU-72164-2），那是随货那张记录表上的号。
桌面版就是这么分的（stages.py:_doc_parts「编号以记录表为准」），这里照搬。
"""

import hashlib
import io
import os

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import config as odoo_config

from ..services.docx_writer import naming, pct

MARKETS = [("customer", "客户版"), ("customs", "海关版")]
MARKET_LABEL = dict(MARKETS)
# 打印口径 → 模板类型（qa.doc.template.doc_type 里早有这两个值）
DOC_TYPES = {"customer": "pct_customer", "customs": "pct_customs"}
# 文件名与页眉里的 KH / HG（naming.scope_tag 认这两个词）
SCOPES = {"customer": "客户", "customs": "海关"}
MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

_MODULE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class QaDocPct(models.Model):
    """一份填好的 PCT：作业单 × 版本（客户版/海关版）。每重跑一次覆盖上一次。"""

    _name = "qa.doc.pct"
    _description = "产品成分分析表（PCT）"
    _order = "work_id, market"

    work_id = fields.Many2one(
        "qa.doc.batch", string="作业单", required=True, ondelete="cascade", index=True
    )
    market = fields.Selection(MARKETS, string="版本", required=True, index=True)
    name = fields.Char(compute="_compute_name", store=True)
    formula_id = fields.Many2one("qa.doc.formula", string="配方")
    template_id = fields.Many2one("qa.doc.template", string="模板")
    template_text = fields.Char(string="用的哪份版式", help="模板记录 / 内置版式")
    # 填进表里的那四项（留痕：印出去的是这几个值，不是现在库里改过的值）
    product_text = fields.Char(string="商品名或俗名")
    flavor_name = fields.Char(string="香型")
    particle_size = fields.Char(string="粒径")
    unit_weight = fields.Char(string="单粒重")
    doc_code = fields.Char(string="编码", help="页眉印的「编码：…」，文件名与它同源")
    base_text = fields.Char(string="基础料来源", help="作业单上填的那几行 / 照模板")
    file_name = fields.Char(string="文件名")
    file_size = fields.Integer(string="字节数")
    file_sha256 = fields.Char(string="SHA256")
    file_path = fields.Char(string="服务器路径")
    attachment_id = fields.Many2one("ir.attachment", string="附件", ondelete="set null")
    # 合计与提醒：填完当场算出来存下，回头不用重开文件才知道这份对不对
    base_n = fields.Integer(string="基础料行数")
    base_total = fields.Float(string="基础料合计%", digits=(10, 3))
    flavor_total = fields.Float(string="香精合计%", digits=(10, 3))
    grand_total = fields.Float(string="合计%", digits=(10, 3))
    row_count = fields.Integer(string="成分行数")
    warning_text = fields.Text(string="提醒", help="合计不等于 100 这类，逐条写")
    line_ids = fields.One2many("qa.doc.pct.line", "pct_id", string="成分行")
    state = fields.Selection([("done", "已完成"), ("void", "已作废")], default="done", required=True)
    run_at = fields.Datetime(string="填表时间", default=fields.Datetime.now)
    operator_id = fields.Many2one("res.users", string="填表人", default=lambda self: self.env.user)
    company_id = fields.Many2one(related="work_id.company_id", store=True, index=True)
    note = fields.Text()

    _uniq = models.Constraint("unique (work_id, market)", "同一作业单的同一版本只留最近一次")

    @api.depends("work_id.name", "market")
    def _compute_name(self):
        for rec in self:
            rec.name = "%s / %s" % (rec.work_id.name or "?", MARKET_LABEL.get(rec.market, ""))

    # ---- 表里要填什么 ---------------------------------------------------- #
    def _ident(self):
        """这条记录该印的四格（重新下载时用）。"""
        self.ensure_one()
        return self._ident_of(self.work_id)

    @api.model
    def _ident_of(self, work):
        """表 1 部分那四格 + 文件名用的产品编号。缺哪项都不猜，缺了就报出来。"""
        product = work.product_id
        code_product = (product.default_code or "").strip()
        code_flavor = (work.flavor_code or "").strip()
        # 页眉/文件名/表里「商品名或俗名」都是同一串：随货记录表上的产品编号
        # （与工作台 _doc_parts 一致；工作台真产物那格印的就是 HU-72164-2，不是香精编号）
        doc_code = naming.doc_code_of(
            work.trade_name,
            naming.code_of(code_product) or naming.code_of(code_flavor) or code_product or code_flavor,
        )
        conflict = naming.code_conflict(doc_code, code_product)
        if conflict:
            raise UserError(conflict)
        # 「商品名或俗名」可以手改（作业单上填了就用它）；文件名/页眉仍用编号
        ident = {
            "product": (work.trade_name or "").strip() or doc_code,
            "flavor": pct.flavor_text(work.flavor_name),
            "diameter": (work.particle_size or "").strip(),
            "weight": (work.unit_weight or "").strip(),
        }
        if ident["diameter"] and not ident["weight"]:
            # 粒径 ↔ 单粒重是配好的两套，填了一头另一头空着就照表带出来（不猜表外的值）
            ident["weight"] = pct.pair_weight_for_size(ident["diameter"])
        missing = [label for key, label in pct.IDENT_FIELDS if not ident.get(key)]
        if missing:
            raise UserError(
                "这份 PCT 还差：「" + "」「".join(missing) + "」。\n\n"
                "在作业单上把香型、粒径、单粒重填齐（每批珠子都不一样），四项齐了才印得完整一份表。"
            )
        return ident, doc_code

    def _template(self, market):
        """这条记录这一版的模板（重新下载时用）。"""
        return self._template_for(market)

    @api.model
    def _template_for(self, market):
        """认这一版用哪份模板：模板记录挂了附件就用附件，否则用内置那两份之一。"""
        tpl = self.env["qa.doc.template"].search(
            [
                ("doc_type", "=", DOC_TYPES[market]),
                ("state", "=", "active"),
                ("company_id", "=", self.env.company.id),
            ],
            order="version desc, id desc",
            limit=1,
        )
        if tpl and tpl.attachment_id and tpl.attachment_id.raw:
            return io.BytesIO(tpl.attachment_id.raw), "%s（%s）" % (tpl.name, tpl.version), tpl
        path = os.path.join(_MODULE_DIR, "static", "docx", "pct_%s.docx" % market)
        if not os.path.exists(path):
            raise UserError(
                "找不到%s PCT 的模板文件：%s\n\n"
                "要么在「文档模板」里给 %s 型模板挂上附件，要么把工作台那份版式放到这个路径。"
                % (MARKET_LABEL[market], path, DOC_TYPES[market])
            )
        return path, "内置版式（%s）" % os.path.basename(path), tpl or self.env["qa.doc.template"]

    # ---- 填表 ------------------------------------------------------------ #
    @api.model
    def run_for_work(self, work, market):
        """读库里的配方行 → 填模板 → 落库 + 进附件 + 登记产物 + 回写作业单。"""
        if market not in MARKET_LABEL:
            raise UserError("PCT 版本不合法：%s" % market)
        work.ensure_one()
        formulas = work._ensure_formulas()
        formula = formulas.get(market)
        if not formula:
            raise UserError(
                "%s这份还没有%s配方。\n\n"
                "先在「配方成分」里录入这一版（同一产品的客户版和海关版通常是两套，行数都不一样），"
                "PCT 才有内容可填。"
                % (MARKET_LABEL[market], MARKET_LABEL[market])
            )
        items = pct.rows_from_lines(formula.ingredient_ids.sorted(lambda r: (r.seq, r.id)))
        if not items:
            raise UserError("配方「%s」一行成分都没有，填不了 PCT。" % (formula.display_name or ""))

        rec = self.search([("work_id", "=", work.id), ("market", "=", market)], limit=1)
        ident, doc_code = self._ident_of(work)
        src, src_label, tpl = self._template_for(market)
        # 文件名那三段：编号、生产日期 20261020、批次 004（与工作台同一套算法）
        day, batch = naming.day8(work.prod_date), naming.batch_of(work.lot_no)
        file_name = naming.file_stem("PCT", doc_code, day, batch, SCOPES[market]) + ".docx"
        header = naming.header_text("PCT", doc_code, day, batch, SCOPES[market])
        # doc_code 存页眉上那整串（PCT-…-KH），文件名与它同源，重新下载时页眉能一字不差
        doc_code = naming.doc_code("PCT", doc_code, day, batch, SCOPES[market])

        # 基础料（色素那几行）：作业单上填/识别过就用那几行，没有就照模板
        base_rows = self.env["qa.doc.base"].form_rows_for(work, market)
        base_diffs = self.env["qa.doc.base"].diff_from_default(work, market)
        try:
            data, result = pct.render(src, items, ident=ident, header=header, base_rows=base_rows)
        except ValueError as exc:                       # PctError 也是 ValueError
            raise UserError("「%s」这份 PCT 填不了：%s" % (src_label, exc)) from exc
        base_text = (
            "作业单填的 %d 行" % len(base_rows) if base_rows else "照模板 %d 行" % result.base_n
        )
        if base_diffs:
            result.warnings.append("基础料与产品默认值不一致：" + "；".join(base_diffs))

        dirname = os.path.join(odoo_config["data_dir"], "qa_docs", "pct")
        os.makedirs(dirname, exist_ok=True)
        path = os.path.join(dirname, file_name)
        with open(path, "wb") as fh:
            fh.write(data)
        sha = hashlib.sha256(data).hexdigest()

        vals = {
            "work_id": work.id,
            "market": market,
            "formula_id": formula.id,
            "template_id": tpl.id if tpl else False,
            "template_text": src_label,
            "product_text": ident["product"],
            "flavor_name": ident["flavor"],
            "particle_size": ident["diameter"],
            "unit_weight": ident["weight"],
            "doc_code": doc_code,
            "base_text": base_text,
            "file_name": file_name,
            "file_size": len(data),
            "file_sha256": sha,
            "file_path": path,
            "base_n": result.base_n,
            "base_total": result.base_total,
            "flavor_total": result.flavor_total,
            "grand_total": result.grand_total,
            "row_count": result.rows,
            "warning_text": "\n".join(result.warnings) or False,
            "state": "done",
            "run_at": fields.Datetime.now(),
        }
        if rec:
            rec.line_ids.unlink()
            rec.write(vals)
        else:
            rec = self.create(vals)

        # 逐行成分：基础料（照模板/页面那几行）在前，香精成分在后，与纸上顺序一致
        Line = self.env["qa.doc.pct.line"]
        rows = []
        seq = 1
        for row in result.base_rows:
            rows.append(dict(seq=seq, is_base=True, name_cn=row.name_cn, name_en=row.name_en,
                             ratio=row.ratio, cas_no=row.cas))
            seq += 1
        for item in items:
            rows.append(dict(seq=seq, is_base=False, name_cn=item.name_cn, name_en=item.name_en,
                             ratio=item.ratio, cas_no=item.cas))
            seq += 1
        Line.create([dict(row, pct_id=rec.id) for row in rows])

        rec._store_attachment(data, file_name)
        rec._store_artifact(sha)
        work._apply_pct_conclusion()
        # 追溯：把这批的关键值落成事实（旧值作废、版本 +1），台账可查
        work._write_facts([
            ("F01", ident.get("product"), "", ident.get("product"), "none"),
            ("F04", work.flavor_code, "", "", "none"),
            ("F05", work.flavor_name, "", "", "none"),
            ("F06", work.particle_size, "mm", "", "none"),
            ("F07", work.unit_weight, "mg", "", "none"),
            ("F10", work.lot_no, "", "", "none"),
            ("F11", work.prod_date, "", "", "none"),
        ])
        work._fact_doc_status("F61_DOC" if market == "customer" else "F62_DOC", file_name,
                              variant=market)
        return rec

    def _store_attachment(self, data, file_name):
        self.ensure_one()
        Attachment = self.env["ir.attachment"]
        att = self.attachment_id or Attachment.search(
            [("res_model", "=", self._name), ("res_id", "=", self.id)], limit=1
        )
        vals = {
            "name": file_name,
            "raw": data,
            "mimetype": MIME_DOCX,
            "res_model": self._name,
            "res_id": self.id,
        }
        if att:
            att.write(vals)
        else:
            att = Attachment.create(vals)
        self.attachment_id = att.id

    def _store_artifact(self, sha):
        """作业单第②步的产物登记：同一版本只留一条，重跑覆盖。"""
        self.ensure_one()
        Artifact = self.env["qa.doc.batch.artifact"]
        art = Artifact.search(
            [("work_id", "=", self.work_id.id), ("step_code", "=", "pct"), ("market", "=", self.market)],
            limit=1,
        )
        vals = {
            "work_id": self.work_id.id,
            "step_code": "pct",
            "market": self.market,
            "file_name": self.file_name,
            "file_size": self.file_size,
            "kind": "docx",
            "path": self.file_path,
            "file_sha256": sha,
            "generated_at": fields.Datetime.now(),
        }
        if art:
            art.write(vals)
        else:
            Artifact.create(vals)

    # ---- 重新下载 -------------------------------------------------------- #
    def export_bytes(self):
        """按库里存的行重新生成一份（不依赖磁盘上那份文件还在不在）。"""
        self.ensure_one()
        items = []
        for line in self.line_ids.filtered(lambda r: not r.is_base).sorted(lambda r: (r.seq, r.id)):
            items.append(pct.FormRow(line.name_cn or "", line.name_en or "", line.ratio or 0.0,
                                     line.cas_no or ""))
        if not items:
            raise UserError("这份 PCT 库里没存成分行，重新跑一次第②步再来下载。")
        src, src_label, _tpl = self._template(self.market)
        ident = {
            "product": self.product_text or "",
            "flavor": self.flavor_name or "",
            "diameter": self.particle_size or "",
            "weight": self.unit_weight or "",
        }
        header = "编码：" + (self.doc_code or "")
        # 页眉与文件名同源：doc_code 存的就是「PCT-<编号>-<日期>-<批次>-KH|HG」
        base_rows = self.env["qa.doc.base"].form_rows_for(self.work_id, self.market)
        try:
            data, _result = pct.render(src, items, ident=ident, header=header, base_rows=base_rows)
        except ValueError as exc:
            raise UserError("「%s」这份 PCT 重新生成失败：%s" % (src_label, exc)) from exc
        return self.file_name or ((self.doc_code or "PCT") + ".docx"), data


class QaDocPctLine(models.Model):
    """PCT 上的一行成分：基础料 / 香精成分，中文名、英文名、浓度、CAS 各一列。"""

    _name = "qa.doc.pct.line"
    _description = "PCT 成分行"
    _order = "pct_id, seq"

    pct_id = fields.Many2one("qa.doc.pct", required=True, ondelete="cascade", index=True)
    seq = fields.Integer(default=1, required=True)
    is_base = fields.Boolean(string="基础料", help="勾上的照模板保留（琼脂/洁冷胶/色素），其余是香精成分")
    name_cn = fields.Char(string="主要成分")
    name_en = fields.Char(string="英文名称")
    ratio = fields.Float(string="浓度%", digits=(10, 3))
    cas_no = fields.Char(string="CAS号")
    company_id = fields.Many2one(related="pct_id.company_id", store=True, index=True)

    _uniq = models.Constraint("unique (pct_id, seq)", "同一份 PCT 里行号不重复")
