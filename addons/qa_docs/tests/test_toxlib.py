from odoo.tests.common import TransactionCase

from odoo.addons.qa_docs.services import echa, toxlib


class TestEchaText(TransactionCase):
    """ECHA 分类文字：中英写法、类序（纯字符串，不联网）。"""

    def test_cn_hazard(self):
        self.assertEqual(echa.cn_hazard("Acute Tox. 4 (Oral)"), "急性毒性4(经口)")
        self.assertEqual(echa.cn_hazard("Skin Sens. 1B"), "皮肤致敏性1B")
        self.assertEqual(echa.cn_hazard("Aquatic Chronic 2"), "水生慢性2")
        # 没收录的类目原样返回，别瞎翻
        self.assertEqual(echa.cn_hazard("Some New Class 1"), "Some New Class 1")

    def test_order_and_texts(self):
        haz = [("Aquatic Chronic 2", ["H411"]),
               ("Skin Irrit. 2", ["H315"]),
               ("Acute Tox. 4 (Oral)", ["H302"])]
        self.assertEqual(echa.en_text(haz),
                         "Acute Tox. 4 (Oral) H302 / Skin Irrit. 2 H315 / Aquatic Chronic 2 H411")
        self.assertEqual(echa.cn_text(haz),
                         "急性毒性4(经口)H302\n皮肤刺激性2 H315\n水生慢性2 H411")
        self.assertTrue(echa.has_aquatic({"Aquatic Chronic 2"}))
        self.assertFalse(echa.has_aquatic({"Skin Irrit. 2"}))


class TestToxLib(TransactionCase):
    """毒理库与合并口径：ECHA 优先、库补缺（四份文件同一套）。"""

    def test_load(self):
        lib = toxlib.load()
        self.assertGreaterEqual(len(lib), 60)
        self.assertIn("9002-18-0", lib)
        self.assertIn("oral", lib["9002-18-0"])

    def test_merge_echa_first_then_lib(self):
        recs = {"CAS-A": {"oral_ch": "100mg/kg(鼠)", "fish_ch": "LC50(96h)1mg/L"}}
        lib = {"CAS-A": {"oral": "999mg/kg(鼠)", "dermal": ">2000mg/kg(兔)",
                         "fish": "EC50(48h)9mg/L"}}
        out, stat = toxlib.merge(recs, ["CAS-A"], lib=lib, lang="ch")
        # ECHA 有的照 ECHA（库里那格更旧）、ECHA 没有的用库补
        self.assertEqual(out["CAS-A"]["oral"], "100mg/kg(鼠)")
        self.assertEqual(out["CAS-A"]["dermal"], ">2000mg/kg(兔)")
        self.assertEqual(out["CAS-A"]["fish"], "LC50(96h)1mg/L")
        self.assertEqual(stat["from_echa"], 2)
        self.assertEqual(stat["from_lib"], 1)

    def test_merge_en_converts_species(self):
        lib = {"CAS-B": {"oral": ">2000mg/kg(鼠)", "dermal": "无数据"}}
        out, stat = toxlib.merge({}, ["CAS-B"], lib=lib, lang="en")
        self.assertEqual(out["CAS-B"]["oral"], ">2000mg/kg(Rat)")
        self.assertNotIn("dermal", out["CAS-B"])   # 库里写无数据 → 不印

    def test_merge_all_both_langs(self):
        recs = {"CAS-C": {"oral_ch": "5mg/kg(鼠)", "oral_en": "5mg/kg(Rat)"}}
        ch, en, stats = toxlib.merge_all(recs, ["CAS-C"], lib={})
        self.assertEqual(ch["CAS-C"]["oral"], "5mg/kg(鼠)")
        self.assertEqual(en["CAS-C"]["oral"], "5mg/kg(Rat)")
        self.assertIn("ch", stats)
