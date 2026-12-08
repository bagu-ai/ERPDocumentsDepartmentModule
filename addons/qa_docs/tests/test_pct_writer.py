import io

import odoo.tools
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

from odoo.addons.qa_docs.services.docx_writer import naming, pct


def _tpl_path(market):
    """qa_docs/static/docx/pct_<market>.docx（pct.py 在 services/docx_writer/ 下）。"""
    import os

    module_dir = os.path.dirname(
        os.path.dirname(os.path.dirname(os.path.abspath(pct.__file__)))
    )
    return os.path.join(module_dir, "static", "docx", "pct_%s.docx" % market)


class PctFileCleanup(TransactionCase):
    """测试事务会回滚，但写到 data_dir 的 docx 不会——只删本次新写出来的那几份。

    先记下开工前目录里已有哪些文件，跑完只删「原来没有的」：测试库上如果还有
    真实批次的产物，不能被测试顺手删掉。
    """

    def setUp(self):
        super().setUp()
        import os

        self._pct_dir = os.path.join(
            odoo.tools.config["data_dir"], "qa_docs", "pct"
        )
        self._pct_before = self._pct_existing()

    def tearDown(self):
        import os

        try:
            for path in self._pct_existing() - self._pct_before:
                try:
                    os.remove(path)
                except OSError:
                    pass
        finally:
            super().tearDown()

    def _pct_existing(self):
        import os

        if not os.path.isdir(self._pct_dir):
            return set()
        return {
            os.path.join(self._pct_dir, name)
            for name in os.listdir(self._pct_dir)
            if name.lower().endswith(".docx")
        }


