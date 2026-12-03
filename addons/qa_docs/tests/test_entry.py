from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase


class TestDocsEntry(TransactionCase):
    """商品入口：从产品表单进入事实录入（20.0.1.6.0）。

    口径：值由使用者录入（docs/contracts/events.md §3.2），入口只给默认商品与业务键。
    """

    def setUp(self):
        super().setUp()
        self.product = self.env["product.template"].create(
            {"name": "入口测试产品", "default_code": "ENTRY-T1"}
        )

    def test_entry_action_by_product(self):
        action = self.product.action_open_qa_doc_facts()
        self.assertEqual(action["res_model"], "qa.doc.fact")
        self.assertEqual(action["view_mode"], "list,form")
        self.assertEqual(
            action["domain"], [("product_id.product_tmpl_id", "=", self.product.id)]
        )
        self.assertEqual(action["context"]["default_entity_type"], "product")
        self.assertEqual(action["context"]["default_entity_key"], "ENTRY-T1")
        # 单变体商品要带上具体 variant，新建时才不会丢关联
        self.assertEqual(
            action["context"]["default_product_id"],
            self.product.product_variant_id.id,
        )

    def test_fact_count_by_product(self):
        self.assertEqual(self.product.qa_doc_fact_count, 0)
        self.env["qa.doc.fact"].create(
            {
                "entity_type": "product",
                "entity_key": "ENTRY-T1",
                "product_id": self.product.product_variant_id.id,
                "field_code": "F01",
                "value_text": "入口测试产品",
            }
        )
        self.product.invalidate_recordset(["qa_doc_fact_count"])
        self.assertEqual(self.product.qa_doc_fact_count, 1)

    def test_other_department_cannot_read(self):
        """非资料组（如公开用户）拿到的是 0，且点入口被拒，不能抛权限栈。"""
        public = self.env.ref("base.public_user")
        tmpl = self.product.with_user(public)
        self.assertEqual(tmpl.qa_doc_fact_count, 0)
        with self.assertRaises(AccessError):
            tmpl.action_open_qa_doc_facts()
