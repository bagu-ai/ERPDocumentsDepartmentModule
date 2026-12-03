from odoo.tests.common import TransactionCase


class TestDocFormula(TransactionCase):
    """配方：投放率是正式字段；成品%/香精内% 各存一份；成分行号唯一。"""

    def test_formula_and_ingredients(self):
        product = self.env["product.product"].create({"name": "芳香胶囊"})
        formula = self.env["qa.doc.formula"].create(
            {
                "name": "HU-72164-2 客户版",
                "product_id": product.id,
                "flavor_code": "SS-102203-4",
                "variant": "customer",
                "dosage_rate": 0.9,
                "version": "v1",
            }
        )
        self.env["qa.doc.ingredient"].create(
            {
                "formula_id": formula.id,
                "seq": 1,
                "material_name_cn": "芳樟醇",
                "cas_no": "78-70-6",
                "pct_flavor": 17.28,
                "pct_finished": 15.552,
                "kind": "aroma",
            }
        )
        self.assertAlmostEqual(formula.ingredient_ids.pct_flavor, 17.28)
        self.assertAlmostEqual(formula.ingredient_ids.pct_finished, 15.552)
        self.assertAlmostEqual(formula.dosage_rate, 0.9)

    def test_shell_formula(self):
        product = self.env["product.product"].create({"name": "壁材测试"})
        formula = self.env["qa.doc.formula"].create(
            {
                "name": "壁材配方",
                "product_id": product.id,
                "formula_type": "shell",
                "flavor_code": "-",
                "variant": "customer",
                "version": "v1",
                "state": "approved",
            }
        )
        self.env["qa.doc.ingredient"].create(
            {
                "formula_id": formula.id,
                "seq": 1,
                "material_name_cn": "琼脂",
                "pct_finished": 6.253,
                "kind": "shell",
            }
        )
        self.env["qa.doc.ingredient"].create(
            {
                "formula_id": formula.id,
                "seq": 2,
                "material_name_cn": "结冷胶",
                "pct_finished": 3.681,
                "kind": "shell",
            }
        )
        self.assertEqual(formula.formula_type, "shell")
        self.assertEqual(len(formula.ingredient_ids), 2)
        self.assertTrue(all(line.kind == "shell" for line in formula.ingredient_ids))

    def test_ingredient_seq_unique(self):
        product = self.env["product.product"].create({"name": "P"})
        formula = self.env["qa.doc.formula"].create({"product_id": product.id, "variant": "customs"})
        Ing = self.env["qa.doc.ingredient"]
        Ing.create({"formula_id": formula.id, "seq": 1, "material_name_cn": "A"})
        with self.assertRaises(Exception), self.env.cr.savepoint():
            Ing.create({"formula_id": formula.id, "seq": 1, "material_name_cn": "B"})

    def test_formula_version_unique(self):
        product = self.env["product.product"].create({"name": "P2"})
        Formula = self.env["qa.doc.formula"]
        vals = {"product_id": product.id, "flavor_code": "SS-1", "variant": "customer", "version": "v1"}
        Formula.create(vals)
        with self.assertRaises(Exception), self.env.cr.savepoint():
            Formula.create(vals)