class TestPctWriter(PctFileCleanup):
    """PCT 写入器（services/docx_writer/pct.py）：口径照成分合规工作台。"""

    def test_flavor_text_no_space_before_xiang(self):
        # 工作台印「Apple香」，库里人手填的「Apple 香」打印前收一下
        self.assertEqual(pct.flavor_text("Apple 香"), "Apple香")
        self.assertEqual(pct.flavor_text("Cherry  香 "), "Cherry香")
        self.assertEqual(pct.flavor_text("Apple香"), "Apple香")
        self.assertEqual(pct.flavor_text(""), "")

    def test_en_name_casing(self):
        self.assertEqual(naming.en_name("EUGENOL"), "Eugenol")
        self.assertEqual(naming.en_name("cis-3-Hexenol"), "Cis-3-Hexenol")
        self.assertEqual(naming.en_name("2,5-DIMETHYLPYRAZINE"), "2,5-Dimethylpyrazine")
        self.assertEqual(naming.en_name("L-MENTHOL"), "L-Menthol")
        # 纯中文不动
        self.assertEqual(naming.en_name("叶醇"), "叶醇")
        # 小词（to / of / and / with / the …）不首字母大写，第一个词例外
        self.assertEqual(naming.en_name("OIL OF LEMON"), "Oil of Lemon")
        self.assertEqual(naming.en_name("LEMON OIL, EXPRESSED"), "Lemon Oil, Expressed")
        self.assertEqual(naming.en_name("aroma capsule with vitamin e"),
                         "Aroma Capsule with Vitamin E")
        self.assertEqual(naming.en_name("oil-of-lemon"), "Oil-of-Lemon")
        self.assertEqual(naming.en_name("to lemon"), "To Lemon")

    def test_file_stem_and_header(self):
        stem = naming.file_stem("PCT", "HU-72164-2", "20261020", "004", "客户")
        self.assertEqual(stem, "PCT-HU-72164-2-20261020-004-KH")
        stem = naming.file_stem("PCT", "HU-72164-2", "20261020", "004", "海关")
        self.assertEqual(stem, "PCT-HU-72164-2-20261020-004-HG-报关资料")
        self.assertEqual(
            naming.header_text("PCT", "HU-72164-2", "20261020", "004", "海关"),
            "编码：PCT-HU-72164-2-20261020-004-HG",
        )
        self.assertEqual(naming.day8("2026-10-20"), "20261020")
        self.assertEqual(naming.batch_of("201026-004"), "004")

    def test_describe_bundled_template(self):
        info = pct.describe(_tpl_path("customer"))
        self.assertGreaterEqual(info["base_rows"], 1)
        self.assertAlmostEqual(info["base_total"], 10.0, places=2)
        self.assertGreater(info["tpl_flavor_rows"], 0)
        self.assertEqual(info["code"], "HU-72165-2")

    def test_render_fills_and_stamps(self):
        items = [
            pct.FormRow("2-甲基丁酸乙酯", "Ethyl 2-Methylbutyrate", 0.396, "7452-79-1"),
            pct.FormRow("叶醇", "cis-3-Hexenol", 0.135, "928-96-1"),
            pct.FormRow("L-薄荷醇", "L-Menthol", 15.552, "2216-51-5"),
            pct.FormRow("辛癸酸甘油酯", "Caprylic/Capric Triglyceride", 73.917, "73398-61-5"),
        ]
        ident = {"product": "SS-102203-4", "flavor": "Apple 香", "diameter": "3.50mm",
                 "weight": "21.00±1.50mg"}
        header = naming.header_text("PCT", "HU-72164-2", "20261020", "004", "客户")
        data, result = pct.render(_tpl_path("customer"), items, ident=ident, header=header)

        self.assertTrue(data.startswith(b"PK"), "产出不是 docx（zip）文件")
        self.assertAlmostEqual(result.base_total, 10.0, places=2)
        self.assertAlmostEqual(result.flavor_total, 90.0, places=2)
        self.assertAlmostEqual(result.grand_total, 100.0, places=2)
        self.assertEqual(result.rows, 4)
        self.assertEqual(result.warnings, [])
        self.assertEqual(result.product, "SS-102203-4")

        from docx import Document

        doc = Document(io.BytesIO(data))
        self.assertEqual(cells_label(doc, "商品名或俗名"), "SS-102203-4")
        self.assertEqual(cells_label(doc, "香型"), "Apple 香")
        self.assertEqual(cells_label(doc, "粒径"), "3.50mm")
        self.assertEqual(cells_label(doc, "单粒重"), "21.00±1.50mg")
        header_text = doc.sections[0].header.paragraphs[-1].text
        self.assertEqual(header_text, "编码：PCT-HU-72164-2-20261020-004-KH")
        # 成分表：模板原有「标题行 + 表头 + 基础料 n 行」不动，香精那 22 行换成这 4 行
        table = doc.tables[1]
        tpl_info = pct.describe(_tpl_path("customer"))
        self.assertEqual(
            len(table.rows), tpl_info["rows_total"] - tpl_info["tpl_flavor_rows"] + 4
        )
        self.assertEqual(table.rows[-1].cells[0].text.strip(), "辛癸酸甘油酯")
        self.assertEqual(table.rows[-1].cells[1].text.strip(), "Caprylic/Capric Triglyceride")
        self.assertEqual(table.rows[-1].cells[2].text.strip(), "73.917")

    def test_total_out_of_range_warns(self):
        items = [pct.FormRow("叶醇", "cis-3-Hexenol", 50.0, "928-96-1")]
        _data, result = pct.render(_tpl_path("customs"), items,
                                   ident={"product": "SS-1", "flavor": "X 香",
                                          "diameter": "3.00mm", "weight": "13.50±1.50"})
        self.assertEqual(len(result.warnings), 2)      # 香精 ≠90、合计 ≠100
        self.assertTrue(any("香精成分合计" in w for w in result.warnings))
        self.assertTrue(any("合计" in w for w in result.warnings))


def cells_label(doc, label):
    """「标签 | 值」格子的值（测试里自己实现，不依赖被测模块的私有函数）。"""
    for table in doc.tables:
        for row in table.rows:
            values = [c.text.strip() for c in row.cells]
            for i, text in enumerate(values):
                if label in text and i + 1 < len(values) and values[i + 1] and values[i + 1] != text:
                    return values[i + 1].split("\n")[0].strip()
    return ""


