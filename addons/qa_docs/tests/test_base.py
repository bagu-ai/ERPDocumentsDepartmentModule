import os
import tempfile

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

from odoo.addons.qa_docs.services import base_ocr


def _tok(text, x0, x1, cy, h=12.0, s=0.9):
    return {"t": text, "x0": x0, "x1": x1, "cy": cy, "h": h, "s": s}


class TestBaseOcrTokens(TransactionCase):
    """认字结果 → 行：只认「名字 + 百分比」那一类块（照工作台 src/ocr.py 的口径）。"""

    def test_name_and_pct_in_one_block(self):
        got = base_ocr.parse_tokens([
            _tok("琼脂 6.233%", 10, 90, 100),
            _tok("洁冷胶 3.681%", 10, 90, 120),
            _tok("合计 10.000%", 10, 90, 140),
        ])
        self.assertEqual([r["cn"] for r in got["rows"]], ["琼脂", "洁冷胶"])
        self.assertEqual([r["pct"] for r in got["rows"]], ["6.233", "3.681"])
        self.assertEqual(len(got["totals"]), 1)
        self.assertEqual(got["totals"][0]["pct"], 10.0)

    def test_name_split_into_own_block(self):
        # 名字单独一块：取同一行左边最近的那块（英文名紧挨着时再往左找中文）
        got = base_ocr.parse_tokens([
            _tok("亮蓝", 10, 40, 100),
            _tok("Erioglaucine", 45, 120, 100.5),
            _tok("0.016%", 130, 180, 100.2),
        ])
        self.assertEqual(len(got["rows"]), 1)
        self.assertEqual(got["rows"][0]["cn"], "亮蓝")
        self.assertEqual(got["rows"][0]["pct"], "0.016")

    def test_section_labels_split_markets(self):
        got = base_ocr.parse_tokens([
            _tok("客户版", 10, 60, 90),
            _tok("琼脂 6.233%", 10, 90, 100),
            _tok("海关版", 10, 60, 200),
            _tok("琼脂 6.284%", 10, 90, 210),
        ])
        self.assertEqual([(r["sec"], r["pct"]) for r in got["rows"]],
                         [("客户", "6.233"), ("海关", "6.284")])

    def test_bare_decimals_without_percent(self):
        # 截的是 Excel 那一列（没有 % 号）：整块是小数就认
        got = base_ocr.parse_tokens([
            _tok("琼脂", 10, 40, 100),
            _tok("6.284", 130, 180, 100.2),
            _tok("洁冷胶", 10, 40, 120),
            _tok("3.7", 130, 160, 120.2),
        ])
        self.assertTrue(got["bare"])
        self.assertEqual([r["pct"] for r in got["rows"]], ["6.284", "3.7"])

    def test_headers_are_not_ingredients(self):
        got = base_ocr.parse_tokens([
            _tok("主要成分 浓度% CAS号", 10, 300, 60),
            _tok("序号 100%", 10, 80, 80),
            _tok("琼脂 6.233%", 10, 90, 100),
        ])
        self.assertEqual([r["cn"] for r in got["rows"]], ["琼脂"])


class TestBaseSheetExcel(TransactionCase):
    """Excel 导入：按表头认列，读到「合计」就停。"""

    def _make_xlsx(self):
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.title = "色素组成"
        ws.append(["主要成分", "英文名称", "浓度%", "CAS号"])
        ws.append(["琼脂", "Agar", 6.253, "9002-18-0"])
        ws.append(["洁冷胶", "Gellan Gum", 3.681, "71010-52-1"])
        ws.append(["亮蓝", "Erioglaucine Disodium Salt", 0.012, "3844-45-9"])
        ws.append(["合计", "", 9.946, ""])
        ws.append(["下面这行不该读到", "", 1.0, ""])
        path = os.path.join(tempfile.mkdtemp(), "base.xlsx")
        wb.save(path)
        return path

    def test_parse_base_sheet(self):
        path = self._make_xlsx()
        try:
            rows, note = base_ocr.parse_base_sheet(path)
        finally:
            os.remove(path)
        self.assertEqual([r["cn"] for r in rows], ["琼脂", "洁冷胶", "亮蓝"])
        self.assertEqual([r["pct"] for r in rows], ["6.253", "3.681", "0.012"])
        self.assertEqual(rows[0]["en"], "Agar")
        self.assertEqual(rows[0]["cas"], "9002-18-0")
        self.assertIn("3 行", note)

    def test_parse_bad_sheet(self):
        from openpyxl import Workbook

        wb = Workbook()
        wb.active.append(["随便", "写点", "什么"])
        path = os.path.join(tempfile.mkdtemp(), "bad.xlsx")
        wb.save(path)
        try:
            with self.assertRaises(ValueError):
                base_ocr.parse_base_sheet(path)
        finally:
            os.remove(path)


