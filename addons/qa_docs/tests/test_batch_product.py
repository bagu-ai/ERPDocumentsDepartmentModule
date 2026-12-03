from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


class TestResolveProduct(TransactionCase):
    """操作人员手填「编号 品名」→ 产品：先找、找不到才建，别因多个空格建重复。"""

    def setUp(self):
        super().setUp()
        self.env["product.product"].create({"name": "芳香胶囊（Apple）", "default_code": "HU-72164-2"})

    def test_existing_by_code(self):
        product, created = self.env["qa.doc.batch"].resolve_product("HU-72164-2 芳香胶囊（Apple）")
        self.assertFalse(created)
        self.assertEqual(product.default_code, "HU-72164-2")

    def test_existing_by_name_only(self):
        product, created = self.env["qa.doc.batch"].resolve_product("芳香胶囊（Apple）")
        self.assertFalse(created)
        self.assertEqual(product.default_code, "HU-72164-2")

    def test_extra_spaces_do_not_create_duplicate(self):
        before = self.env["product.product"].search_count(
            [("default_code", "=", "HU-72164-2")]
        )
        product, created = self.env["qa.doc.batch"].resolve_product("  HU-72164-2   芳香胶囊（Apple）  ")
        self.assertFalse(created)
        self.assertEqual(product.default_code, "HU-72164-2")
        self.assertEqual(
            self.env["product.product"].search_count([("default_code", "=", "HU-72164-2")]), before
        )

    def test_new_product_with_code(self):
        product, created = self.env["qa.doc.batch"].resolve_product("HU-72261-2 芳香胶囊（Apple-新）")
        self.assertTrue(created)
        self.assertEqual(product.default_code, "HU-72261-2")
        self.assertEqual(product.name, "芳香胶囊（Apple-新）")

    def test_new_product_without_code(self):
        product, created = self.env["qa.doc.batch"].resolve_product("某个客户专供香精")
        self.assertTrue(created)
        self.assertEqual(product.name, "某个客户专供香精")
        self.assertFalse(product.default_code)

    def test_empty_is_rejected(self):
        with self.assertRaises(UserError):
            self.env["qa.doc.batch"].resolve_product("   ")