class TestPctRender(PctFileCleanup):
    """第②步跑一遍：配方 → 两份 docx → 附件 + 产物登记 + 步骤结论。"""

    def setUp(self):
        super().setUp()
        self.product = self.env["product.product"].create(
            {"name": "PCT 测试产品", "default_code": "HU-99001-1"}
        )
        self.batch = self.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": self.product.id,
                "lot_no": "201026-007",
                "production_date": "2026-10-20",
                "state": "running",
            }
        )
        self.work = self.env["qa.doc.batch"].create(
            {
                "batch_id": self.batch.id,
                "flavor_name": "Apple 香",
                "flavor_code": "SS-99001-1",
                "particle_size": "3.50mm",
                "unit_weight": "21.00±1.50mg",
            }
        )
        self.formula = self.env["qa.doc.formula"].create(
            {
                "name": "PCT 测试配方（客户版）",
                "product_id": self.product.id,
                "flavor_code": "SS-99001-1",
                "variant": "customer",
                "version": "v1",
                "dosage_rate": 0.9,
                "state": "approved",
            }
        )
        self.env["qa.doc.ingredient"].create(
            [
                {"formula_id": self.formula.id, "seq": 1, "material_name_cn": "叶醇",
                 "material_name_en": "cis-3-Hexenol", "cas_no": "928-96-1",
                 "pct_flavor": 0.15, "pct_finished": 0.135},
                {"formula_id": self.formula.id, "seq": 2, "material_name_cn": "L-薄荷醇",
                 "material_name_en": "L-MENTHOL", "cas_no": "2216-51-5",
                 "pct_flavor": 17.28, "pct_finished": 15.552},
                {"formula_id": self.formula.id, "seq": 3, "material_name_cn": "辛癸酸甘油酯",
                 "material_name_en": "Caprylic/Capric Triglyceride", "cas_no": "73398-61-5",
                 "pct_flavor": 82.57, "pct_finished": 74.313, "kind": "carrier"},
            ]
        )

    def test_run_pct_customer(self):
        rec = self.env["qa.doc.pct"].run_for_work(self.work, "customer")

        self.assertEqual(rec.file_name, "PCT-HU-99001-1-20261020-007-KH.docx")
        self.assertEqual(rec.doc_code, "PCT-HU-99001-1-20261020-007-KH")
        # 表里「商品名或俗名」与文件名/页眉同一串：产品编号（不是香精编号）
        self.assertEqual(rec.product_text, "HU-99001-1")
        # 库里填的是「Apple 香」，印出去是「Apple香」（与工作台一致）
        self.assertEqual(rec.flavor_name, "Apple香")
        self.assertAlmostEqual(rec.base_total, 10.0, places=2)
        self.assertAlmostEqual(rec.flavor_total, 90.0, places=2)
        self.assertAlmostEqual(rec.grand_total, 100.0, places=2)
        self.assertEqual(rec.row_count, 3)
        self.assertFalse(rec.warning_text)
        self.assertEqual(len(rec.line_ids), rec.base_n + 3)
        self.assertEqual(len(rec.line_ids.filtered("is_base")), rec.base_n)
        self.assertTrue(rec.file_sha256)
        self.assertTrue(rec.attachment_id)
        self.assertEqual(rec.attachment_id.res_model, "qa.doc.pct")

        # 产物登记：第②步 × 客户版一条
        art = self.work.artifact_ids.filtered(
            lambda a: a.step_code == "pct" and a.market == "customer"
        )
        self.assertEqual(len(art), 1)
        self.assertEqual(art.file_name, rec.file_name)
        self.assertEqual(art.file_sha256, rec.file_sha256)

        # 步骤结论写了；出了产物就自动「进行中」（20.0.1.36.0：状态跟着产物走，不让人以为没跑）
        step = self.work.step_ids.filtered(lambda s: s.code == "pct")
        self.assertIn("基础料 10%", step.conclusion)
        self.assertIn("香精 90%", step.conclusion)
        self.assertEqual(step.state, "running")

        # 重跑覆盖，不留第二条
        again = self.env["qa.doc.pct"].run_for_work(self.work, "customer")
        self.assertEqual(again.id, rec.id)
        self.assertEqual(
            self.env["qa.doc.pct"].search_count([("work_id", "=", self.work.id)]), 1
        )

    def test_export_bytes_roundtrip(self):
        rec = self.env["qa.doc.pct"].run_for_work(self.work, "customer")
        file_name, data = rec.export_bytes()
        self.assertEqual(file_name, rec.file_name)
        self.assertTrue(data.startswith(b"PK"))

        from docx import Document

        doc = Document(io.BytesIO(data))
        self.assertEqual(doc.sections[0].header.paragraphs[-1].text,
                         "编码：PCT-HU-99001-1-20261020-007-KH")
        self.assertEqual(cells_label(doc, "商品名或俗名"), "HU-99001-1")
        self.assertEqual(cells_label(doc, "香型"), "Apple香")

    def test_missing_ident_blocks(self):
        self.work.unit_weight = False
        self.work.particle_size = "3.80mm"      # 表里没有的粒径，不替人猜单粒重
        with self.assertRaises(UserError):
            self.env["qa.doc.pct"].run_for_work(self.work, "customer")

    def test_missing_formula_blocks(self):
        with self.assertRaises(UserError):
            self.env["qa.doc.pct"].run_for_work(self.work, "customs")
