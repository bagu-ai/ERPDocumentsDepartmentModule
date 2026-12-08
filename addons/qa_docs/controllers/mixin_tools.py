# -*- coding: utf-8 -*-
"""共用能力：附件字节、LibreOffice 路径、转 PDF。"""
import os
import tempfile

from odoo.exceptions import UserError
from odoo.http import request
from odoo.tools import config as odoo_config


class ToolsMixin:
    @staticmethod
    def _artifact_bytes(art):
        path = art.path or ""
        if path and os.path.exists(path):
            with open(path, "rb") as fh:
                return fh.read()
        return None

    @staticmethod
    def _soffice_path():
        param = request.env["ir.config_parameter"].sudo().search(
            [("key", "=", "qa_docs.soffice_path")], limit=1)
        path = param.value if param else None
        if path and os.path.exists(path):
            return path
        for guess in (
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
            r"D:\LibreOffice\program\soffice.exe",
        ):
            if os.path.exists(guess):
                return guess
        return None

    def _to_pdf(self, data, file_name, prefix="qa_docs_pdf"):
        """任意 office/html 字节 -> PDF 字节（LibreOffice 无头转换；UCRT 补 PATH）。"""
        import pathlib
        import shutil
        import subprocess
        import tempfile

        soffice = self._soffice_path()
        if not soffice:
            raise UserError("服务器没装 LibreOffice，无法转 PDF。")
        suffix = os.path.splitext(file_name or "")[1] or ".docx"
        tmpdir = tempfile.mkdtemp(prefix=prefix)
        try:
            src_path = os.path.join(tmpdir, "src" + suffix)
            with open(src_path, "wb") as fh:
                fh.write(data)
            profile = os.path.join(odoo_config["data_dir"], "qa_docs", "lo_profile")
            os.makedirs(profile, exist_ok=True)
            env = dict(os.environ)
            ucrt = r"D:\odoo20\lo_ucrt"
            if os.path.isdir(ucrt):
                env["PATH"] = ucrt + os.pathsep + env.get("PATH", "")
            cmd = [soffice, "--headless", "--norestore", "--nofirststartwizard",
                   "-env:UserInstallation=" + pathlib.Path(profile).as_uri(),
                   "--convert-to", "pdf", "--outdir", tmpdir, src_path]
            proc = subprocess.run(cmd, capture_output=True, timeout=240, env=env)
            out_pdf = os.path.join(tmpdir, "src.pdf")
            if not os.path.exists(out_pdf):
                raise UserError("转 PDF 失败：%s" % (proc.stderr or b"")[:200].decode("utf-8", "ignore"))
            with open(out_pdf, "rb") as fh:
                return fh.read()
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
