# -*- coding: utf-8 -*-
"""第③步 MSDS：一份作业单出四份（客户版/海关版 × 中文/英文）。

数据来路（用户 2026-12-04 定）：
  · 组分 = 第②步基础料（没填就用模板那几行）+ 这一版配方；含量：客户版印档位、
    海关版印具体值（第 2 部分两边加权用同一套原始含量）；
  · EC 号 / CLP 分类 / SCL / M 因子 = ECHA CHEM（带文件缓存，查过不重查）；
  · 第 11/12 部分毒性 = **先查 ECHA 卷宗，缺的用组分毒性库补**，四份同一套；
  · 第 2 部分判定 = hazard.py（同一套组分、两版同口径，结论一致）；
  · 第 9 部分那六个数（密度/溶解度/单粒胶囊重/外观/pH/制表人）是作业单上手填的。
"""

import hashlib
import io
import os
import re

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import config as odoo_config

from ..services import echa, toxlib
from ..services import hazard as hz
from ..services.docx_writer import msds, naming

MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

SCOPES = [("customer", "客户版"), ("customs", "海关版")]
LANGS = [("ch", "中文"), ("en", "英文")]


class QaDocMsds(models.Model):
    """一份 MSDS：作业单 × 口径 × 语言，共四条。"""

    _name = "qa.doc.msds"
    _description = "安全技术说明书（MSDS）"
    _order = "work_id, scope, lang"

    work_id = fields.Many2one(
        "qa.doc.batch", string="作业单", required=True, ondelete="cascade", index=True
    )
    scope = fields.Selection(SCOPES, string="口径", required=True, index=True)
    lang = fields.Selection(LANGS, string="语言", required=True, index=True)
    name = fields.Char(compute="_compute_name", store=True)
    template_text = fields.Char(string="版式")
    product_code = fields.Char(string="商品名")
    flavor = fields.Char(string="香型")
    row_count = fields.Integer(string="组分行数")
    missing = fields.Integer(string="没查到 EC/分类的行")
    hazard_text = fields.Char(string="第 2 部分结论")
    hazard_json = fields.Json(string="第 2 部分明细")
    rows = fields.Json(string="第 3 部分组分")
    tox = fields.Json(string="第 11/12 部分用的数")
    warn_text = fields.Text(string="提醒")
    file_name = fields.Char(string="文件名")
    file_size = fields.Integer(string="字节数")
    file_sha256 = fields.Char(string="SHA256")
    file_path = fields.Char(string="服务器路径")
    attachment_id = fields.Many2one("ir.attachment", string="附件", ondelete="set null")
    state = fields.Selection([("done", "已完成"), ("void", "已作废")], default="done", required=True)
    run_at = fields.Datetime(string="填表时间", default=fields.Datetime.now)
    operator_id = fields.Many2one("res.users", default=lambda self: self.env.user)
    company_id = fields.Many2one(related="work_id.company_id", store=True, index=True)
    note = fields.Text()

    _uniq = models.Constraint("unique (work_id, scope, lang)", "同一作业单每份只留最近一次")

    @api.depends("work_id.name", "scope", "lang")
    def _compute_name(self):
        scope_label = dict(SCOPES)
        lang_label = dict(LANGS)
        for rec in self:
            rec.name = "%s / %s%s" % (rec.work_id.name or "?",
                                      scope_label.get(rec.scope, ""),
                                      lang_label.get(rec.lang, ""))

    # ---- 版式 -------------------------------------------------------------- #
    def _template_file(self, src, scope, lang_key, uniq=""):
        """模板来源 → python-docx 能打开的文件路径。

        模板记录挂了附件时 resolve() 给的是 BytesIO，落一份临时文件再用（与生成时那些
        临时文件同一个目录，用完就删——文件名带上作业单 id，两家客户同时出不会互相覆盖）。
        """
        if isinstance(src, str):
            return src
        tmp_dir = os.path.join(odoo_config["data_dir"], "qa_docs", "msds")
        os.makedirs(tmp_dir, exist_ok=True)
        path = os.path.join(tmp_dir, "tpl_%s_%s_%s.docx" % (scope, lang_key, uniq or "x"))
        with open(path, "wb") as fh:
            fh.write(src.getvalue() if hasattr(src, "getvalue") else src.read())
        return path

    # ---- 组分 -------------------------------------------------------------- #
    def _ingredients(self, work, scope):
        """基础料 + 这一版配方：[(name_cn, name_en, cas, ratio)]，顺序照表。"""
        rows = []
        base = self.env["qa.doc.base"].form_rows_for(work, scope)
        if not base:
            from ..services.docx_writer import pct as pct_service

            path, _label, _tpl = self.env["qa.doc.pct"]._template_for(scope, work.customer_id)
            base = [pct_service.FormRow(r["cn"], r["en"], float(r["pct"] or 0), r["cas"])
                    for r in pct_service.template_base_rows(path)]
        for row in base:
            rows.append((row.name_cn, naming.en_name(row.name_en), row.cas or "",
                         float(row.ratio or 0)))
        formulas = work._ensure_formulas()
        formula = formulas.get(scope)
        if not formula:
            raise UserError(
                "%s还没有配方，MSDS 第 3 部分填不出来：先在「配方成分」里录入这一版。"
                % dict(SCOPES)[scope]
            )
        for line in formula.ingredient_ids.sorted(lambda r: (r.seq, r.id)):
            rows.append((line.material_name_cn or "",
                         naming.en_name(line.material_name_en or ""),
                         line.cas_no or "", float(line.pct_finished or 0)))
        return rows

    def _printed_pct(self, ratio, scope):
        """客户版印档位、海关版印具体值（与工作台一致）。"""
        return msds.range_of(ratio) if scope == "customer" else "%.3f" % ratio

    # ---- 一次出四份 -------------------------------------------------------- #
    @api.model
    def run_for_work(self, work):
        work.ensure_one()
        code = naming.doc_code_of(
            work.trade_name,
            (work.product_id.default_code or work.flavor_code or "").strip(),
        )
        conflict = naming.code_conflict(code, (work.product_id.default_code or "").strip())
        if conflict:
            raise UserError(conflict)
        flavor = (work.flavor_name or "").strip()
        if not code:
            raise UserError("作业单上没有商品名/编号，MSDS 的「其他名称」与第 3 部分填不出来。")
        if not flavor:
            raise UserError("作业单上的香型还空着——MSDS 第 9 部分的「气味」印的就是它。")

        # 按这一家的文档路线决定出哪几份（没配路线的客户=4 份，与老行为一致）
        want = work._route_msds_pairs()
        if not want:
            raise UserError("这一家的文档路线里没有 MSDS 任何一份。要出就到「客户 / 发货商」里勾上。")
        scopes = [s for s in ("customer", "customs") if any(sc == s for sc, _lk in want)]
        results = []
        for scope in scopes:
            langs = [(lk, letter) for lk, letter in (("ch", "CH"), ("en", "EN"))
                     if (scope, lk) in want]
            ings = self._ingredients(work, scope)
            cases = sorted({cas for _cn, _en, cas, _r in ings if cas})
            # 分类（带缓存）与卷宗毒性（带缓存）只查一次，两版共用
            found, tox_raw = {}, {}
            for cas in cases:
                try:
                    found[cas] = echa.lookup_cached(cas)
                except echa.EchaError as exc:
                    found[cas] = {"ok": False, "note": str(exc)}
                try:
                    tox_raw[cas] = echa.toxicity_cached(cas)
                except echa.EchaError as exc:
                    tox_raw[cas] = {"ok": False, "note": str(exc)}
            tox = toxlib.merge_records(tox_raw, cases)
            # 第 2 部分：同一套组分判一次（两种语言共用）
            comps = []
            for _cn, _en, cas, ratio in ings:
                rec = found.get(cas) or {}
                comps.append(hz.Comp(
                    name=_cn or _en, weight=ratio,
                    clp=str(rec.get("clp_en") or "") or "未分类",
                    mf=hz.mf_of(str(rec.get("mf") or "")),
                    scl=str(rec.get("scl") or ""),
                    scl_map=hz.scl_map_of(rec, "harmonized"),
                ))
            hazard_res = hz.classify(comps)
            hazard_json = {
                "verdicts": [{"fam": v.fam, "cat": v.cat, "route": v.route}
                             for v in hazard_res.verdicts],
                "hcodes": hazard_res.hcodes,
                "pictograms": hazard_res.pictograms,
                "signal": hazard_res.signal,
                "summary_ch": hazard_res.summary("ch"),
                "summary_en": hazard_res.summary("en"),
                "notes": hazard_res.notes,
            }
            physical = {
                "density": (work.msds_density or "").strip(),
                "solubility": (work.msds_solubility or "").strip(),
                "cap_mg": (work.msds_cap_mg or "").strip(),
                "appearance": (work.msds_appearance or "").strip(),
                "ph": (work.msds_ph or "").strip(),
            }
            maker = (work.msds_maker or "").strip()
            for lang_key, letter in langs:
                is_en = lang_key == "en"
                printed = []
                for cn, en, cas, ratio in ings:
                    rec = found.get(cas) or {}
                    clp = ((rec.get("clp_en") if is_en else rec.get("clp_cn")) or "").strip()
                    ec = str(rec.get("ec") or "") if rec.get("ok") else ""
                    scl = ""
                    if clp:
                        scl = " ; ".join(x for x in (str(rec.get("scl") or ""),
                                                     str(rec.get("mf") or "")) if x) or "-"
                    else:
                        scl = "-"
                    printed.append({
                        "name": (en if is_en else cn) or cn or en,
                        "cas": cas, "ec": ec,
                        "index": str(rec.get("index") or "-") or "-",
                        "pct": self._printed_pct(ratio, scope),
                        "clp": clp or ("Not Classified" if is_en else "未分类"),
                        "scl": scl, "wt": ratio,
                    })
                rows = [msds.MsdsRow(name=p["name"], cas=p["cas"], pct=p["pct"],
                                     ec=p["ec"], index=p["index"], clp=p["clp"],
                                     scl=p["scl"], wt=p["wt"]) for p in printed]
                src, tpl_label, _tpl = self.env["qa.doc.template"].resolve(
                    "msds_%s_%s" % (scope, lang_key), work.customer_id
                )
                template = self._template_file(src, scope, lang_key, work.id)
                buf = io.BytesIO()
                tmp = os.path.join(odoo_config["data_dir"], "qa_docs", "msds")
                os.makedirs(tmp, exist_ok=True)
                tmp_path = os.path.join(tmp, "tmp_%s_%s.docx" % (scope, lang_key))
                result = msds.fill(template, rows, msds.Path(tmp_path),
                                   hazard_res=hazard_res, physical=physical,
                                   tox=tox, ident={"code": code, "flavor": flavor},
                                   sign={"by": maker or "",
                                         "date": str(work.msds_date or "")} if (maker or work.msds_date) else None)
                if not isinstance(src, str):  # 客户专属版式是临时落盘的，填完就删
                    try:
                        os.remove(template)
                    except OSError:
                        pass
                # 页眉那一行「编码：MSDS-…」（每页都有）：模板里没有，跟 PCT/TDS 一样后加
                scope_cn = "海关" if scope == "customs" else "客户"
                header_line = naming.header_text(
                    "MSDS", code, naming.day8(work.prod_date),
                    naming.batch_of(work.lot_no), scope_cn, lang_key,
                )
                try:
                    from docx import Document as _DocxDocument

                    stamped = _DocxDocument(tmp_path)
                    if naming.stamp(stamped, "MSDS", header_line):
                        stamped.save(tmp_path)
                except Exception:  # noqa: BLE001
                    pass
                with open(tmp_path, "rb") as fh:
                    data = fh.read()
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
                buf.write(data)
                sha = hashlib.sha256(data).hexdigest()
                # 文件名叫法跟 PCT / TDS 对齐：MSDS-<编号>-<生产日期>-<批次>-<KH|HG>-<CH|EN>[-报关资料].docx
                file_name = naming.file_stem(
                    "MSDS", code, naming.day8(work.prod_date),
                    naming.batch_of(work.lot_no), scope_cn, lang_key,
                ) + ".docx"
                stem = re.sub(r"[^\w.\-]+", "-", file_name)
                dirname = os.path.join(odoo_config["data_dir"], "qa_docs", "msds")
                path = os.path.join(dirname, stem)
                with open(path, "wb") as fh:
                    fh.write(data)

                rec = self.search([("work_id", "=", work.id), ("scope", "=", scope),
                                   ("lang", "=", lang_key)], limit=1) or self
                vals = {
                    "work_id": work.id, "scope": scope, "lang": lang_key,
                    "template_text": tpl_label,
                    "product_code": code, "flavor": flavor,
                    "row_count": result.rows, "missing": result.missing,
                    "hazard_text": result.hazard or hazard_res.summary(lang_key),
                    "hazard_json": hazard_json,
                    "rows": printed, "tox": tox,
                    "warn_text": "\n".join(result.warnings) or False,
                    "file_name": stem, "file_size": len(data), "file_sha256": sha,
                    "file_path": path, "state": "done", "run_at": fields.Datetime.now(),
                }
                if rec.id:
                    rec.write(vals)
                else:
                    rec = self.create(vals)
                rec._store_attachment(data, stem)
                rec._store_artifact(sha)
                work._fact_doc_status("F67_DOC" if lang_key == "en" else "F66_DOC", file_name,
                                      variant=scope)
                results.append(rec)
        work._apply_msds_conclusion()
        return results

    def _store_attachment(self, data, file_name):
        Attachment = self.env["ir.attachment"]
        att = self.attachment_id or Attachment.search(
            [("res_model", "=", self._name), ("res_id", "=", self.id)], limit=1
        )
        vals = {"name": file_name, "raw": data, "mimetype": MIME_DOCX,
                "res_model": self._name, "res_id": self.id}
        if att:
            att.write(vals)
        else:
            att = Attachment.create(vals)
        self.attachment_id = att.id

    def _store_artifact(self, sha):
        Artifact = self.env["qa.doc.batch.artifact"]
        art = Artifact.search(
            [("work_id", "=", self.work_id.id), ("step_code", "=", "msds"),
             ("file_name", "=", self.file_name)], limit=1,
        )
        vals = {"work_id": self.work_id.id, "step_code": "msds", "market": self.scope,
                "file_name": self.file_name,
                "file_size": self.file_size, "kind": "docx", "path": self.file_path,
                "file_sha256": sha, "generated_at": fields.Datetime.now()}
        if art:
            art.write(vals)
        else:
            Artifact.create(vals)

    def export_bytes(self):
        """按库里存的行重填一份（不依赖磁盘上那份还在不在）。"""
        self.ensure_one()
        if not self.rows:
            raise UserError("这份 MSDS 库里没存组分，重新跑一次第③步再来下载。")
        rows = [msds.MsdsRow(name=p["name"], cas=p["cas"], pct=p["pct"], ec=p.get("ec", ""),
                             index=p.get("index", "-"), clp=p.get("clp", ""),
                             scl=p.get("scl", "-"), wt=p.get("wt"))
                for p in self.rows]
        template = msds.template_path("%s_%s" % (self.scope, self.lang))
        tmp = os.path.join(odoo_config["data_dir"], "qa_docs", "msds")
        os.makedirs(tmp, exist_ok=True)
        path = os.path.join(tmp, "re_%s.docx" % self.id)
        hz_res = None
        if self.hazard_json:
            hz_res = _FakeHazard(self.hazard_json).result(self.lang)
        work = self.work_id
        maker = ((work.msds_maker or "").strip() if work else "")
        make_day = (str(work.msds_date or "") if work else "")
        res = msds.fill(template, rows, msds.Path(path), hazard_res=hz_res,
                        tox=self.tox or {}, ident={"code": self.product_code or "",
                                                   "flavor": self.flavor or ""},
                        sign={"by": maker, "date": make_day} if (maker or make_day) else None)
        # 下载这条路也要印页眉编码（生成时有、重新填时漏了就会"同一个名字两个版本不一样"）
        scope_cn = "海关" if self.scope == "customs" else "客户"
        header_line = naming.header_text(
            "MSDS", self.product_code or "",
            naming.day8(work.prod_date) if work else "",
            naming.batch_of(work.lot_no if work else ""),
            scope_cn, self.lang,
        )
        try:
            from docx import Document as _DocxDocument

            stamped = _DocxDocument(path)
            if naming.stamp(stamped, "MSDS", header_line):
                stamped.save(path)
        except Exception:  # noqa: BLE001
            pass
        with open(path, "rb") as fh:
            data = fh.read()
        try:
            os.remove(path)
        except OSError:
            pass
        return self.file_name or "MSDS.docx", data


class _FakeHazard:
    """把库里存的判定明细还原成 hazard.Result（重新导出时用，不再联网）。"""

    def __init__(self, payload):
        self.payload = payload or {}

    def result(self, lang):
        payload = self.payload
        verdicts = [hz.Verdict(fam=v["fam"], cat=v["cat"], route=v.get("route") or "")
                    for v in payload.get("verdicts") or []]
        return hz.Result(
            verdicts=verdicts,
            hcodes=list(payload.get("hcodes") or []),
            pictograms=list(payload.get("pictograms") or []),
            signal=payload.get("signal") or "",
            notes=list(payload.get("notes") or []),
        )
