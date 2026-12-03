from odoo.tests.common import TransactionCase

from odoo.addons.qa_docs.services import echa


def _fake_lookup(cas):
    table = {
        "9002-18-0": {"ok": True, "ec": "232-658-1", "index": "-", "clp_en": "", "clp_cn": "",
                      "scl": "", "mf": "", "scl_map": {}, "scl_map_src": {}},
        "928-96-1": {"ok": True, "ec": "213-192-8", "index": "-",
                     "clp_en": "Flam. Liq. 3 H226 / Eye Irrit. 2 H319",
                     "clp_cn": "易燃液体3 H226\n眼刺激性2 H319",
                     "scl": "", "mf": "", "scl_map": {}, "scl_map_src": {}},
    }
    return table.get(cas) or {"ok": False, "note": "ECHA 里没有这个 CAS"}


def _fake_tox(cas):
    if cas == "928-96-1":
        return {"ok": True, "oral_ch": ">5000mg/kg(鼠)", "oral_en": ">5000mg/kg(Rat)",
                "dermal_ch": ">5000mg/kg(兔)", "dermal_en": ">5000mg/kg(Rabbit)",
                "fish_ch": "LC50(96h)15.6mg/L", "fish_en": "LC50(96h)15.6mg/L"}
    return {"ok": False, "note": "ECHA 上没有公开的注册卷宗"}


class TestMsdsModel(TransactionCase):
    """第③步：一张作业单出四份（客户/海关 × 中/英），数据走 ECHA(假) + 毒理库补缺。"""

    def setUp(self):
        super().setUp()
        echa.lookup_cached = _fake_lookup          # noqa: F811  shim，别联网
        echa.toxicity_cached = _fake_tox           # noqa: F811
        self.product = self.env["product.product"].create(
            {"name": "HU-99012-1", "default_code": "HU-99012-1"}
        )
        batch = self.env["qa.batch"].create({
            "batch_type": "capsule", "product_id": self.product.id,
            "lot_no": "261204-009", "production_date": "2026-12-04", "state": "running",
        })
        self.work = self.env["qa.doc.batch"].create({
            "batch_id": batch.id, "flavor_name": "Apple 香", "particle_size": "3.50mm",
            "unit_weight": "21.00±1.50mg",
        })
        for variant in ("customer", "customs"):
            formula = self.env["qa.doc.formula"].create({
                "name": "MSDS %s" % variant, "product_id": self.product.id,
                "flavor_code": "SS-99012-1", "variant": variant, "version": "v1",
            })
            self.env["qa.doc.ingredient"].create([
                {"formula_id": formula.id, "seq": 1, "material_name_cn": "叶醇",
                 "material_name_en": "Leaf Alcohol", "cas_no": "928-96-1",
                 "pct_finished": 90.0},
                {"formula_id": formula.id, "seq": 2, "material_name_cn": "琼脂",
                 "material_name_en": "Agar", "cas_no": "9002-18-0",
                 "pct_finished": 10.0},
            ])
        self.work.write({"msds_density": "1.02", "msds_solubility": "4.10",
                         "msds_cap_mg": "21.63", "msds_appearance": "青绿色",
                         "msds_ph": "7.1", "msds_maker": "李国澳"})

    def test_run_four(self):
        recs = self.env["qa.doc.msds"].run_for_work(self.work)
        self.assertEqual(len(recs), 4)
        keys = sorted((r.scope, r.lang) for r in recs)
        self.assertEqual(keys, [("customer", "ch"), ("customer", "en"),
                                ("customs", "ch"), ("customs", "en")])
        for rec in recs:
            self.assertTrue(rec.file_name)
            self.assertGreater(rec.file_size, 30000)
            # 基础料没在作业单上填过 → 退回模板那几行，加上配方 2 行，行数 >= 2
            self.assertGreaterEqual(rec.row_count, 2)
            self.assertTrue(rec.attachment_id)
            self.assertTrue(rec.hazard_text)
        ch = next(r for r in recs if r.scope == "customer" and r.lang == "ch")
        self.assertTrue(ch.hazard_text)
        file_name, data = ch.export_bytes()
        self.assertTrue(data.startswith(b"PK"))
        self.assertTrue(file_name.endswith(".docx"))
        step = self.work.step_ids.filtered(lambda s: s.code == "msds")
        self.assertTrue(step.conclusion)

    def test_missing_flavor_blocks(self):
        self.work.flavor_name = False
        with self.assertRaises(Exception):
            self.env["qa.doc.msds"].run_for_work(self.work)
