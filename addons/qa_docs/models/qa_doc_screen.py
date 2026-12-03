
# -*- coding: utf-8 -*-
"""① 成分表与核对：拿数据库里的配方成分，对着启用清单逐行判。

口径与桌面版「成分合规工作台」一致（见 services/screen_engine.py 文件头），
差别只有两条，都是为了让 ERP 里看得更清楚：
  1. 同名成分重复出现几行时，每一行都写自己的结论（桌面版只标首行，其余行写「不在名单里」）；
  2. 成分行没填 CAS 号时，结论照样给，但会记一笔「缺 CAS」，并数出清单里「只有 CAS 没有名字」的条目有多少条——
     这些条目按名字永远查不到，不写出来就会把「查不到」当成「没有」。
"""
import base64
import hashlib
import os

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import config as odoo_config

from ..services import screen_engine as engine
from ..services import screen_xlsx

MARKETS = [("customer", "客户版"), ("customs", "海关版")]
MARKET_LABEL = dict(MARKETS)
# 客户版核客户清单（RU + RU92 中英对照），海关版核海关清单（CN 中国禁用成分）
SCOPE_LISTS = {"customer": ("RU", "RU92"), "customs": ("CN",)}
SCOPE_TITLE = {"customer": "客户RU核对", "customs": "海关核对"}
VERDICTS = [("hit", "禁用"), ("suspect", "疑似"), ("clear", "不在名单里")]
SEVERITIES = [("normal", "常规"), ("focus", "重点关注")]
# 引擎里说的是人话（常规/重点关注），库里存代码，出表再翻回去
SEVERITY_LABEL = dict(SEVERITIES)


