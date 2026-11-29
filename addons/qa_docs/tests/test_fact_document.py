from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes


class TestDocFactDocument(TransactionCase):
    """事实唯一性（variant 进键）、文档版本/作废、判定 N:N、产品别名。"""

    def setUp(self):
        super().setUp()
        self.source = self.env["qa.doc.source"].create(
            {
                "name": "胶囊检测记录表.jpg",
                "kind": "scan_image",
                "attachment_id": self.env["ir.attachment"]
                .create({"name": "s1.jpg", "raw": BinaryBytes(b"img", filename="s1.jpg")})
                .id,
                "file_name": "s1.jpg",
                "file_sha256": "sha-doc-1",
                "provider": "车间质检",
            }
        )
        self.product = self.env["product.product"].create(
            {"name": "芳香胶囊", "default_code": "TB-71149"}
        )

    def _fact(self, field_code="F25", variant="customer", **kw):
        vals = {
            "entity_type": "product",
            "entity_key": "HU-72164-2",
            "field_code": field_code,
            "value_num": 17.51,
            "unit": "N",
            "variant": variant,
            "source_id": self.source.id,
        }
        vals.update(kw)
        return self.env["qa.doc.fact"].create(vals)

    def test_same_field_two_variants_coexist(self):
        customer = self._fact(variant="customer")
        customs = self._fact(variant="customs")
        self.assertNotEqual(customer, customs)
        self.assertEqual(
            self.env["qa.doc.fact"].search_count([("field_code", "=", "F25")]), 2
        )

    def test_same_field_same_variant_rejected(self):
        self._fact()
        with self.assertRaises(Exception), self.env.cr.savepoint():
            self._fact()

    def test_void_fact_frees_the_key(self):
        fact = self._fact()
        fact.write({"state": "void"})
        again = self._fact()  # 作废后可以重新落一条
        self.assertEqual(again.state, "pending")

    def test_null_reason_kept(self):
        fact = self._fact(value_num=False, null_reason="not_provided", state="confirmed")
        self.assertEqual(fact.null_reason, "not_provided")

    def test_document_revision_and_void(self):
        doc = self.env["qa.doc.document"].create(
            {
                "doc_type": "coa",
                "product_id": self.product.id,
                "entity_key": "HU-72164-2",
                "variant": "customer",
            }
        )
        self.assertTrue(doc.name.startswith("DOC/"))
        doc2 = self.env["qa.doc.document"].create(
            {
                "doc_type": "coa",
                "product_id": self.product.id,
                "entity_key": "HU-72164-2",
                "variant": "customer",
                "revision": 2,
                "supersedes_id": doc.id,
            }
        )
        doc.action_void("换版重发")
        self.assertEqual(doc.state, "void")
        self.assertEqual(doc2.supersedes_id, doc)

    def test_issue_blocked_by_failed_or_technical_check(self):
        doc = self.env["qa.doc.document"].create({"doc_type": "coa", "product_id": self.product.id})
        self.env["qa.doc.check"].create(
            {
                "name": "压破力",
                "document_id": doc.id,
                "result": "fail",
                "limit_text": "12.00-22.00",
                "measured_num": 25.0,
            }
        )
        with self.assertRaises(Exception), self.env.cr.savepoint():
            doc.action_issue()

    def test_one_measurement_two_limits(self):
        doc = self.env["qa.doc.document"].create({"doc_type": "coa", "product_id": self.product.id})
        Check = self.env["qa.doc.check"]
        for code, low, high in [("cap.pressure", 12.0, 22.0), ("cap.ratio", 40.0, 50.0)]:
            Check.create(
                {
                    "name": code,
                    "document_id": doc.id,
                    "object_kind": "measure",
                    "measure_code": code,
                    "limit_min": low,
                    "limit_max": high,
                    "measured_num": 17.51,
                    "result": "pass",
                }
            )
        self.assertEqual(len(doc.check_ids), 2)

    def test_product_alias_systems(self):
        Alias = self.env["plat.product.alias"]
        Alias.create({"product_id": self.product.id, "system": "tb", "code": "TB-71149"})
        Alias.create({"product_id": self.product.id, "system": "hu", "code": "HU-72164-2"})
        self.assertEqual(Alias.search_count([("product_id", "=", self.product.id)]), 2)
        with self.assertRaises(Exception), self.env.cr.savepoint():
            Alias.create({"product_id": self.product.id, "system": "tb", "code": "TB-71149"})
