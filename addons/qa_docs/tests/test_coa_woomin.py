# -*- coding: utf-8 -*-
"""CoA 版式按客户走：韩国-友民那份 43 行版式 + 只给一张检测记录表也要能出。

两条线一起验：
  · 写入器认「模板上印的标签」而不是「第几行第几格」，所以内置 29 行与友民
    43 行两套版式同一份代码都填得对（含两条粒径、每公斤粒数、逐成分百分比）；
  · 友民那份版式跟着模块走，装/升级时自动挂成 qa.doc.template（coa × 友民），
    只放一张检测记录表时批号/生产日期从作业单与批次上取。
"""

import io
import os
import tempfile
from unittest import mock

import docx
from odoo.tests.common import TransactionCase

from odoo.addons.qa_docs.services import base_ocr, coa_ocr
from odoo.addons.qa_docs.services.docx_writer import coa

MODULE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(coa.__file__))))
BUILTIN = os.path.join(MODULE_DIR, "static", "docx", "coa.docx")
WOOMIN = os.path.join(MODULE_DIR, "static", "docx", "partners", "coa_woomin.docx")

WOOMIN_SHELL = ["Gellan Gum", "Guar Gum", "Methylcellulose"]

WOOMIN_DATA = {
    "product_code": "TB-72370", "lot": "20261130",
    "description": "Wine Grape mint capsule",
    "appearance": "dark purple capsule",
    "odor": "Characteristic to Wine Grape mint",
    "diameter_avg": "3.04",
    "diameter_spec": "3.0±0.1mm≥95%", "diameter_rate": "98.00%",
    "diameter_spec2": "3.0±0.15mm≥99.95%", "diameter_rate2": "99.99%",
    "click_avg": "16.35", "click_spec": "15±5N≥95%", "click_rate": "100.00%",
    "weight_result": "14.25", "shelf_life": "One Year", "packaging": "2kg",
    "mfg": "2026.11.30", "issue": "2026.12.04",
    "lister": "冯善巧", "audit": "李春雪",
    # 成分表（第②步）的顺序就是 COA 上印的顺序：壳层在前、香精在后
    "components": [
        ("Gellan Gum", "48.00"), ("Guar Gum", "26.00"), ("Methylcellulose", "26.00"),
        ("Ethyl Maltol", "2.60"), ("β-Damascone", "1.70"),
        ("Ethyl 2-Methylbutyrate", "3.10"), ("Ethyl Acetoacetate", "0.90"),
        ("Leaf Alcohol", "1.40"), ("Vanillin", "2.50"), ("Benzyl Benzoate", "4.30"),
        ("D,L-Menthol", "14.70"), ("Caprylic Capric Triglyceride", "68.80"),
    ],
    "components_shell": WOOMIN_SHELL,
}

# 香精成分只有 6 个的那份（TB-71997-1 就是 41 行、TB-72370 是 43 行）
WOOMIN_FLAVOR_6 = [
    ("D,L-Menthol", "28.00"), ("Peppermint Oil", "1.50"), ("Spearmint Oil", "12.00"),
    ("N,2,3-Trimethyl-2-Isopropylbutamide", "1.50"), ("L-Carvone", "2.50"),
    ("Caprylic Capric Triglyceride", "54.50"),
]


def _rows(document):
    return [[c.text.strip() for c in row.cells] for row in document.tables[0].rows]


def _token(text, x0, y0, w=120, h=24):
    return {"t": text, "x0": x0, "y0": y0, "x1": x0 + w, "y1": y0 + h,
            "cy": y0 + h / 2.0, "h": h}