class TestBaseMaterialModel(TransactionCase):
    """基础料存进作业单，填 PCT 时替掉模板里那几行。"""

    def setUp(self):
        super().setUp()
        self.product = self.env["product.product"].create(
            {"name": "基础料测试产品", "default_code": "HU-99002-1"}
        )
        self.batch = self.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": self.product.id,
                "lot_no": "201026-009",
                "production_date": "2026-10-20",
                "state": "running",
            }
        )
        self.work = self.env["qa.doc.batch"].create(
            {
                "batch_id": self.batch.id,
                "flavor_name": "Apple 香",
                "flavor_code": "SS-99002-1",
                "particle_size": "3.50mm",
                "unit_weight": "21.00±1.50mg",
            }
        )
        self.formula = self.env["qa.doc.formula"].create(
            {
                "name": "基础料测试配方",
                "product_id": self.product.id,
                "flavor_code": "SS-99002-1",
                "variant": "customer",
                "version": "v1",
                "state": "approved",
            }
        )
        self.env["qa.doc.ingredient"].create(
            [
                {"formula_id": self.formula.id, "seq": 1, "material_name_cn": "叶醇",
                 "pct_flavor": 20.0, "pct_finished": 18.0},
                {"formula_id": self.formula.id, "seq": 2, "material_name_cn": "辛癸酸甘油酯",
                 "pct_flavor": 80.0, "pct_finished": 72.0, "kind": "carrier"},
            ]
        )

    def _cleanup_files(self):
        import odoo.tools

        dirname = os.path.join(odoo.tools.config["data_dir"], "qa_docs", "pct")
        name = "PCT-HU-99002-1-20261020-009-KH.docx"
        path = os.path.join(dirname, name)
        if os.path.exists(path):
            os.remove(path)

    def tearDown(self):
        try:
            self._cleanup_files()
        finally:
            super().tearDown()

    def test_template_base_rows(self):
        from odoo.addons.qa_docs.services.docx_writer import pct as pct_service

        module_dir = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(pct_service.__file__)))
        )
        rows = pct_service.template_base_rows(
            os.path.join(module_dir, "static", "docx", "pct_customer.docx")
        )
        self.assertEqual(len(rows), 6)
        self.assertAlmostEqual(sum(float(r["pct"]) for r in rows), 10.0, places=2)

    def test_save_rows_and_use_in_pct(self):
        Base = self.env["qa.doc.base"]
        rec = Base.save_rows(
            self.work, "customer",
            [
                {"cn": "琼脂", "en": "Agar", "pct": 6.0, "cas": "9002-18-0"},
                {"cn": "洁冷胶", "en": "Gellan Gum", "pct": 3.0, "cas": "71010-52-1"},
                {"cn": "亮蓝", "en": "Erioglaucine Disodium Salt", "pct": 0.6, "cas": "3844-45-9"},
                {"cn": "柠檬黄", "en": "Tartrazine", "pct": 0.3, "cas": "1934-21-0"},
            ],
            source="ocr",
            note="认出 4 行：客户版 4 行",
        )
        self.assertEqual(rec.line_count, 4)
        self.assertAlmostEqual(rec.total_ratio, 9.9, places=3)
        self.assertFalse(rec.total_ok)          # 9.9 离 10 差 0.1 → 不算对得上

        pct = self.env["qa.doc.pct"].run_for_work(self.work, "customer")
        self.assertAlmostEqual(pct.base_total, 9.9, places=3)
        self.assertEqual(pct.base_n, 4)
        self.assertEqual(pct.base_text, "作业单填的 4 行")
        self.assertTrue(any("基础料合计" in w for w in (pct.warning_text or "").splitlines()))

        # 清掉 → 那一份回到照模板
        Base.save_rows(self.work, "customer", [])
        self.assertFalse(Base.find_for(self.work, "customer"))
        again = self.env["qa.doc.pct"].run_for_work(self.work, "customer")
        self.assertAlmostEqual(again.base_total, 10.0, places=3)
        self.assertEqual(again.base_n, 6)
        self.assertTrue(again.base_text.startswith("照模板"))

    def test_bad_rows_rejected(self):
        Base = self.env["qa.doc.base"]
        with self.assertRaises(UserError):
            Base.save_rows(self.work, "customer", [{"cn": "琼脂", "pct": "abc"}])
        with self.assertRaises(UserError):
            Base.save_rows(self.work, "nope", [{"cn": "琼脂", "pct": 1}])
        with self.assertRaises(UserError):
            Base.save_rows(self.work, "customer", [{"cn": "琼脂", "pct": 120}])