class QaDocScreen(models.Model):
    """一次核对：作业单 × 清单（客户版/海关版）。每跑一次覆盖上一次，留最近一次的逐行结论与产物。"""

    _name = "qa.doc.screen"
    _description = "成分核对"
    _order = "work_id, market"

    work_id = fields.Many2one("qa.doc.batch", string="作业单", required=True, ondelete="cascade", index=True)
    market = fields.Selection(MARKETS, string="核对口径", required=True, index=True)
    name = fields.Char(compute="_compute_name", store=True)
    list_codes = fields.Char(string="清单代码")
    list_text = fields.Char(string="清单版本", help="如「中国禁用成分（2026-07-15）7686 条」")
    formula_ids = fields.Many2many("qa.doc.formula", string="参与核对的配方")
    line_ids = fields.One2many("qa.doc.screen.line", "screen_id", string="逐行结论")
    total_count = fields.Integer(compute="_compute_counts", store=True)
    hit_count = fields.Integer(compute="_compute_counts", store=True)
    suspect_count = fields.Integer(compute="_compute_counts", store=True)
    clear_count = fields.Integer(compute="_compute_counts", store=True)
    cas_missing_count = fields.Integer(compute="_compute_counts", store=True)
    verdict_label = fields.Char(compute="_compute_counts", store=True)
    state = fields.Selection([("done", "已完成"), ("void", "已作废")], default="done", required=True)
    run_at = fields.Datetime(string="核对时间", default=fields.Datetime.now)
    operator_id = fields.Many2one("res.users", string="核对人", default=lambda self: self.env.user)
    file_name = fields.Char(string="核对表文件")
    file_size = fields.Integer(string="字节数")
    file_sha256 = fields.Char(string="SHA256")
    file_path = fields.Char(string="服务器路径")
    attachment_id = fields.Many2one("ir.attachment", string="附件", ondelete="set null")
    company_id = fields.Many2one(related="work_id.company_id", store=True, index=True)
    note = fields.Text()

    _uniq = models.Constraint("unique (work_id, market)", "同一作业单的同一口径只留最近一次核对")

    @api.depends("work_id.name", "market")
    def _compute_name(self):
        for rec in self:
            rec.name = "%s / %s" % (rec.work_id.name or "?", MARKET_LABEL.get(rec.market, ""))

    @api.depends("line_ids.verdict", "line_ids.cas_missing")
    def _compute_counts(self):
        for rec in self:
            lines = rec.line_ids
            hits = len(lines.filtered(lambda r: r.verdict == "hit"))
            sus = len(lines.filtered(lambda r: r.verdict == "suspect"))
            total = len(lines)
            rec.total_count = total
            rec.hit_count = hits
            rec.suspect_count = sus
            rec.clear_count = total - hits - sus
            rec.cas_missing_count = len(lines.filtered(lambda r: r.cas_missing))
            rec.verdict_label = "禁用 %d · 疑似 %d · 不在 %d" % (hits, sus, total - hits - sus)

    # ---- 跑一次核对 ---------------------------------------------------- #
    @api.model
    def run_for_work(self, work, market):
        """读库里的配方行 → 建清单索引 → 逐行判定 → 落库 + 出表 + 回写作业单。"""
        if market not in MARKET_LABEL:
            raise UserError("核对口径不合法：%s" % market)
        work.ensure_one()
        formulas = work._ensure_formulas()

        product = work.product_id
        # 表头那一列跟桌面工具一样：香精编号（产品编码）+ 品名，而不是内部配方号
        product_text = ("%s %s" % (product.default_code or work.flavor_code or "", product.name or "")).strip()
        items = []
        for variant in ("customer", "customs"):
            formula = formulas.get(variant)
            if not formula:
                continue
            for ing in formula.ingredient_ids.sorted(lambda r: (r.seq, r.id)):
                items.append(
                    {
                        "formula": formula,
                        "ingredient": ing,
                        "variant": variant,
                        "name_cn": ing.material_name_cn or "",
                        "name_en": ing.material_name_en or "",
                        "cas_no": ing.cas_no or "",
                        "cas_raw": ing.cas_raw or "",
                        "pct": ing.pct_finished if ing.pct_finished is not None else ing.pct_flavor,
                    }
                )
        if not items:
            raise UserError("这张作业单还没有配方成分行，先在「配方成分」里把成分录进去。")

        bl, list_info = self._load_list(market)
        screen_obj = engine.Screen({market: bl})
        rows = []
        for seq, it in enumerate(items, start=1):
            hits, suspects = screen_obj.verdict(market, it["name_cn"], it["name_en"], it["cas_no"])
            if hits:
                v = hits[0]
                row = dict(verdict="hit", entry_display=v.entry_display,
                           basis=v.basis, score=1.0, reason=v.reason, severity="focus")
            elif suspects:
                v = max(suspects, key=lambda s: s.score)
                row = dict(verdict="suspect", entry_display=v.entry_display,
                           basis=v.basis, score=v.score, reason=v.reason,
                           severity="focus" if v.severity == "重点关注" else "normal")
            else:
                row = dict(verdict="clear", entry_display="", basis="",
                           score=0.0, reason="", severity="normal")
            row.update(
                seq=seq,
                formula_id=it["formula"].id,
                ingredient_id=it["ingredient"].id,
                variant=it["variant"],
                name_cn=it["name_cn"],
                name_en=it["name_en"],
                cas_no=engine.norm_cas(it["cas_no"]) or (it["cas_no"] or ""),
                pct=it["pct"],
                canonical_name=engine.canon_name(it["name_cn"]),
                cas_missing=not engine.norm_cas(it["cas_no"]),
                list_code=list_info["primary_code"],
                product_text=product_text,
                flavor_code_label="%s%s" % (it["formula"].flavor_code or "", "客户" if it["variant"] == "customer" else "海关"),
            )
            rows.append(row)

        screen = self.search([("work_id", "=", work.id), ("market", "=", market)], limit=1)
        vals = {
            "work_id": work.id,
            "market": market,
            "list_codes": ",".join(SCOPE_LISTS[market]),
            "list_text": list_info["text"],
            "formula_ids": [(6, 0, [f.id for f in formulas.values()])],
            "state": "done",
            "run_at": fields.Datetime.now(),
        }
        if screen:
            screen.line_ids.unlink()
            screen.write(vals)
        else:
            screen = self.create(vals)
        self.env["qa.doc.screen.line"].create([dict(row, screen_id=screen.id) for row in rows])
        screen._generate_file(rows, list_info)
        work._apply_screen_conclusion()
        return screen

    def _load_list(self, market):
        """读启用清单行进索引。用原生 SQL：7952 行逐条走 ORM 要一秒以上，而这里只读一次。"""
        codes = SCOPE_LISTS[market]
        self.env.cr.execute(
            """
            SELECT bl.list_code, bl.name, bl.version_label, l.id, l.cas_no, l.name_cn, l.name_en, l.reason
              FROM qa_doc_banlist_line l
              JOIN qa_doc_banlist bl ON bl.id = l.banlist_id
             WHERE bl.state = 'active' AND l.active AND bl.list_code = ANY(%s)
          ORDER BY bl.list_code, l.seq
            """,
            (list(codes),),
        )
        merged = engine.BanList(market, SCOPE_TITLE[market])
        seen = {}
        for list_code, list_name, version, line_id, cas, name_cn, name_en, reason in self.env.cr.fetchall():
            merged.add(engine.Entry(list_code, list_code, line_id, name_cn or "", name_en or "",
                                    engine.norm_cas(cas), reason or "", ""))
            if list_code not in seen:
                seen[list_code] = {"list_code": list_code, "name": list_name or list_code,
                                   "version_label": version or "", "line_count": 0}
            seen[list_code]["line_count"] += 1
        parts = [
            "%s %s（%d 条）" % (info["name"], info["version_label"], info["line_count"])
            for info in seen.values()
        ]
        cas_only = len([e for e in merged.entries if e.cas and not e.name_cn])
        return merged, {
            "text": "；".join(parts),
            "primary_code": codes[0],
            "cas_only": cas_only,
            "line_count": len(merged.entries),
        }

    # ---- 出表 --------------------------------------------------------- #
    def _xlsx_rows(self, rows=None):
        """把逐行结论整理成出表用的行（含抬头文案）。rows 为空时从库里读。"""
        self.ensure_one()
        if rows is None:
            rows = []
            for r in self.line_ids.sorted(lambda x: (x.seq, x.id)):
                rows.append(
                    {
                        "verdict": r.verdict, "entry_display": r.entry_display or "",
                        "basis": r.basis or "", "score": r.score or 0.0, "reason": r.reason or "",
                        "severity": r.severity or "normal", "seq": r.seq,
                        "name_cn": r.name_cn or "", "name_en": r.name_en or "",
                        "cas_no": r.cas_no or "", "pct": r.pct,
                        "canonical_name": r.canonical_name or "",
                        "flavor_code_label": r.flavor_code_label or "",
                        "product_text": r.product_text or "",
                        "variant": r.variant,
                    }
                )
        work = self.work_id
        product = work.product_id
        product_text = ("%s %s" % (product.default_code or work.flavor_code or "", product.name or "")).strip()
        out = []
        for r in rows:
            out.append(
                dict(
                    r,
                    severity=SEVERITY_LABEL.get(r.get("severity") or "normal", "常规"),
                    product_text=r.get("product_text") or product_text,
                    flavor_code_label=r.get("flavor_code_label") or self._flavor_code_label(r.get("variant")),
                )
            )
        return out

    def _flavor_code_label(self, variant):
        formula = self.formula_ids.filtered(lambda f: f.variant == variant)[:1]
        code = (formula.flavor_code if formula else "") or self.work_id.flavor_code or ""
        suffix = "客户" if variant == "customer" else "海关"
        return "%s%s" % (code, suffix)

    def _file_name(self):
        self.ensure_one()
        work = self.work_id
        code = (work.product_id.default_code or work.flavor_code or "配方")
        lot = work.lot_no or ""
        tag = SCOPE_TITLE[self.market]
        return "%s-%s%s.xlsx" % (tag, code, ("-" + lot) if lot else "")

    def _generate_file(self, rows, list_info):
        self.ensure_one()
        xrows = self._xlsx_rows(rows)
        meta = {
            "sheet_name": SCOPE_TITLE[self.market],
            "market": self.market,
            "list_text": list_info["text"],
            "search_word": self.work_id.product_id.default_code or self.work_id.flavor_code or self.work_id.name,
            "cas_missing_text": "有 %d 行没填 CAS 号（共 %d 行）：这些行只按名字比对；清单里只有 CAS 号、没写名字的条目有 %d 条，"
                                "对这些行查不到，补上 CAS 后重跑才算核完"
                                % (len([r for r in xrows if r["cas_missing"]]), len(xrows), list_info["cas_only"]),
            "generated_at": fields.Datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        data = screen_xlsx.build(meta, xrows)
        file_name = self._file_name()
        dirname = os.path.join(odoo_config["data_dir"], "qa_docs", "checks")
        os.makedirs(dirname, exist_ok=True)
        path = os.path.join(dirname, file_name)
        with open(path, "wb") as fh:
            fh.write(data)
        sha = hashlib.sha256(data).hexdigest()

        Attachment = self.env["ir.attachment"]
        att = self.search_attachment() or Attachment
        vals = {
            "name": file_name,
            "raw": data,
            "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "res_model": self._name,
            "res_id": self.id,
        }
        if att:
            att.write(vals)
        else:
            att = Attachment.create(vals)
        self.write(
            {
                "file_name": file_name,
                "file_size": len(data),
                "file_sha256": sha,
                "file_path": path,
                "attachment_id": att.id,
            }
        )
        # 作业单第①步的产物登记：同一口径只留一条，重跑覆盖
        Artifact = self.env["qa.doc.batch.artifact"]
        art = Artifact.search(
            [("work_id", "=", self.work_id.id), ("step_code", "=", "check"), ("market", "=", self.market)],
            limit=1,
        )
        art_vals = {
            "work_id": self.work_id.id,
            "step_code": "check",
            "market": self.market,
            "file_name": file_name,
            "file_size": len(data),
            "kind": "xlsx",
            "path": path,
            "file_sha256": sha,
            "generated_at": fields.Datetime.now(),
        }
        if art:
            art.write(art_vals)
        else:
            Artifact.create(art_vals)

    def search_attachment(self):
        self.ensure_one()
        return self.env["ir.attachment"].search(
            [("res_model", "=", self._name), ("res_id", "=", self.id)], limit=1
        )

    def export_bytes(self):
        """按库里现存的逐行结论重新出表（不依赖磁盘上那份文件还在不在）。"""
        self.ensure_one()
        _, list_info = self._load_list(self.market)
        xrows = self._xlsx_rows()
        miss = len(self.line_ids.filtered(lambda r: r.cas_missing))
        meta = {
            "sheet_name": SCOPE_TITLE[self.market],
            "market": self.market,
            "list_text": list_info["text"],
            "search_word": self.work_id.product_id.default_code or self.work_id.flavor_code or self.work_id.name,
            "cas_missing_text": "有 %d 行没填 CAS 号（共 %d 行）：这些行只按名字比对；清单里只有 CAS 号、没写名字的条目有 %d 条，"
                                "对这些行查不到，补上 CAS 后重跑才算核完"
                                % (miss, len(self.line_ids), list_info["cas_only"]),
            "generated_at": (self.run_at or fields.Datetime.now()).strftime("%Y-%m-%d %H:%M:%S"),
        }
        return self._file_name(), screen_xlsx.build(meta, xrows)


class QaDocScreenLine(models.Model):
    """一行成分的结论：禁用 / 疑似 / 不在名单里，附名单上那条、怎么判的、分数、缺不缺 CAS。"""

    _name = "qa.doc.screen.line"
    _description = "成分核对明细"
    _order = "screen_id, seq"

    screen_id = fields.Many2one("qa.doc.screen", required=True, ondelete="cascade", index=True)
    seq = fields.Integer(default=1, required=True)
    variant = fields.Selection(MARKETS, string="配方版本", required=True)
    formula_id = fields.Many2one("qa.doc.formula", string="配方")
    ingredient_id = fields.Many2one("qa.doc.ingredient", string="成分行")
    flavor_code_label = fields.Char(string="香精编号")
    product_text = fields.Char(string="编号及英文品名")
    name_cn = fields.Char(string="成分名称")
    name_en = fields.Char(string="英文名称")
    cas_no = fields.Char(string="CAS号")
    cas_missing = fields.Boolean(string="缺CAS")
    pct = fields.Float(string="比例%", digits=(10, 3))
    canonical_name = fields.Char(string="归一化名")
    verdict = fields.Selection(VERDICTS, required=True, index=True)
    entry_display = fields.Char(string="名单里的哪一条")
    entry_line_id = fields.Many2one("qa.doc.banlist.line", string="清单条目")
    list_code = fields.Char(string="清单")
    basis = fields.Char(string="怎么判的")
    score = fields.Float(string="相似度", digits=(5, 3))
    reason = fields.Text(string="原因/备注")
    severity = fields.Selection(SEVERITIES, default="normal", required=True)
    company_id = fields.Many2one(related="screen_id.company_id", store=True, index=True)

    _uniq = models.Constraint("unique (screen_id, seq)", "同一次核对里行号不重复")