def woomin_lab_tokens():
    """友民那张「胶囊检测记录表」：两条粒径、单粒平均值都在上面。"""
    rows = [
        ("胶囊检测记录表", 40, 10, 240),
        ("名称/编号", 40, 60, 110), ("Wine Grape mint", 300, 60, 200), ("TB-72370", 620, 60, 120),
        ("单粒平均值", 40, 100, 120), ("14.25", 300, 100, 70),
        ("压力值均值", 40, 140, 110), ("16.35", 300, 140, 70),
        ("压力值合格率", 460, 140, 120), ("100.00%", 700, 140, 80),
        ("压力值范围", 40, 180, 110), ("15±5N≥95%", 300, 180, 130),
        ("粒径均值", 40, 220, 100), ("3.04", 300, 220, 60),
        ("粒径范围1", 40, 260, 100), ("3.0±0.1mm≥95%", 300, 260, 160),
        ("粒径范围2", 40, 300, 100), ("3.0±0.15mm=99.99%", 300, 300, 200),
        ("粒径合格率", 520, 300, 120), ("98.00%", 760, 300, 80),
        ("颜色", 40, 340, 60), ("巴菰深紫色476", 300, 340, 160),
        ("检测员", 40, 380, 80), ("冯善巧", 300, 380, 90),
        ("检测日期", 40, 420, 90), ("2026.12.4", 300, 420, 110),
    ]
    return [_token(t, x, y, w) for t, x, y, w in rows]


class TestWoominLayout(TransactionCase):
    """写入器：同一套标签规则填两种版式。"""

    def test_woomin_rows(self):
        document, vals, missing = coa.fill(WOOMIN, dict(WOOMIN_DATA))
        self.assertEqual(missing, [])
        rows = _rows(document)
        self.assertEqual(len(rows), 43)
        self.assertEqual(rows[2], ["Appearance (Visual)", "Dark purple capsule", "Conforms"])
        # 两条粒径：第一档 ≥95.00、第二档 ≥99.95 都从模板自带合格线取
        self.assertEqual(rows[5], ["Qualified Rate of Diameter(%)", "3.00±0.10mm,≥95.00", "98.00"])
        self.assertEqual(rows[6], ["Qualified Rate of Diameter(%)", "3.00±0.15mm,≥99.95", "99.99"])
        # 单粒重规格是模板里印的 14.00±1.50，不能被内置那套 21.00±1.50 盖掉
        self.assertEqual(rows[9], ["Capsule Weight(mg)", "14.00±1.50", "14.25"])
        # 每公斤粒数：记录表给了就用；没给按单粒重反算
        self.assertEqual(rows[10][2], "70175")
        self.assertEqual(vals["per_kg"], "70175")
        # 成分百分比：分子/合计，两位小数带百分号，规格列照旧 Report Only
        self.assertEqual(rows[14], ["Gellan Gum Percentage", "Report Only", "48.00%"])
        self.assertEqual(rows[26][2], "68.80%")
        # 微克/重金属这些行不动
        self.assertEqual(rows[29][2], "Conforms")
        # 包装措辞跟模板走（这家是 bottle），只换重量数字
        self.assertEqual(rows[37][1], "Food grade bottle containing 2kg capsules")
        # 保质期照模板措辞（这家印 One Year，内置那份印 365 Days，是一回事）
        self.assertEqual(rows[34][1], "One Year")
        # 署名照模板写法：这家用全角冒号，只换名字
        self.assertEqual(rows[42][0], "Lister：Shanqiao,Feng")
        self.assertEqual(rows[42][1], "Audit：Chunxue,Li")
        # 友民版式没有 Expiration Date 行：没有就不印，别硬塞
        self.assertFalse([r for r in rows if r[0].lower().startswith("expiration")])
        heads = [p.text for p in document.paragraphs]
        self.assertIn("PRODUCT CODE:TB-72370", heads)
        self.assertIn("LOT NUMBER: 20261130", heads)
        self.assertIn("DESCRIPTION: Wine Grape mint capsule", heads)

    def test_per_kg_from_single_weight(self):
        data = dict(WOOMIN_DATA)
        data.pop("components")
        document, vals, _missing = coa.fill(WOOMIN, data)
        rows = _rows(document)
        self.assertEqual(rows[10][2], "70175")          # 1e6 / 14.25

    def test_components_match_case_insensitive(self):
        data = dict(WOOMIN_DATA)
        data["components"] = {
            "GeLLan Gum": "48.00", "guar gum": "26.00", "METHYLCELLULOSE": "26.00",
        }
        document, _vals, _missing = coa.fill(WOOMIN, data)
        rows = _rows(document)
        self.assertEqual(len(rows), 43)                 # 只给壳层：香精那 9 行不动
        self.assertEqual(rows[14], ["Gellan Gum Percentage", "Report Only", "48.00%"])
        self.assertEqual(rows[15][2], "26.00%")

    def test_flavor_rows_follow_composition(self):
        """香精只有 6 个成分（TB-71997-1 那种）：行数跟着成分表缩，不留上一批的残留。"""
        data = dict(WOOMIN_DATA)
        data["components"] = [c for c in WOOMIN_DATA["components"][:3]] + WOOMIN_FLAVOR_6
        document, _vals, missing = coa.fill(WOOMIN, data)
        self.assertEqual(missing, [])
        rows = _rows(document)
        self.assertEqual(len(rows), 40)                 # 43 - 9 + 6
        self.assertEqual(rows[17], ["2.Flavor Component Contents", "", ""])
        self.assertEqual(rows[18], ["D,L-Menthol Percentage", "Report Only", "28.00%"])
        self.assertEqual(rows[23], ["Caprylic Capric Triglyceride Percentage",
                                    "Report Only", "54.50%"])
        self.assertEqual(rows[24], ["", "", ""])        # 缩完直接接空行
        self.assertEqual(rows[25], ["Microbiological Analysis", "", ""])
        self.assertEqual(rows[-1][0], "Lister：Shanqiao,Feng")
        # 上一批那 3 个成分（Ethyl Maltol / β-Damascone / Ethyl Acetoacetate）不能留着
        self.assertFalse([r for r in rows if r[0].startswith(("Ethyl Maltol", "β-Damascone"))])

    def test_flavor_rows_grow_past_template(self):
        data = dict(WOOMIN_DATA)
        data["components"] = list(WOOMIN_DATA["components"]) + [
            ("Linalool", "0.80"), ("Vanillin Acetate", "0.40"),
        ]
        document, _vals, missing = coa.fill(WOOMIN, data)
        self.assertEqual(missing, [])
        rows = _rows(document)
        self.assertEqual(len(rows), 45)                 # 43 + 2，多出来的行照最后一行的格式补
        self.assertEqual(rows[26], ["Caprylic Capric Triglyceride Percentage",
                                    "Report Only", "68.80%"])
        self.assertEqual(rows[27], ["Linalool Percentage", "Report Only", "0.80%"])
        self.assertEqual(rows[28], ["Vanillin Acetate Percentage", "Report Only", "0.40%"])
        self.assertEqual(rows[29], ["", "", ""])
        self.assertEqual(rows[-1][1], "Audit：Chunxue,Li")

    def test_builtin_layout_still_29_rows(self):
        document, _vals, _missing = coa.fill(BUILTIN, {
            "product_code": "HU-1", "lot": "1", "description": "Apple Capsule",
            "appearance": "Light green capsule", "odor": "Characteristic to Apple",
            "diameter_avg": "3.542", "diameter_spec": "3.5±0.1mmz95%", "diameter_rate": "97.00%",
            "click_avg": "17.507", "click_spec": "17±5N≥95%", "click_rate": "99.75%",
            "weight_result": "21.40", "shape_result": "97.915", "break_result": "1.686",
            "mfg": "2026/12/04", "shelf_life": "One Year", "packaging": "5kg",
            "issue": "2026/12/04",
        })
        rows = _rows(document)
        self.assertEqual(len(rows), 29)
        self.assertEqual(rows[10], ["Distance At Breakage(mm)", "1.22-1.97", "1.69"])


