# -*- coding: utf-8 -*-
"""JSON 接口：文档台账、核对小结、事实、禁用清单、配方、产物。"""
import base64
import hashlib
import io
import os

from odoo import fields, http
from odoo.exceptions import UserError
from odoo.http import request
from odoo.tools import config as odoo_config

from .common import API, _user_payload, api, arg_int, body, d, dt, err, m2o, paging, s, selection
from .serializers import ser_document, ser_fact, ser_summary


class DocumentsMixin:
    @http.route(API + "/me", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def me(self, **kw):
        return _user_payload()

    @http.route(API + "/meta", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def meta(self, **kw):
        Doc = request.env["qa.doc.document"]
        Check = request.env["qa.doc.check"]
        Fact = request.env["qa.doc.fact"]
        Field = request.env["qa.doc.field"]
        return {
            "doc_type": [{"value": k, "label": v} for k, v in Doc._fields["doc_type"].selection],
            "variant": [{"value": k, "label": v} for k, v in Doc._fields["variant"].selection],
            "state": [{"value": k, "label": v} for k, v in Doc._fields["state"].selection],
            "check_result": [{"value": k, "label": v} for k, v in Check._fields["result"].selection],
            "fact_state": [{"value": k, "label": v} for k, v in Fact._fields["state"].selection],
            "entity_type": [{"value": k, "label": v} for k, v in Fact._fields["entity_type"].selection],
            "null_reason": [{"value": k, "label": v} for k, v in Fact._fields["null_reason"].selection],
            "data_type": [{"value": k, "label": v} for k, v in Field._fields["data_type"].selection],
            "products": request.env["product.product"].sudo().search_read([], ["id", "name", "default_code"], limit=500),
            "batches": request.env["qa.batch"].sudo().search_read([], ["id", "name"], limit=500),
        }

    @http.route(API + "/dashboard", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def dashboard(self, **kw):
        Doc = request.env["qa.doc.document"]
        Check = request.env["qa.doc.check"]
        Fact = request.env["qa.doc.fact"]
        Summary = request.env["qa.doc.check.summary"]
        Banlist = request.env["qa.doc.banlist"]
        Line = request.env["qa.doc.banlist.line"]
        Work = request.env["qa.doc.batch"]
        Artifact = request.env["qa.doc.batch.artifact"]
        pending_rows = Summary.search([("pending_count", ">", 0)], order="pending_count desc", limit=5)
        works = Work.search([("active", "=", True)])
        todo_works = works.filtered(
            lambda w: w.state != "void"
            and any(s.state not in ("done", "skip") for s in w.step_ids)
        )
        return {
            "batches": {
                "total": len(works),
                "running": len(works.filtered(lambda w: w.state == "running")),
                "done": len(works.filtered(lambda w: w.state == "done")),
                "void": len(works.filtered(lambda w: w.state == "void")),
                "artifacts": Artifact.search_count([]),
                "todo": len(todo_works),
                "recent": [
                    {
                        "id": w.id, "name": s(w.name), "state": w.state,
                        "state_label": selection(w, "state"),
                        "product": m2o(w.product_id), "lot_no": s(w.lot_no),
                        "step_done": w.step_done_count, "step_total": w.step_total,
                        "artifact_count": w.artifact_count,
                    }
                    for w in works.sorted(lambda r: r.id, reverse=True)[:6]
                ],
            },
            "documents": {
                "total": Doc.search_count([]),
                "draft": Doc.search_count([("state", "=", "draft")]),
                "issued": Doc.search_count([("state", "=", "issued")]),
                "void": Doc.search_count([("state", "=", "void")]),
            },
            "checks": {
                "total": Check.search_count([]),
                "pending": Check.search_count([("result", "=", "pending")]),
                "fail": Check.search_count([("result", "=", "fail")]),
            },
            "facts": {
                "total": Fact.search_count([]),
                "pending": Fact.search_count([("state", "=", "pending")]),
                "confirmed": Fact.search_count([("state", "=", "confirmed")]),
            },
            "banlists": {
                "versions": Banlist.search_count([("active", "=", True)]),
                "lines": Line.search_count([("active", "=", True)]),
            },
            "pending_documents": [ser_summary(r) for r in pending_rows],
            "recent_documents": [ser_document(r) for r in Doc.search([], order="id desc", limit=5)],
        }

    @http.route(API + "/documents", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def documents(self, **kw):
        Doc = request.env["qa.doc.document"]
        args = request.httprequest.args
        domain = []
        for key in ("state", "doc_type", "variant"):
            value = args.get(key)
            if value:
                domain.append((key, "=", value))
        for key in ("product_id", "batch_id"):
            value = arg_int(key, source=args)
            if value:
                domain.append((key, "=", value))
        q = (args.get("q") or "").strip()
        if q:
            domain += ["|", "|", ("name", "ilike", q), ("entity_key", "ilike", q), ("signer_name", "ilike", q)]
        page, limit, offset = paging(20)
        total = Doc.search_count(domain)
        records = Doc.search(domain, order="id desc", limit=limit, offset=offset)
        return {"total": total, "page": page, "page_size": limit, "items": [ser_document(r) for r in records]}

    @http.route(API + "/documents/<int:doc_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def document_detail(self, doc_id, **kw):
        Doc = request.env["qa.doc.document"]
        doc = Doc.browse(doc_id).exists()
        if not doc:
            raise UserError("文档不存在或已删除。")
        chain = Doc.search(
            [
                ("product_id", "=", doc.product_id.id),
                ("batch_id", "=", doc.batch_id.id),
                ("doc_type", "=", doc.doc_type),
                ("variant", "=", doc.variant),
            ],
            order="revision desc",
        )
        summary = request.env["qa.doc.check.summary"].search([("document_id", "=", doc.id)], limit=1)
        data = ser_document(doc, with_checks=True)
        data["summary"] = ser_summary(summary) if summary else None
        data["chain"] = [
            {"id": r.id, "name": r.name, "revision": r.revision, "state": r.state, "signed_at": dt(r.signed_at)}
            for r in chain
        ]
        data["runs"] = [
            {
                "id": run.id,
                "rule_version": run.rule_version,
                "run_at": dt(run.run_at),
                "output_text": run.output_text,
                "inputs": run.inputs,
            }
            for run in doc.run_ids
        ]
        return data

    @http.route(API + "/documents/<int:doc_id>/issue", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def document_issue(self, doc_id, **kw):
        doc = request.env["qa.doc.document"].browse(doc_id).exists()
        if not doc:
            raise UserError("文档不存在或已删除。")
        payload = body()
        vals = {}
        if payload.get("signer_id"):
            vals["signer_id"] = int(payload["signer_id"])
        if payload.get("signer_name"):
            vals["signer_name"] = payload["signer_name"]
        if payload.get("sign_note"):
            vals["sign_note"] = payload["sign_note"]
        if payload.get("issued_on"):
            vals["issued_on"] = fields.Date.to_date(payload["issued_on"])
        if vals:
            doc.write(vals)
        doc.action_issue()
        return ser_document(doc)

    @http.route(API + "/documents/<int:doc_id>/reissue", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def document_reissue(self, doc_id, **kw):
        doc = request.env["qa.doc.document"].browse(doc_id).exists()
        if not doc:
            raise UserError("文档不存在或已删除。")
        action = doc.action_reissue()
        new = request.env["qa.doc.document"].browse(action["res_id"])
        return {"new_document": ser_document(new), "source_document": ser_document(doc)}

    @http.route(API + "/documents/<int:doc_id>/void", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def document_void(self, doc_id, **kw):
        doc = request.env["qa.doc.document"].browse(doc_id).exists()
        if not doc:
            raise UserError("文档不存在或已删除。")
        doc.action_void(body().get("reason"))
        return ser_document(doc)

    @http.route(API + "/check-summary", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def check_summary(self, **kw):
        Summary = request.env["qa.doc.check.summary"]
        domain = []
        if request.httprequest.args.get("only_pending") in ("1", "true", "yes"):
            domain.append(("pending_count", ">", 0))
        page, limit, offset = paging(50)
        total = Summary.search_count(domain)
        rows = Summary.search(domain, order="pending_count desc, document_id desc", limit=limit, offset=offset)
        return {"total": total, "page": page, "page_size": limit, "items": [ser_summary(r) for r in rows]}

    @http.route(API + "/work-todos", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def work_todos(self, **kw):
        """「待核汇总」的批次部分：还没走完五步的作业单 + 缺哪几步/缺哪些产物。"""
        Work = request.env["qa.doc.batch"]
        args = request.httprequest.args
        items, total = [], 0
        for work in Work.search([("active", "=", True), ("state", "!=", "void")], order="id desc"):
            todo = work.step_ids.filtered(lambda s: s.state not in ("done", "skip"))
            if not todo and work.state == "done":
                continue
            total += 1
            if len(items) >= 60:
                continue
            items.append({
                "id": work.id, "name": s(work.name), "state": work.state,
                "state_label": selection(work, "state"),
                "product": m2o(work.product_id), "lot_no": s(work.lot_no),
                "step_done": work.step_done_count, "step_total": work.step_total,
                "outstanding": [
                    {"code": st.code, "label": selection(st, "code"), "state": st.state,
                     "state_label": selection(st, "state")}
                    for st in todo.sorted(lambda r: r.seq)
                ],
                "artifact_count": work.artifact_count,
                "facts_pending": request.env["qa.doc.fact"].search_count([
                    ("entity_key", "=", s(work.name)), ("state", "=", "pending"),
                ]) if work.name else 0,
                "updated_at": work.write_date and fields.Datetime.to_string(work.write_date) or "",
            })
        return {"total": total, "items": items}

    @http.route(API + "/fields", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def fields_registry(self, **kw):
        Field = request.env["qa.doc.field"]
        args = request.httprequest.args
        domain = [("active", "=", True)]
        if args.get("entity_scope"):
            domain.append(("entity_scope", "=", args["entity_scope"]))
        if args.get("state"):
            domain.append(("state", "=", args["state"]))
        q = (args.get("q") or "").strip()
        if q:
            domain += ["|", "|", ("code", "ilike", q), ("name", "ilike", q), ("owner", "ilike", q)]
        page, limit, offset = paging(200)
        total = Field.search_count(domain)
        rows = Field.search(domain, order="sequence, code", limit=limit, offset=offset)
        return {
            "total": total,
            "page": page,
            "page_size": limit,
            "items": [
                {
                    "id": r.id,
                    "code": s(r.code),
                    "name": s(r.name),
                    "data_type": r.data_type,
                    "data_type_label": selection(r, "data_type"),
                    "unit": s(r.unit),
                    "enum_values": s(r.enum_values),
                    "entity_scope": r.entity_scope,
                    "required": r.required,
                    "owner": s(r.owner),
                    "state": r.state,
                    "effective_version": s(r.effective_version),
                    "source_ref": s(r.source_ref),
                    "note": s(r.note),
                }
                for r in rows
            ],
        }

    @http.route(API + "/facts", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def facts(self, **kw):
        Fact = request.env["qa.doc.fact"]
        args = request.httprequest.args
        domain = []
        for key in ("entity_type", "entity_key", "field_code", "state", "variant", "null_reason"):
            value = args.get(key)
            if value:
                domain.append((key, "=", value))
        for key in ("product_id", "batch_id", "formula_id", "source_id"):
            value = arg_int(key, source=args)
            if value:
                domain.append((key, "=", value))
        q = (args.get("q") or "").strip()
        if q:
            domain += ["|", "|", "|", ("fact_no", "ilike", q), ("field_code", "ilike", q), ("raw_text", "ilike", q), ("entity_key", "ilike", q)]
        page, limit, offset = paging(50)
        total = Fact.search_count(domain)
        rows = Fact.search(domain, order="id desc", limit=limit, offset=offset)
        return {"total": total, "page": page, "page_size": limit, "items": [ser_fact(r) for r in rows]}

    @http.route(API + "/facts", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def fact_create(self, **kw):
        payload = body()
        missing = [k for k in ("entity_type", "entity_key", "field_code") if not payload.get(k)]
        if missing:
            raise UserError("缺少必填项：%s" % ", ".join(missing))
        Field = request.env["qa.doc.field"]
        field = Field.search([("code", "=", payload["field_code"]), ("active", "=", True)], limit=1)
        if not field:
            raise UserError("字段编码 %s 未在字段注册表中登记。" % payload["field_code"])
        vals = {
            "entity_type": payload["entity_type"],
            "entity_key": payload["entity_key"],
            "field_code": payload["field_code"],
            "variant": payload.get("variant") or "none",
            "unit": payload.get("unit") or field.unit or False,
            "raw_text": payload.get("raw_text") or False,
            "note": payload.get("note") or False,
            "null_reason": payload.get("null_reason") or "none",
            "state": payload.get("state") or "pending",
            "source_fact_no": payload.get("source_fact_no") or False,
        }
        if vals["state"] == "confirmed":
            vals["confirmed_by"] = request.env.uid
            vals["confirmed_at"] = fields.Datetime.now()
        if field.data_type in ("number", "integer"):
            if payload.get("value_num") in (None, ""):
                if vals["null_reason"] == "none":
                    raise UserError("数值型字段必须填数值，或选择缺失原因。")
            else:
                vals["value_num"] = float(payload["value_num"])
        else:
            vals["value_text"] = payload.get("value_text") or ""
        for key in ("product_id", "batch_id", "formula_id", "source_id"):
            if payload.get(key):
                vals[key] = int(payload[key])
        fact = request.env["qa.doc.fact"].create(vals)
        return ser_fact(fact)

    @http.route(API + "/facts/<int:fact_id>/void", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def fact_void(self, fact_id, **kw):
        fact = request.env["qa.doc.fact"].browse(fact_id).exists()
        if not fact:
            raise UserError("事实不存在或已删除。")
        fact.write({"state": "void", "note": body().get("reason") or fact.note})
        return ser_fact(fact)

    @http.route(API + "/banlists", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def banlists(self, **kw):
        Line = request.env["qa.doc.banlist.line"]
        rows = request.env["qa.doc.banlist"].search([("active", "=", True)], order="list_code, version_label desc")
        return {
            "total": len(rows),
            "items": [
                {
                    "id": r.id,
                    "name": s(r.name),
                    "list_code": s(r.list_code),
                    "version_label": s(r.version_label),
                    "effective_from": d(r.effective_from),
                    "file_sha256": s(r.file_sha256),
                    "state": r.state,
                    "state_label": selection(r, "state"),
                    "line_count": r.line_count,
                    "name_count": Line.search_count([("banlist_id", "=", r.id), ("name_cn", "!=", False)]),
                    "cas_count": Line.search_count([("banlist_id", "=", r.id), ("cas_no", "!=", False)]),
                    "source": m2o(r.source_id),
                    "note": s(r.note),
                }
                for r in rows
            ],
        }

    @http.route(API + "/banlists/import", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def banlist_import(self, **kw):
        """导入一份新的禁用清单版本（xlsx）：登记素材 + 建版本 + 逐行入库。

        表头按关键词认：CAS / 中文 / 英文 / 说明（没有 CAS 就只按名称匹配）。
        """
        from openpyxl import load_workbook

        form = request.httprequest.form
        name = (form.get("name") or "").strip()
        list_code = (form.get("list_code") or "").strip().upper()
        version = (form.get("version_label") or "").strip()
        eff = (form.get("effective_from") or "").strip() or False
        if not (name and list_code and version):
            raise UserError("清单名称、清单代码（如 CN / EU）、版本 都要填。")
        path, file_name = self._save_upload(exts=(".xlsx", ".xlsm"))
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
            sha = hashlib.sha256(raw).hexdigest()
            wb = load_workbook(path, read_only=True, data_only=True)
            ws = wb[wb.sheetnames[0]]
            header_row, cols = None, {}
            for idx, row in enumerate(ws.iter_rows(min_row=1, max_row=10, values_only=True), start=1):
                heads = [str(c or "").strip().lower() for c in row]
                if any("cas" in h for h in heads):
                    header_row = idx
                    for pos, head in enumerate(heads):
                        if "cas" in head:
                            cols["cas"] = pos
                        elif "中文" in head:
                            cols["cn"] = pos
                        elif "英文" in head:
                            cols["en"] = pos
                        elif "说明" in head or "原因" in head or "备注" in head:
                            cols["note"] = pos
                    break
            if not header_row:
                raise UserError("这份表里找不到带「CAS」的表头行，认不出列。")
            lines, seen = [], set()
            for idx, row in enumerate(ws.iter_rows(min_row=header_row + 1, values_only=True), start=header_row + 1):
                cas_raw = str(row[cols["cas"]] or "").strip() if "cas" in cols else ""
                cn = str(row[cols["cn"]] or "").strip() if "cn" in cols else ""
                en = str(row[cols["en"]] or "").strip() if "en" in cols else ""
                note = str(row[cols["note"]] or "").strip() if "note" in cols else ""
                cas = request.env["qa.doc.banlist"].normalize_cas(cas_raw) or ""
                if not cas and not cn:
                    continue
                key = (cas, cn)
                if key in seen:
                    continue
                seen.add(key)
                lines.append({
                    "seq": len(lines) + 1, "cas_no": cas or False, "cas_raw": cas_raw or False,
                    "name_cn": cn or False, "name_en": en or False,
                    "reason": note or False,
                    "match_type": "both" if (cas and cn) else ("cas" if cas else "name"),
                    "source_row": idx,
                })
            if not lines:
                raise UserError("这份表里没读到有效条目（CAS 或中文名至少要有一列有内容）。")
            Source = request.env["qa.doc.source"]
            att = request.env["ir.attachment"].create({
                "name": file_name, "raw": raw,
                "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            })
            source = Source.create({
                "name": "%s（%s）" % (name, version), "kind": "xlsx_banlist",
                "attachment_id": att.id, "file_name": file_name,
                "file_sha256": sha, "file_size": len(raw),
                "version_label": version, "provider": "资料部",
            })
            Banlist = request.env["qa.doc.banlist"]
            existing = Banlist.search([("list_code", "=", list_code), ("version_label", "=", version)], limit=1)
            if existing:
                raise UserError("「%s / %s」这个版本已经导过了，别再导一遍。" % (list_code, version))
            rec = Banlist.create({
                "name": name, "list_code": list_code, "version_label": version,
                "effective_from": eff or False, "source_id": source.id,
                "note": "由「导入清单版本」上传",
            })
            rec.env["qa.doc.banlist.line"].create([dict(line, banlist_id=rec.id) for line in lines])
            return {"banlist": {
                "id": rec.id, "name": rec.name, "list_code": rec.list_code,
                "version_label": rec.version_label, "lines": len(lines),
                "effective_from": str(rec.effective_from or ""),
            }}
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    @http.route(API + "/banlists/<int:banlist_id>/lines", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def banlist_lines(self, banlist_id, **kw):
        Line = request.env["qa.doc.banlist.line"]
        args = request.httprequest.args
        domain = [("banlist_id", "=", banlist_id)]
        q = (args.get("q") or "").strip()
        if q:
            domain += ["|", "|", ("cas_no", "ilike", q), ("name_cn", "ilike", q), ("name_en", "ilike", q)]
        if args.get("match_type"):
            domain.append(("match_type", "=", args["match_type"]))
        if args.get("has_name") in ("1", "true", "True"):
            domain.append(("name_cn", "!=", False))
        page, limit, offset = paging(50)
        total = Line.search_count(domain)
        rows = Line.search(domain, order="seq", limit=limit, offset=offset)
        return {
            "total": total,
            "page": page,
            "page_size": limit,
            "items": [
                {
                    "id": r.id,
                    "seq": r.seq,
                    "cas_no": s(r.cas_no),
                    "cas_raw": s(r.cas_raw),
                    "name_cn": s(r.name_cn),
                    "name_en": s(r.name_en),
                    "reason": s(r.reason),
                    "match_type": s(r.match_type),
                    "source_row": s(r.source_row),
                }
                for r in rows
            ],
        }

    def _banlist_index(self):
        """把启用清单的全部条目建成 CAS / 中文名 / 英文名 三个索引，供成分逐个比对。"""
        Line = request.env["qa.doc.banlist.line"]
        rows = Line.search([("active", "=", True), ("banlist_id.state", "=", "active")])
        cas_index, cn_index, en_index, versions = {}, {}, {}, {}
        for r in rows:
            list_code = s(r.banlist_id.list_code)
            item = {
                "line_id": r.id,
                "list_code": list_code,
                "version_label": s(r.banlist_id.version_label),
                "seq": r.seq,
                "cas_no": s(r.cas_no),
                "cas_raw": s(r.cas_raw),
                "name_cn": s(r.name_cn),
                "name_en": s(r.name_en),
                "reason": s(r.reason),
            }
            if list_code and list_code not in versions:
                versions[list_code] = {
                    "list_code": list_code,
                    "version_label": item["version_label"],
                    "line_count": r.banlist_id.line_count,
                }
            if item["cas_no"]:
                cas_index.setdefault(item["cas_no"].strip(), []).append(item)
            if item["name_cn"]:
                cn_index.setdefault(item["name_cn"].strip(), []).append(item)
            if item["name_en"]:
                en_index.setdefault(item["name_en"].strip().lower(), []).append(item)
        return {"cas": cas_index, "cn": cn_index, "en": en_index, "versions": versions}

    @staticmethod
    def _match_ingredient(ing, index):
        """按 CAS → 中文名 → 英文名 精确比对，返回按清单行去重后的命中条目。"""
        found = {}
        cas = (ing.cas_no or "").strip()
        if cas:
            for item in index["cas"].get(cas, []):
                found[item["line_id"]] = dict(item, match_by="cas")
        name_cn = (ing.material_name_cn or "").strip()
        if name_cn:
            for item in index["cn"].get(name_cn, []):
                found.setdefault(item["line_id"], dict(item, match_by="name_cn"))
        name_en = (ing.material_name_en or "").strip().lower()
        if name_en:
            for item in index["en"].get(name_en, []):
                found.setdefault(item["line_id"], dict(item, match_by="name_en"))
        return list(found.values())

    @staticmethod
    def _verdict(hit_count, total_count):
        if not total_count:
            return "empty", "无成分"
        if hit_count:
            return "fail", "命中禁用物质"
        return "pass", "未见命中"

    @http.route(API + "/formulas", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def formulas(self, **kw):
        index = self._banlist_index()
        rows = request.env["qa.doc.formula"].search(
            [("active", "=", True)], order="product_id, variant, version desc"
        )
        items = []
        for f in rows:
            ings = f.ingredient_ids
            hit = sum(1 for i in ings if self._match_ingredient(i, index))
            total = len(ings)
            verdict, verdict_label = self._verdict(hit, total)
            items.append(
                {
                    "id": f.id,
                    "name": s(f.name),
                    "formula_type": f.formula_type,
                    "formula_type_label": selection(f, "formula_type"),
                    "product": m2o(f.product_id),
                    "flavor_code": s(f.flavor_code),
                    "variant": f.variant,
                    "variant_label": selection(f, "variant"),
                    "version": s(f.version),
                    "dosage_rate": f.dosage_rate,
                    "state": f.state,
                    "state_label": selection(f, "state"),
                    "effective_from": d(f.effective_from),
                    "line_count": total,
                    "cas_count": sum(1 for i in ings if (i.cas_no or "").strip()),
                    "hit_count": hit,
                    "verdict": verdict,
                    "verdict_label": verdict_label,
                }
            )
        return {
            "total": len(items),
            "items": items,
            "banlists": list(index["versions"].values()),
        }

    @http.route(API + "/formulas/<int:formula_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def formula_detail(self, formula_id, **kw):
        formula = request.env["qa.doc.formula"].browse(formula_id)
        if not formula.exists():
            return err("配方不存在或无权访问。", "not_found", 404)
        index = self._banlist_index()
        ingredients, hit, cas_missing = [], 0, 0
        for ing in formula.ingredient_ids.sorted(lambda r: (r.seq, r.id)):
            matches = self._match_ingredient(ing, index)
            if matches:
                hit += 1
            if not (ing.cas_no or "").strip():
                cas_missing += 1
            ingredients.append(
                {
                    "id": ing.id,
                    "seq": ing.seq,
                    "material_name_cn": s(ing.material_name_cn),
                    "material_name_en": s(ing.material_name_en),
                    "cas_no": s(ing.cas_no),
                    "cas_raw": s(ing.cas_raw),
                    "pct_flavor": ing.pct_flavor,
                    "pct_finished": ing.pct_finished,
                    "kind": ing.kind,
                    "kind_label": selection(ing, "kind"),
                    "status": "hit" if matches else "clear",
                    "status_label": "命中" if matches else "未见命中",
                    "matches": matches,
                }
            )
        total = len(ingredients)
        verdict, verdict_label = self._verdict(hit, total)
        return {
            "id": formula.id,
            "name": s(formula.name),
            "formula_type": formula.formula_type,
            "formula_type_label": selection(formula, "formula_type"),
            "product": m2o(formula.product_id),
            "flavor_code": s(formula.flavor_code),
            "variant": formula.variant,
            "variant_label": selection(formula, "variant"),
            "version": s(formula.version),
            "dosage_rate": formula.dosage_rate,
            "state": formula.state,
            "state_label": selection(formula, "state"),
            "effective_from": d(formula.effective_from),
            "source": m2o(formula.source_id),
            "note": s(formula.note),
            "ingredients": ingredients,
            "summary": {
                "total_count": total,
                "hit_count": hit,
                "clear_count": total - hit,
                "cas_missing": cas_missing,
                "verdict": verdict,
                "verdict_label": verdict_label,
                "compare_mode": "按 CAS 号 / 中文名 / 英文名与启用清单精确比对",
            },
            "banlists": list(index["versions"].values()),
        }

    @staticmethod
    def _ser_artifact(art):
        return {
            "id": art.id,
            "step_code": art.step_code,
            "market": art.market,
            "market_label": selection(art, "market"),
            "file_name": s(art.file_name),
            "file_size": art.file_size,
            "kind": art.kind,
            "kind_label": selection(art, "kind"),
            "path": s(art.path),
            "file_sha256": s(art.file_sha256),
            "generated_at": dt(art.generated_at),
        }

    def _ser_work(self, work, with_steps=False):
        steps = work.step_ids.sorted(lambda r: (r.seq, r.id))
        arts = work.artifact_ids
        by_step = {}
        for art in arts:
            by_step.setdefault(art.step_code, []).append(self._ser_artifact(art))
        payload = {
            "id": work.id,
            "name": s(work.name),
            "state": work.state,
            "state_label": selection(work, "state"),
            "batch": m2o(work.batch_id.sudo() if work.batch_id else None),
            "product": m2o(work.product_id),
            "lot_no": s(work.lot_no),
            "prod_date": d(work.prod_date),
            "customer": m2o(work.customer_id),
            "trade_name": s(work.trade_name),
            "flavor_name": s(work.flavor_name),
            "flavor_code": s(work.flavor_code),
            "particle_size": s(work.particle_size),
            "unit_weight": s(work.unit_weight),
            "formula_customer": m2o(work.formula_customer_id),
            "formula_customs": m2o(work.formula_customs_id),
            "msds_date": d(work.msds_date),
            "msds_maker": s(work.msds_maker),
            "base": {
                "customer": bool(request.env["qa.doc.base"].find_for(work, "customer").line_ids),
                "customs": bool(request.env["qa.doc.base"].find_for(work, "customs").line_ids),
            },
            "formulas": {
                "customer": self._ser_formula_brief(work.formula_customer_id),
                "customs": self._ser_formula_brief(work.formula_customs_id),
            },
            "operator": m2o(work.operator_id),
            "note": s(work.note),
            "step_done_count": work.step_done_count,
            "step_total": work.step_total,
            "artifact_count": work.artifact_count,
            "screens": [self._ser_screen(sc) for sc in work.screen_ids.sorted(lambda r: r.market)],
            "pcts": [self._ser_pct(p) for p in work.pct_ids.sorted(lambda r: r.market)],
            "tds": [self._ser_tds(t) for t in work.tds_ids.sorted(lambda r: r.market)],
            "coa": self._ser_coa(work.coa_ids[:1]) if work.coa_ids else None,
            "msds": [self._ser_msds(m) for m in work.msds_ids.sorted(lambda r: (r.scope, r.lang))],
            "steps": [
                {
                    "id": st.id,
                    "seq": st.seq,
                    "code": st.code,
                    "label": selection(st, "code"),
                    "state": st.state,
                    "state_label": selection(st, "state"),
                    "conclusion": s(st.conclusion),
                    "note": s(st.note),
                    "updated_at": dt(st.updated_at),
                    "artifacts": by_step.get(st.code, []),
                }
                for st in steps
            ],
        }
        if with_steps:
            payload["artifacts"] = [self._ser_artifact(a) for a in arts]
        else:
            payload.pop("steps")
        return payload

    @http.route(API + "/artifacts", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def artifacts(self, **kw):
        """文档台账里的"批次产物"：所有生成的 docx/xlsx，作废单的也留着（标作废）。"""
        Art = request.env["qa.doc.batch.artifact"]
        args = request.httprequest.args
        base = []
        state = (args.get("work_state") or "").strip()
        if state:
            base.append(("work_id.state", "=", state))
        q = (args.get("q") or "").strip()
        if q:
            base += ["|", "|", ("file_name", "ilike", q),
                     ("work_id.name", "ilike", q), ("work_id.lot_no", "ilike", q)]
        domain = list(base)
        step = (args.get("step_code") or "").strip()
        if step:
            domain.append(("step_code", "=", step))
        market = (args.get("market") or "").strip()
        if market:
            domain.append(("market", "=", market))
        page, limit, offset = paging(30)
        total = Art.search_count(domain)
        # 分类计数（不受当前 step/market 筛选影响，方便页签显示条数）
        by_step, by_market = {}, {}
        for row in Art.search(base):
            by_step[row.step_code] = by_step.get(row.step_code, 0) + 1
            key = row.market or "none"
            by_market[key] = by_market.get(key, 0) + 1
        rows = Art.search(domain, order="id desc", limit=limit, offset=offset)
        return {
            "total": total, "page": page, "page_size": limit,
            "by_step": by_step, "by_market": by_market,
            "items": [
                dict(self._ser_artifact(a),
                     work={"id": a.work_id.id, "name": s(a.work_id.name),
                           "state": a.work_id.state,
                           "state_label": selection(a.work_id, "state"),
                           "lot_no": s(a.work_id.lot_no)})
                for a in rows
            ],
        }

    @http.route(API + "/artifacts/<int:art_id>/file", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def artifact_file(self, art_id, **kw):
        """下载产物：优先读磁盘原件，磁盘没了就按所属文档重新生成。"""
        art = request.env["qa.doc.batch.artifact"].browse(art_id).exists()
        if not art:
            raise UserError("这个产物不存在或已删除。")
        data = self._artifact_bytes(art)
        if data is None:
            raise UserError("磁盘上的文件不在了，请在对应的步骤重新生成一次。")
        return {
            "file_name": art.file_name, "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_base64": base64.b64encode(data).decode("ascii"),
        }

    @http.route(API + "/artifacts/<int:art_id>/pdf", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def artifact_pdf(self, art_id, **kw):
        """docx/xlsx → PDF（LibreOffice 无头转换，按 sha256 缓存），网页里 1:1 看版式。"""
        import pathlib
        import shutil
        import subprocess
        import tempfile

        art = request.env["qa.doc.batch.artifact"].browse(art_id).exists()
        if not art:
            raise UserError("这个产物不存在或已删除。")
        data = self._artifact_bytes(art)
        if data is None:
            raise UserError("磁盘上的文件不在了，请在对应的步骤重新生成一次。")
        sha = hashlib.sha256(data).hexdigest()
        cache_dir = os.path.join(odoo_config["data_dir"], "qa_docs", "pdf_cache")
        os.makedirs(cache_dir, exist_ok=True)
        cached = os.path.join(cache_dir, sha + ".pdf")
        if os.path.exists(cached):
            with open(cached, "rb") as fh:
                pdf = fh.read()
            return {"file_name": os.path.splitext(art.file_name)[0] + ".pdf",
                    "size": len(pdf), "content_base64": base64.b64encode(pdf).decode("ascii"),
                    "cached": True}
        soffice = self._soffice_path()
        if not soffice:
            raise UserError("服务器没装 LibreOffice，暂时只能下载后用 Word 看（装好后可在系统参数 qa_docs.soffice_path 指定路径）。")
        pdf = self._to_pdf(data, art.file_name)
        with open(cached, "wb") as fh:
            fh.write(pdf)
        return {"file_name": os.path.splitext(art.file_name)[0] + ".pdf",
                "size": len(pdf), "content_base64": base64.b64encode(pdf).decode("ascii"),
                "cached": False}

    @http.route(API + "/artifacts/<int:art_id>/preview", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def artifact_preview(self, art_id, **kw):
        """网页里看一眼：docx 抽段落与表格，xlsx 抽前几行。"""
        art = request.env["qa.doc.batch.artifact"].browse(art_id).exists()
        if not art:
            raise UserError("这个产物不存在或已删除。")
        data = self._artifact_bytes(art)
        if data is None:
            raise UserError("磁盘上的文件不在了，请在对应的步骤重新生成一次。")
        name = (art.file_name or "").lower()
        payload = {"file_name": art.file_name, "kind": "other", "blocks": []}
        try:
            if name.endswith(".docx"):
                from docx import Document as DocxDocument

                doc = DocxDocument(io.BytesIO(data))
                blocks = []
                for para in doc.paragraphs:
                    text = (para.text or "").strip()
                    if text:
                        blocks.append({"type": "p", "text": text})
                for table in doc.tables:
                    rows = []
                    for row in table.rows[:40]:
                        cells = [(c.text or "").strip() for c in row.cells]
                        rows.append(cells)
                    blocks.append({"type": "table", "rows": rows})
                # 页眉页脚单独抽出来（docx-preview 只渲染正文，页眉里的编码要单独给前端）
                header_lines, footer_lines = [], []
                for para in doc.sections[0].header.paragraphs:
                    text = (para.text or "").strip()
                    if text:
                        header_lines.append(text)
                for table in doc.sections[0].header.tables:
                    for row in table.rows:
                        joined = " ".join((c.text or "").strip() for c in row.cells).strip()
                        if joined:
                            header_lines.append(joined)
                try:
                    for para in doc.sections[0].footer.paragraphs:
                        text = (para.text or "").strip()
                        if text:
                            footer_lines.append(text)
                except Exception:  # noqa: BLE001
                    pass
                payload = {"file_name": art.file_name, "kind": "docx", "blocks": blocks,
                           "header": header_lines, "footer": footer_lines}
            elif name.endswith(".xlsx"):
                from openpyxl import load_workbook

                wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
                sheets = []
                for ws in wb.worksheets:
                    rows = []
                    for row in ws.iter_rows(max_row=60, values_only=True):
                        rows.append(["" if c is None else str(c) for c in row])
                    sheets.append({"name": ws.title, "rows": rows})
                payload = {"file_name": art.file_name, "kind": "xlsx", "sheets": sheets}
        except Exception as exc:  # noqa: BLE001
            payload = {"file_name": art.file_name, "kind": "other", "blocks": [],
                       "note": "解析失败：%s" % str(exc)[:120]}
        return payload
