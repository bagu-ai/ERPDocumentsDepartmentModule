# -*- coding: utf-8 -*-
"""原生视图用的向导：成分表导入、CoA 两张记录表上传。"""
import base64
import os
import tempfile

from odoo import fields, models
from odoo.exceptions import UserError


class FormulaImportWizard(models.TransientModel):
    _name = "qa.doc.formula.import.wizard"
    _description = "导入成分表"

    work_id = fields.Many2one("qa.doc.batch", required=True, ondelete="cascade")
    xls_file = fields.Binary(string="成分表（xlsx）", required=True)
    xls_filename = fields.Char()
    lot_no = fields.Char(string="批号")
    production_date = fields.Date(string="生产日期")
    product_raw = fields.Char(string="产品（可选，表里认不出时手填）")
    code = fields.Char(string="香精编号（可选）")

    def action_import(self):
        self.ensure_one()
        if not self.xls_file:
            raise UserError("先选一份成分表。")
        suffix = os.path.splitext(self.xls_filename or "")[1] or ".xlsx"
        fd, path = tempfile.mkstemp(suffix=suffix)
        os.close(fd)
        try:
            with open(path, "wb") as fh:
                fh.write(base64.b64decode(self.xls_file))
            self.work_id.import_formula_sheet(
                path, apply=True, file_name=self.xls_filename,
                lot_no=self.lot_no or None,
                production_date=str(self.production_date) if self.production_date else None,
                force_product=self.product_raw or None,
                force_code=self.code or None,
            )
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        return {"type": "ir.actions.act_window_close"}


class CoaWizard(models.TransientModel):
    _name = "qa.doc.coa.wizard"
    _description = "从两张记录表出 CoA"

    work_id = fields.Many2one("qa.doc.batch", required=True, ondelete="cascade")
    lab_file = fields.Binary(string="图一：胶囊检测记录表", required=True)
    lab_filename = fields.Char()
    ident_file = fields.Binary(string="图二：标识管理记录表", required=True)
    ident_filename = fields.Char()
    issue_date = fields.Char(string="签发日期（可空，默认今天）")

    def action_run(self):
        self.ensure_one()
        self.work_id._require_route_step("coa")
        if not (self.lab_file and self.ident_file):
            raise UserError("两张记录表都要上传。")
        tmpdir = tempfile.mkdtemp(prefix="qa_doc_coa_")
        paths = []
        try:
            lab_path = os.path.join(tmpdir, "lab" + (os.path.splitext(self.lab_filename or "")[1] or ".jpg"))
            ident_path = os.path.join(tmpdir, "ident" + (os.path.splitext(self.ident_filename or "")[1] or ".jpg"))
            for path, data in ((lab_path, self.lab_file), (ident_path, self.ident_file)):
                with open(path, "wb") as fh:
                    fh.write(base64.b64decode(data))
                paths.append(path)
            self.env["qa.doc.coa"].run_for_work(
                self.work_id, lab_path, ident_path,
                issue=self.issue_date or None,
                lab_name=self.lab_filename, ident_name=self.ident_filename,
            )
        finally:
            for path in paths:
                try:
                    os.remove(path)
                except OSError:
                    pass
        return {"type": "ir.actions.act_window_close"}