class TestWoominOcr(TransactionCase):
    """记录表识别：单粒平均值、粒径范围2（规格+合格率挤在一格）。"""

    def test_single_weight_and_range2(self):
        got = coa_ocr.read_tokens(woomin_lab_tokens())
        self.assertEqual(got["sheet"], "lab")
        self.assertEqual(got["raw"]["weight_single"], "14.25")
        self.assertEqual(got["raw"]["diameter_spec2"], "3.0±0.15mm=99.99%")
        data = coa_ocr.build(got, {}, flavor="Wine Grape mint")
        self.assertEqual(data["weight_result"], "14.25")
        self.assertEqual(data["diameter_spec2"], "3.0±0.15mm")
        self.assertEqual(data["diameter_rate2"], "99.99")


class TestWoominTemplate(TransactionCase):
    """友民版式入库：装/升级自动挂上，取版式时这家优先。"""

    def test_seed_idempotent_and_resolves(self):
        Tpl = self.env["qa.doc.template"]
        partner = self.env.ref("qa_docs.partner_woomin")
        Tpl._qa_doc_seed_partner_templates()
        Tpl._qa_doc_seed_partner_templates()
        tpls = Tpl.search([("doc_type", "=", "coa"), ("partner_id", "=", partner.id)])
        self.assertEqual(len(tpls), 1)
        self.assertTrue(tpls.attachment_id.raw)
        src, label, tpl = Tpl.resolve("coa", partner)
        self.assertEqual(tpl, tpls)
        self.assertIn("友民", label)
        document = docx.Document(src)
        self.assertEqual(len(document.tables[0].rows), 43)
        # 别家（菲莫）还是内置那份 29 行版式
        path, _label, _tpl = Tpl.resolve("coa", self.env.ref("qa_docs.partner_fimo"))
        self.assertIsInstance(path, str)
        self.assertEqual(len(docx.Document(path).tables[0].rows), 29)


