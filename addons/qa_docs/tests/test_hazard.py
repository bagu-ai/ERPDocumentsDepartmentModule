from odoo.tests.common import TransactionCase

from odoo.addons.qa_docs.services import hazard


def _comps(rows):
    """[(名称, 含量, clp_en, mf, scl_map)] → hazard.Comp 列表。"""
    return [hazard.Comp(name=n, weight=w, clp=c, mf=m, scl_map=sm)
            for n, w, c, m, sm in rows]


class TestHazard(TransactionCase):
    """第 2 部分判定：CLP 加和规则（结果与工作台 hazard.py 逐项一致，2026-12-04 对照过）。"""

    def test_hu_72164_2_customer_formula(self):
        # 客户版配方 13 行（成品占比），clp 取自 ECHA（与工作台缓存一致）
        comps = _comps([
            ("乙基麦芽酚", 15.552, "Acute Tox. 4 (Oral) H302", 1.0, {}),
            ("香兰素", 12.96, "Eye Irrit. 2 H319", 1.0, {}),
            ("香叶醇", 9.36, "Skin Irrit. 2 H315 / Eye Dam. 1 H318 / Skin Sens. 1 H317", 1.0, {}),
            ("芳樟醇", 1.26, "Skin Irrit. 2 H315 / Eye Irrit. 2 H319 / Skin Sens. 1B H317",
             1.0, {"Eye Irrit. 2": "30.0 % ≤ C < 100.0 %"}),
            ("乙酸乙酯", 8.64, "Flam. Liq. 2 H225 / Eye Irrit. 2 H319 / STOT SE 3 H336", 1.0, {}),
            ("乙酸异戊酯", 6.48, "Flam. Liq. 3 H226", 1.0, {}),
            ("癸醛", 0.9, "Eye Irrit. 2 H319 / Skin Sens. 1B H317 / Aquatic Chronic 2 H411", 1.0, {}),
            ("橙花醇", 0.72, "Skin Irrit. 2 H315 / Eye Dam. 1 H318 / Skin Sens. 1B H317", 1.0, {}),
            ("苯甲醛", 0.54, "Acute Tox. 4 (Oral) H302", 1.0, {}),
            ("2-甲基戊酸", 0.36,
             "Met. Corr. 1 H290 / Acute Tox. 4 (Dermal) H312 / Acute Tox. 4 (Oral) H302 / Skin Corr. 1B H314",
             1.0, {}),
            ("2-甲基丁酸乙酯", 2.88, "Flam. Liq. 3 H226", 1.0, {}),
            ("叶醇", 0.36, "Flam. Liq. 3 H226 / Eye Irrit. 2 H319", 1.0, {}),
            ("3-甲基戊醇", 0.18, "Flam. Liq. 3 H226", 1.0, {}),
        ])
        result = hazard.classify(comps)
        self.assertEqual([(v.fam, v.cat) for v in result.verdicts],
                         [("skin", "2"), ("sens", "1"), ("eye", "1")])
        self.assertEqual(result.hcodes, ["H315", "H317", "H318"])
        self.assertEqual(result.pictograms, ["GHS05", "GHS07"])
        self.assertEqual(result.signal, "danger")
        self.assertEqual(result.prevention, ["P264", "P261", "P272", "P280"])
        self.assertEqual(result.response,
                         ["P302 + P352", "P332 + P313", "P362 + P364", "P333 + P317",
                          "P305 + P351 + P338", "P310"])
        self.assertEqual(result.summary("ch"),
                         "皮肤腐蚀/刺激 类别 2 / 皮肤致敏 类别 1 / 严重眼损伤/眼刺激 类别 1")
        self.assertEqual(result.summary("en"),
                         "Skin corrosion/irritation Category 2 / Skin sensitization Category 1 / "
                         "Serious eye damage/eye irritation Category 1")

    def test_scl_gates_only_its_own_class(self):
        # 同一个组分的 Eye Irrit. 2 挂着 SCL（30%≤C<100%）：
        #   1.26% → 眼刺激那条被卡掉，皮肤致敏不受影响（SCL 按危类挂，不能一条卡整条）
        #   40%  → 落进区间，两条都在
        clp = "Skin Sens. 1B H317 / Eye Irrit. 2 H319"
        scl = {"Eye Irrit. 2": "30.0 % ≤ C < 100.0 %"}
        low = hazard.classify(_comps([("芳樟醇", 1.26, clp, 1.0, dict(scl))]))
        fams_low = [(v.fam, v.cat) for v in low.verdicts]
        self.assertIn(("sens", "1"), fams_low)
        self.assertNotIn(("eye", "2"), fams_low)
        high = hazard.classify(_comps([("芳樟醇", 40.0, clp, 1.0, dict(scl))]))
        fams_high = [(v.fam, v.cat) for v in high.verdicts]
        self.assertIn(("sens", "1"), fams_high)
        self.assertIn(("eye", "2"), fams_high)

    def test_parse_clp_and_mf(self):
        entries = hazard.parse_clp("Skin Irrit. 2 H315 / Aquatic Chronic 3 H412")
        self.assertEqual([(e.cls, e.cat) for e in entries],
                         [("Skin Irrit.", "2"), ("Aquatic Chronic", "3")])
        self.assertEqual(entries[0].hcodes, ("H315",))
        self.assertEqual(hazard.mf_of("M=1/10"), 10.0)
        self.assertEqual(hazard.mf_of(""), 1.0)

    def test_no_hazard(self):
        result = hazard.classify(_comps([("琼脂", 6.253, "", 1.0, {})]))
        self.assertTrue(result.empty)
        self.assertEqual(result.summary("ch"), "未分类")
