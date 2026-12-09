import os

from odoo.tests.common import TransactionCase

from odoo.addons.qa_docs.services import coa_ocr
from odoo.addons.qa_docs.services.docx_writer import coa

MODULE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(coa.__file__))))
TEMPLATE = os.path.join(MODULE_DIR, "static", "docx", "coa.docx")


def _token(text, x0, y0, w=90, h=24):
    return {"t": text, "x0": x0, "y0": y0, "x1": x0 + w, "y1": y0 + h,
            "cy": y0 + h / 2.0, "h": h}


def lab_tokens():
    """造一张「胶囊检测记录表」的字块：左列标签+值、右列再一组标签+值。"""
    rows = [
        ("胶囊检测记录表", 40, 10, 220),
        ("名称/编号", 40, 60, 110), ("Apple", 280, 60, 70), ("HU-99011-1", 400, 60, 120),
        ("10粒平均值", 40, 100, 110), ("21.40", 280, 100, 60),
        ("压力值均值", 40, 140, 110), ("17.507", 280, 140, 70),
        ("压力值合格率", 460, 140, 120), ("99.75%", 700, 140, 70),
        ("压力值范围", 40, 180, 110), ("17±5N≥95%", 280, 180, 120),
        ("粒径均值", 40, 220, 100), ("3.542", 280, 220, 60),
        ("粒径合格率", 460, 220, 110), ("97.00%", 700, 220, 70),
        ("粒径范围1", 40, 260, 100), ("3.5±0.1mmz95%", 280, 260, 140),
        ("压陷量", 40, 300, 90), ("1.686", 280, 300, 60),
        ("粒形", 40, 340, 60), ("97.915", 280, 340, 60),
        ("颜色", 40, 380, 60), ("青绿色", 280, 380, 70),
    ]
    return [_token(t, x, y, w) for t, x, y, w in rows]

def ident_tokens():
    rows = [
        ("标识管理记录表", 60, 10, 200),
        ("产品名称", 60, 60, 90), ("Apple", 300, 60, 60),
        ("产品编号", 60, 100, 90), ("HU-99011-1", 300, 100, 110),
        ("生产批次", 60, 140, 90), ("261204-001", 300, 140, 110),
        ("生产日期", 60, 180, 90), ("2026/12/04", 300, 180, 110),
        ("小包装规格", 60, 220, 100), ("5kg", 300, 220, 60),
        ("Shelf Life", 60, 260, 100), ("One Year", 300, 260, 90),
    ]
    return [_token(t, x, y, w) for t, x, y, w in rows]


class TestCoaOcr(TransactionCase):
    """记录表识别（纯字块，不跑 OCR）：标签找值 + 两图合并 + 数值换算。"""

    def test_sheet_kind_and_values(self):
        lab = coa_ocr.read_tokens(lab_tokens())
        self.assertEqual(lab["sheet"], "lab")
        self.assertEqual(lab["raw"]["code"], "HU-99011-1")
        self.assertEqual(lab["raw"]["name"], "Apple")
        self.assertEqual(lab["raw"]["click_avg"], "17.507")
        self.assertEqual(lab["raw"]["diameter_rate"], "97.00%")
        self.assertEqual(lab["raw"]["color"], "青绿色")
        ident = coa_ocr.read_tokens(ident_tokens())
        self.assertEqual(ident["sheet"], "ident")
        self.assertEqual(ident["raw"]["lot"], "261204-001")
        self.assertEqual(ident["raw"]["mfg"], "2026/12/04")
        self.assertEqual(ident["raw"]["shelf_life"], "One Year")

    def test_merge_and_build(self):
        lab = coa_ocr.read_tokens(lab_tokens())
        ident = coa_ocr.read_tokens(ident_tokens())
        trace = {}
        data = coa_ocr.build(lab, ident, flavor="Apple 香", diameter="3.50mm", trace=trace)
        self.assertEqual(data["product_code"], "HU-99011-1")
        self.assertEqual(data["lot"], "261204-001")
        self.assertEqual(data["description"], "Apple Capsule")
        self.assertEqual(data["odor"], "Characteristic to Apple")
        self.assertEqual(data["appearance"], "Light green capsule")
        self.assertEqual(data["break_spec"], "1.22-1.97")
        self.assertEqual(trace["description"], "calc")
        # 规格列合成「3.50±0.10mm,≥95.00」这种一格两用
        vals = coa.normalize(data, TEMPLATE)
        self.assertEqual(vals["diameter_spec"], "3.50±0.10mm,≥95.00")
        self.assertEqual(vals["click_spec"], "17.00±5.00N,≥95.00")
        self.assertEqual(vals["diameter_rate"], "97.00")
        self.assertEqual(vals["shape_result"], "0.98")
        self.assertEqual(vals["break_result"], "1.69")
        self.assertEqual(vals["shelf_life"], "365 Days")
        self.assertEqual(vals["mfg"], "04 Dec, 2026")
        self.assertEqual(vals["exp"], "03 Dec, 2027")
        self.assertEqual(vals["packaging"], "Food grade bag 5.0kg capsules")
        # 署名只留英文名，前缀「Lister」由模板那格自己带着（两家冒号写法还不一样）
        self.assertEqual(vals["lister"], "Guoao,Li")


