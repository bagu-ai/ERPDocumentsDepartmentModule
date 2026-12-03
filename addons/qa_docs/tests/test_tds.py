import os
import tempfile

from docx import Document
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


def _make_coa(code="HU-99010-1", lot="261204-001", desc="Apple Capsule", issue="03 Dec, 2026"):
    """造一份最小的 CoA：编号/批号/描述三行 + 三列质检表 + 签发日。"""
    doc = Document()
    doc.add_paragraph("PRODUCT CODE: " + code)
    doc.add_paragraph("LOT NUMBER: " + lot)
    doc.add_paragraph("DESCRIPTION: " + desc)
    tbl = doc.add_table(rows=4, cols=3)
    for i, text in enumerate(("PROJECT", "SPECIFICATION", "RESULT")):
        tbl.rows[0].cells[i].text = text
    rows = [("Appearance (Visual)", "Light green capsule", "Conforms"),
            ("Odor (Olfactory)", "Characteristic to Apple", "Conforms"),
            ("Average Diameter(mm)", "-", "3.54")]
    for ri, (a, b, c) in enumerate(rows, start=1):
        tbl.rows[ri].cells[0].text = a
        tbl.rows[ri].cells[1].text = b
        tbl.rows[ri].cells[2].text = c
    day = doc.add_table(rows=1, cols=2)
    day.rows[0].cells[0].text = "Issue Date"
    day.rows[0].cells[1].text = issue
    path = os.path.join(tempfile.mkdtemp(), "coa.docx")
    doc.save(path)
    return path


class TestTds(TransactionCase):
    """第⑤步 TDS：一份 CoA + 这一批的组分 → 客户版/海关版两份。"""

    def setUp(self):
        super().setUp()
        self.product = self.env["product.product"].create(
            {"name": "TDS 测试产品", "default_code": "HU-99010-1"}
        )
        self.batch = self.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": self.product.id,
                "lot_no": "261204-001",
                "production_date": "2026-12-04",
                "state": "running",
            }
        )
        self.work = self.env["qa.doc.batch"].create(
            {
                "batch_id": self.batch.id,
                "flavor_name": "Apple 香",
                "flavor_code": "SS-99010-1",
                "particle_size": "3.50mm",
                "unit_weight": "21.00±1.50mg",
            }
        )
        for variant, rows in (("customer", 6), ("customs", 4)):
            formula = self.env["qa.doc.formula"].create(
                {"name": "TDS %s" % variant, "product_id": self.product.id,
                 "flavor_code": "SS-99010-1", "variant": variant, "version": "v1"}
            )
            self.env["qa.doc.ingredient"].create(
                [
                    {"formula_id": formula.id, "seq": i, "material_name_cn": "成分%d" % i,
                     "material_name_en": "Ingredient %d" % i,
                     "pct_finished": round(90.0 / rows, 3)}
                    for i in range(1, rows + 1)
                ]
            )
        # 基础料：客户 5 行 / 海关 4 行，各 10%
        self.env["qa.doc.base"].save_rows(
            self.work, "customer",
            [{"cn": "琼脂", "en": "Agar", "pct": 6.0}, {"cn": "洁冷胶", "en": "Gellan Gum", "pct": 3.0},
             {"cn": "亮蓝", "en": "Erioglaucine Disodium Salt", "pct": 1.0}],
            source="manual",
        )
        self.env["qa.doc.base"].save_rows(
            self.work, "customs",
            [{"cn": "琼脂", "en": "Agar", "pct": 6.5}, {"cn": "洁冷胶", "en": "Gellan Gum", "pct": 3.5}],
            source="manual",
        )

    def tearDown(self):
        try:
            import odoo.tools

            dirname = os.path.join(odoo.tools.config["data_dir"], "qa_docs", "tds")
            if os.path.isdir(dirname):
                for name in os.listdir(dirname):
                    if name.startswith("TDS-HU-99010-1"):
                        os.remove(os.path.join(dirname, name))
        finally:
            super().tearDown()

    def test_fill_both(self):
        path = _make_coa()
        try:
            result = self.env["qa.doc.tds"].run_for_work(self.work, path, coa_name="coa.docx")
        finally:
            os.remove(path)
        self.assertEqual(result["flavor"], "Apple")
        self.assertEqual(result["product_code"], "HU-99010-1")
        self.assertEqual(result["lot"], "261204-001")
        self.assertEqual(len(result["variants"]), 2)
        by_market = {v["market"]: v for v in result["variants"]}
        # 客户版：基础料 3 行 + 配方 6 行 = 9 行；海关版：2 + 4 = 6 行
        self.assertEqual(by_market["customer"]["ing_rows"], 9)
        self.assertEqual(by_market["customs"]["ing_rows"], 6)
        self.assertEqual(by_market["customer"]["qc_rows"], 3)
        self.assertAlmostEqual(by_market["customer"]["ing_total"], 100.0, places=2)

        recs = self.env["qa.doc.tds"].search([("work_id", "=", self.work.id)])
        self.assertEqual(len(recs), 2)
        cust = recs.filtered(lambda r: r.market == "customer")
        self.assertEqual(cust.lot, "261204-001")
        self.assertEqual(cust.header_date, "Dec 3,2026")
        self.assertTrue(cust.attachment_id)
        art = self.work.artifact_ids.filtered(
            lambda a: a.step_code == "tds" and a.market == "customer"
        )
        self.assertEqual(len(art), 1)
        step = self.work.step_ids.filtered(lambda s: s.code == "tds")
        self.assertIn("质检 3 行", step.conclusion)

        # 重新下载
        file_name, data = cust.export_bytes()
        self.assertTrue(data.startswith(b"PK"))
        self.assertIn("TDS-HU-99010-1", file_name)

    def test_code_mismatch_blocks(self):
        path = _make_coa(code="HU-99999-9")
        try:
            with self.assertRaises(UserError) as ctx:
                self.env["qa.doc.tds"].run_for_work(self.work, path)
        finally:
            os.remove(path)
        self.assertIn("不是同一批货", str(ctx.exception))

    def test_missing_flavor_blocks(self):
        self.work.flavor_name = False
        path = _make_coa()
        try:
            with self.assertRaises(UserError) as ctx:
                self.env["qa.doc.tds"].run_for_work(self.work, path)
        finally:
            os.remove(path)
        self.assertIn("香型", str(ctx.exception))
