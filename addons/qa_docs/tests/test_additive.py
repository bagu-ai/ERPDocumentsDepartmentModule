from odoo.tests.common import TransactionCase


class TestAdditiveMatching(TransactionCase):
    """名录查 CAS：只认别名内的整串相等，不做相似度猜。"""

    def setUp(self):
        super().setUp()
        self.list = self.env["qa.doc.additive.list"].create(
            {
                "list_code": "YQ52",
                "name": "测试用名录",
                "standard_no": "YQ 52—2015",
                "version": "test",
                "state": "active",
            }
        )
        Item = self.env["qa.doc.additive"]
        self.leaf = Item.create(
            {
                "list_id": self.list.id, "table_code": "A.1", "seq": 246,
                "name_cn": "顺式-3-己烯-1-醇；叶醇",
                "name_en": "cis-3-HEXEN-1-OL; LEAF ALCOHOL",
                "cas_no": "928-96-1",
            }
        )
        self.menthol = Item.create(
            {
                "list_id": self.list.id, "table_code": "A.1", "seq": 326,
                "name_cn": "D,L-薄荷醇", "name_en": "D,L-MENTHOL", "cas_no": "89-78-1",
            }
        )
        self.bad = Item.create(
            {
                "list_id": self.list.id, "table_code": "A.1", "seq": 561,
                "name_cn": "小豆蔻油树脂", "name_en": "CARDAMON OLEORESIN",
                "cas_no": "977090-82-6", "cas_raw": "977090-82-6", "cas_ok": False,
            }
        )

    def test_alias_match(self):
        Add = self.env["qa.doc.additive"]
        cas, basis, rec = Add.cas_for("叶醇")
        self.assertEqual(cas, "928-96-1")
        self.assertEqual(basis, "中文名")
        self.assertEqual(rec.id, self.leaf.id)
        # 用整串（顺式…）也能查到同一条
        self.assertEqual(Add.cas_for("顺式-3-己烯-1-醇")[0], "928-96-1")
        # 英文别名
        self.assertEqual(Add.cas_for("", "LEAF ALCOHOL")[0], "928-96-1")

    def test_isomer_must_not_be_confused(self):
        """名录里只有 D,L-薄荷醇：L-薄荷醇（另一个 CAS）不能拿它的号。"""
        Add = self.env["qa.doc.additive"]
        self.assertEqual(Add.cas_for("D,L-薄荷醇")[0], "89-78-1")
        self.assertEqual(Add.cas_for("L-薄荷醇")[0], "")
        # 查不到时给候选，让人自己看
        got = Add.suggest("L-薄荷醇")
        self.assertTrue(any("薄荷醇" in (s["name_cn"] or "") for s in got))

    def test_bad_checksum_is_not_used(self):
        Add = self.env["qa.doc.additive"]
        self.assertEqual(Add.cas_for("小豆蔻油树脂")[0], "")


class TestFillMissingCas(TransactionCase):
    """配方行缺 CAS 时按名录补：确定性匹配才写，查不到的列候选。"""

    def setUp(self):
        super().setUp()
        lst = self.env["qa.doc.additive.list"].create(
            {
                "list_code": "YQ52",
                "name": "测试用名录",
                "version": "test2",
                "state": "active",
            }
        )
        self.env["qa.doc.additive"].create(
            [
                {"list_id": lst.id, "table_code": "A.1", "seq": 246,
                 "name_cn": "顺式-3-己烯-1-醇；叶醇", "name_en": "cis-3-HEXEN-1-OL; LEAF ALCOHOL",
                 "cas_no": "928-96-1"},
            ]
        )
        self.product = self.env["product.product"].create(
            {"name": "CAS 测试产品", "default_code": "HU-99004-1"}
        )
        self.batch = self.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": self.product.id,
                "lot_no": "201026-012",
                "production_date": "2026-10-20",
                "state": "running",
            }
        )
        self.work = self.env["qa.doc.batch"].create(
            {
                "batch_id": self.batch.id,
                "flavor_name": "Apple 香",
                "flavor_code": "SS-99004-1",
                "particle_size": "3.50mm",
                "unit_weight": "21.00±1.50mg",
            }
        )
        self.formula = self.env["qa.doc.formula"].create(
            {
                "name": "CAS 测试配方",
                "product_id": self.product.id,
                "flavor_code": "SS-99004-1",
                "variant": "customer",
                "version": "v1",
            }
        )
        self.env["qa.doc.ingredient"].create(
            [
                {"formula_id": self.formula.id, "seq": 1, "material_name_cn": "叶醇",
                 "material_name_en": "cis-3-Hexenol", "pct_finished": 0.135},
                {"formula_id": self.formula.id, "seq": 2, "material_name_cn": "某某提取物",
                 "pct_finished": 5.0},
            ]
        )

    def test_dry_run_and_apply(self):
        got = self.work.fill_missing_cas(apply=False)
        self.assertFalse(got["applied"])
        self.assertEqual([m["name_cn"] for m in got["matched"]], ["叶醇"])
        self.assertEqual(got["matched"][0]["cas_no"], "928-96-1")
        self.assertEqual([m["name_cn"] for m in got["missing"]], ["某某提取物"])
        self.assertFalse(
            self.formula.ingredient_ids.filtered(lambda r: r.material_name_cn == "叶醇").cas_no
        )

        got = self.work.fill_missing_cas(apply=True)
        self.assertTrue(got["applied"])
        leaf = self.formula.ingredient_ids.filtered(lambda r: r.material_name_cn == "叶醇")
        self.assertEqual(leaf.cas_no, "928-96-1")
        other = self.formula.ingredient_ids.filtered(lambda r: r.material_name_cn == "某某提取物")
        self.assertFalse(other.cas_no)
