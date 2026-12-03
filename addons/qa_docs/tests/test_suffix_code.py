from odoo.tests.common import TransactionCase

from odoo.addons.qa_docs.services.docx_writer import naming


class TestBaseCode(TransactionCase):
    """带 A/B/C… 后缀的编号是同一产品的另一批：对编号时按前面那串比。"""

    def test_base_code(self):
        self.assertEqual(naming.base_code("HU-72260-2B"), "HU-72260-2")
        self.assertEqual(naming.base_code("HU-72260-2"), "HU-72260-2")
        self.assertEqual(naming.base_code("HU-72260-2C"), "HU-72260-2")
        self.assertEqual(naming.base_code("HU-72164-2 芳香胶囊（Apple）"), "HU-72164-2")
        # 不是后缀的别削：TB-71149 没有后缀；SS-102203-4 的 4 是编号的一部分
        self.assertEqual(naming.base_code("TB-71149"), "TB-71149")
        self.assertEqual(naming.base_code("SS-102203-4"), "SS-102203-4")


class TestSuffixProducts(TransactionCase):
    """建单只填一串编号时，产品名就是这串；配方按基础编号在兄弟产品间借。"""

    def test_code_style_product_name(self):
        product, created = self.env["qa.doc.batch"].resolve_product("HU-99007-2B")
        self.assertTrue(created)
        self.assertEqual(product.name, "HU-99007-2B")
        self.assertEqual(product.default_code, "HU-99007-2B")
        # 再填一次就是复用，不新建
        same, again = self.env["qa.doc.batch"].resolve_product("HU-99007-2B")
        self.assertFalse(again)
        self.assertEqual(same.id, product.id)

    def test_borrow_formula_from_sibling(self):
        base = self.env["product.product"].create(
            {"name": "HU-72260-2", "default_code": "HU-72260-2"}
        )
        sibling = self.env["product.product"].create(
            {"name": "HU-72260-2B", "default_code": "HU-72260-2B"}
        )
        formula = self.env["qa.doc.formula"].create(
            {
                "name": "HU-72260-2 客户版",
                "product_id": base.id,
                "flavor_code": "SS-102398-5",
                "variant": "customer",
                "version": "v1",
                "state": "approved",
            }
        )
        self.env["qa.doc.ingredient"].create(
            [{"formula_id": formula.id, "seq": 1, "material_name_cn": "丁酸异戊酯",
              "pct_flavor": 1.11, "pct_finished": 0.999}]
        )
        batch = self.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": sibling.id,
                "lot_no": "261126-001",
                "production_date": "2026-11-26",
                "state": "running",
            }
        )
        work = self.env["qa.doc.batch"].create(
            {"batch_id": batch.id, "flavor_code": "SS-102398-5", "flavor_name": "Cherry 香"}
        )
        got = work._ensure_formulas()
        self.assertIn("customer", got)
        self.assertEqual(got["customer"].id, formula.id)
        # 借来的配方不回填到作业单字段（要人确认）
        self.assertFalse(work.formula_customer_id)