class TestCoaFill(TransactionCase):
    """填模板：该动的格子动了，其余照模板原样。"""

    def _fill(self):
        doc, vals, missing = coa.fill(
            TEMPLATE,
            {
                "product_code": "HU-99011-1", "lot": "261204-001",
                "description": "Apple Capsule", "appearance": "Light green capsule",
                "odor": "Characteristic to Apple", "diameter_avg": "3.542",
                "diameter_spec": "3.5±0.1mmz95%", "diameter_rate": "97.00%",
                "click_avg": "17.507", "click_spec": "17±5N≥95%", "click_rate": "99.75%",
                "weight_result": "21.40", "shape_result": "97.915", "break_result": "1.686",
                "mfg": "2026/12/04", "shelf_life": "One Year", "packaging": "5kg",
                "issue": "2026/12/04",
            },
        )
        return doc, vals, missing

    def test_header_and_cells(self):
        doc, vals, missing = self._fill()
        self.assertEqual(missing, [])
        texts = [p.text for p in doc.paragraphs]
        self.assertIn("PRODUCT CODE:HU-99011-1", texts)
        self.assertIn("LOT NUMBER: 261204-001", texts)
        self.assertIn("DESCRIPTION: Apple Capsule", texts)
        rows = [[c.text.strip() for c in r.cells] for r in doc.tables[0].rows]
        self.assertEqual(rows[4][2], "3.54")
        self.assertEqual(rows[5], ["Qualified Rate Of Filter Additive Diameter(%)",
                                   "3.50±0.10mm,≥95.00", "97.00"])
        self.assertEqual(rows[6][2], "17.51")
        self.assertEqual(rows[7][2], "99.75")
        self.assertEqual(rows[8][2], "21.40")
        self.assertEqual(rows[9][2], "0.98")
        self.assertEqual(rows[10][2], "1.69")
        self.assertEqual(rows[19][1], "365 Days")
        self.assertEqual(rows[21][1], "04 Dec, 2026")
        self.assertEqual(rows[22][1], "03 Dec, 2027")
        self.assertEqual(rows[23][1], "Food grade bag 5.0kg capsules")
        self.assertEqual(rows[26][1], "04 Dec, 2026")
        self.assertEqual(rows[28][0], "Lister:Guoao,Li")
        self.assertEqual(rows[28][1], "Audit:Chunxue,Li")

    def test_missing_fields_reported(self):
        # 表头有值就不该报它；空着才报
        _doc, _vals, missing = coa.fill(TEMPLATE, {"product_code": "HU-1", "lot": "1"})
        self.assertNotIn("product_code", missing)
        self.assertNotIn("lot", missing)
        _doc2, _vals2, missing2 = coa.fill(TEMPLATE, {})
        self.assertIn("product_code", missing2)
        self.assertIn("lot", missing2)
        self.assertIn("description", missing2)


class TestCoaNeedsBatch(TransactionCase):
    """记录表识别要先有批次（成分表导入过），否则报错指到第①步。"""

    def test_requires_batch(self):
        work = self.env["qa.doc.batch"].create({})
        with self.assertRaises(Exception) as ctx:
            self.env["qa.doc.coa"].run_for_work(work, "/tmp/a.png", "/tmp/b.png")
        self.assertIn("先在①" if False else "成分表", str(ctx.exception))


class TestCoaFillback(TransactionCase):
    """两张记录表认出来的批号 / 生产日期 / 粒径 / 单粒重：回填到作业单与批次。"""

    def test_fill_from_coa(self):
        product = self.env["product.product"].create(
            {"name": "HU-99013-1", "default_code": "HU-99013-1"}
        )
        batch = self.env["qa.batch"].create({
            "batch_type": "capsule", "product_id": product.id,
            "lot_no": "-", "state": "running",
        })
        work = self.env["qa.doc.batch"].create({"batch_id": batch.id})
        self.assertFalse(work.particle_size)
        work._fill_from_coa({
            "lot": "261126-001",
            "mfg": "26 Nov, 2026",
            "diameter_spec": "3.50±0.10mm,≥95.00",
            "weight_spec": "21.00±1.50",
        })
        self.assertEqual(batch.lot_no, "261126-001")
        self.assertEqual(str(batch.production_date), "2026-11-26")
        self.assertEqual(work.particle_size, "3.50mm")
        self.assertEqual(work.unit_weight, "21.00±1.50mg")

    def test_records_win_but_spec_keeps(self):
        """批号/生产日期以记录表为准（覆盖）；粒径/单粒重已有值不覆盖（那是这一批的规格，可手改）。"""
        product = self.env["product.product"].create(
            {"name": "HU-99014-1", "default_code": "HU-99014-1"}
        )
        batch = self.env["qa.batch"].create({
            "batch_type": "capsule", "product_id": product.id,
            "lot_no": "261201-777", "production_date": "2026-12-01", "state": "running",
        })
        work = self.env["qa.doc.batch"].create({
            "batch_id": batch.id, "particle_size": "3.00mm", "unit_weight": "19.00±1.00mg",
        })
        work._fill_from_coa({"lot": "261126-001", "mfg": "26 Nov, 2026",
                             "diameter_spec": "3.50±0.10mm", "weight_spec": "21.00±1.50"})
        self.assertEqual(batch.lot_no, "261126-001")
        self.assertEqual(str(batch.production_date), "2026-11-26")
        self.assertEqual(work.particle_size, "3.00mm")
        self.assertEqual(work.unit_weight, "19.00±1.00mg")