class TestCoaOneSheet(TransactionCase):
    """只给一张检测记录表也要能出 CoA（图二可有可无）。"""

    def setUp(self):
        super().setUp()
        self.env["qa.doc.template"]._qa_doc_seed_partner_templates()
        self.partner = self.env.ref("qa_docs.partner_woomin")
        self.product = self.env["product.product"].create(
            {"name": "TB-72370", "default_code": "TB-72370"}
        )
        self.batch = self.env["qa.batch"].create({
            "batch_type": "capsule", "product_id": self.product.id,
            "lot_no": "20261130", "production_date": "2026-11-30", "state": "running",
        })
        self.work = self.env["qa.doc.batch"].create({
            "batch_id": self.batch.id, "customer_id": self.partner.id,
            "flavor_name": "Wine Grape mint", "particle_size": "3.00mm",
        })
        pct = self.env["qa.doc.pct"].create({"work_id": self.work.id, "market": "customer"})
        self.env["qa.doc.pct.line"].create([
            {"pct_id": pct.id, "seq": 1, "is_base": True, "name_cn": "结冷胶",
             "name_en": "Gellan Gum", "ratio": 4.80},
            {"pct_id": pct.id, "seq": 2, "is_base": True, "name_cn": "瓜尔胶",
             "name_en": "Guar Gum", "ratio": 2.60},
            {"pct_id": pct.id, "seq": 3, "is_base": True, "name_cn": "甲基纤维素",
             "name_en": "Methylcellulose", "ratio": 2.60},
            {"pct_id": pct.id, "seq": 4, "is_base": False, "name_cn": "辛癸酸甘油三酯",
             "name_en": "Caprylic Capric Triglyceride", "ratio": 61.92},
        ])

    def test_lab_only_runs(self):
        lab = woomin_lab_tokens()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lab.png")
            with open(path, "wb") as fh:
                fh.write(b"x")
            with mock.patch.object(base_ocr, "read_tokens_any",
                                   side_effect=lambda _p, _i=None: lab):
                res = self.env["qa.doc.coa"].run_for_work(self.work, path, None)
        rec = self.env["qa.doc.coa"].browse(res["coa"]["id"])
        vals = rec.values
        self.assertEqual(rec.lot, "20261130")           # 图二没给：批号取批次上的
        self.assertFalse(rec.ident_image)
        self.assertEqual(vals["per_kg"], "70175")
        rows = _rows(docx.Document(io.BytesIO(rec.attachment_id.raw)))
        # 成分表只有一条香精成分：香精段就只印一行（模板那 9 行照成分表缩）
        self.assertEqual(len(rows), 35)
        self.assertEqual(rows[10][2], "70175")
        self.assertEqual(rows[14][2], "48.00%")         # 成分表里 Gellan 4.80 / 壳层 10.00
        self.assertEqual(rows[18][2], "100.00%")        # 只有一条香精成分，占满 100%
        self.assertEqual(rows[19], ["", "", ""])

    def test_lab_image_required(self):
        with self.assertRaises(Exception) as ctx:
            self.env["qa.doc.coa"].run_for_work(self.work, "", None)
        self.assertIn("图二", str(ctx.exception))
