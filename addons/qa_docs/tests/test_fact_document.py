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
        self.assertTrue(customer.fact_no.startswith("FCT/"))
        self.assertNotEqual(customer.fact_no, customs.fact_no)
        self.assertEqual(
            self.env["qa.doc.fact"].search_count(
                [
                    ("entity_type", "=", "product"),
                    ("entity_key", "=", "HU-72164-2"),
                    ("field_code", "=", "F25"),
                ]
            ),
            2,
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
        Alias.create({"product_id": self.product.id, "system": "tb", "code": "TB-TEST-0001"})
        Alias.create({"product_id": self.product.id, "system": "hu", "code": "HU-TEST-0001"})
        self.assertEqual(Alias.search_count([("product_id", "=", self.product.id)]), 2)
        with self.assertRaises(Exception), self.env.cr.savepoint():
            Alias.create(
                {"product_id": self.product.id, "system": "tb", "code": "TB-TEST-0001"}
            )

    def test_na_issue_requires_reason_and_approval(self):
        doc = self.env["qa.doc.document"].create(
            {"doc_type": "coa", "product_id": self.product.id}
        )
        check = self.env["qa.doc.check"].create(
            {
                "name": "需氧菌",
                "document_id": doc.id,
                "result": "na",
                "null_reason": "not_provided",
            }
        )
        with self.assertRaises(Exception), self.env.cr.savepoint():
            doc.action_issue()
        check.write({"reason": "客户未要求"})
        with self.assertRaises(Exception), self.env.cr.savepoint():
            doc.action_issue()
        check.action_approve()
        doc.signer_name = "测试签发人"
        doc.action_issue()
        self.assertEqual(doc.state, "issued")
        self.assertTrue(doc.first_issued_on)
        self.assertEqual(doc.issue_count, 1)
        self.assertEqual(doc.signer_name, "测试签发人")
        self.assertTrue(doc.signed_at)

    def test_issue_requires_signer(self):
        doc = self.env["qa.doc.document"].create(
            {"doc_type": "coa", "product_id": self.product.id}
        )
        self.env["qa.doc.check"].create(
            {
                "name": "压破力",
                "document_id": doc.id,
                "result": "pass",
                "limit_text": "12.00-22.00",
                "measured_num": 17.51,
            }
        )
        with self.assertRaises(Exception), self.env.cr.savepoint():
            doc.action_issue()
        doc.signer_name = "外部签发人"
        doc.action_issue()
        self.assertEqual(doc.signer_name, "外部签发人")
        self.assertTrue(doc.signed_at)

    def test_reissue_creates_next_revision_and_voids_old(self):
        doc = self.env["qa.doc.document"].create(
            {"doc_type": "coa", "product_id": self.product.id}
        )
        self.env["qa.doc.check"].create(
            {
                "name": "压破力",
                "document_id": doc.id,
                "result": "pass",
                "limit_text": "12.00-22.00",
                "measured_num": 17.51,
            }
        )
        doc.signer_name = "测试签发人"
        doc.action_issue()
        action = doc.action_reissue()
        new = self.env["qa.doc.document"].browse(action["res_id"])
        self.assertEqual(new.revision, 2)
        self.assertEqual(new.supersedes_id, doc)
        self.assertEqual(new.state, "draft")
        self.assertEqual(new.first_issued_on, doc.first_issued_on)
        self.assertEqual(new.issue_count, doc.issue_count)
        self.assertEqual(doc.state, "void")

    def test_check_summary_view(self):
        doc = self.env["qa.doc.document"].create(
            {"doc_type": "coa", "product_id": self.product.id}
        )
        Check = self.env["qa.doc.check"]
        Check.create(
            {
                "name": "压破力",
                "document_id": doc.id,
                "result": "pass",
                "limit_text": "12.00-22.00",
                "measured_num": 17.51,
            }
        )
        Check.create(
            {
                "name": "铅",
                "document_id": doc.id,
                "result": "pending",
                "null_reason": "not_provided",
            }
        )
        summary = self.env["qa.doc.check.summary"].search(
            [("document_id", "=", doc.id)]
        )
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary.total_count, 2)
        self.assertEqual(summary.tested_count, 1)
        self.assertEqual(summary.pending_count, 1)
        self.assertIn("待核", summary.summary_text)

    def test_add_field_without_schema_change(self):
        """新增字段只加注册表 + 事实 + 投影，不改表结构。"""
        field = self.env["qa.doc.field"].create(
            {
                "code": "F99_TEST",
                "name": "测试新增字段",
                "data_type": "number",
                "unit": "N",
                "entity_scope": "test",
                "owner": "资料部",
            }
        )
        fact = self._fact(
            field_code=field.code,
            entity_type="test",
            entity_key="test-key",
            value_num=1.23,
        )
        projection = self.env["qa.doc.projection"].create(
            {
                "doc_type": "other",
                "anchor_part": "测试区",
                "anchor_field": "F99",
                "source_kind": "fact",
                "field_code": field.code,
            }
        )
        self.assertEqual(fact.field_code, "F99_TEST")
        self.assertEqual(projection.field_code, "F99_TEST")
        self.assertEqual(field.data_type, "number")

    def test_unregistered_field_rejected(self):
        with self.assertRaises(Exception), self.env.cr.savepoint():
            self._fact(field_code="F_UNKNOWN")

    def test_add_document_template_without_schema_change(self):
        """新增模板/投影/文档实例，不改表结构。"""
        template = self.env["qa.doc.template"].create(
            {
                "name": "测试模板",
                "doc_type": "other",
                "version": "v-test",
                "anchor_schema": {"sections": ["测试区"]},
            }
        )
        self.env["qa.doc.projection"].create(
            {
                "doc_type": "other",
                "anchor_part": "测试区",
                "anchor_field": "F25",
                "source_kind": "fact",
                "field_code": "F25",
                "template_id": template.id,
            }
        )
        doc = self.env["qa.doc.document"].create(
            {
                "doc_type": "other",
                "product_id": self.product.id,
                "entity_key": "HU-72164-2",
                "variant": "none",
                "template_id": template.id,
            }
        )
        self.env["qa.doc.check"].create(
            {
                "name": "压破力",
                "document_id": doc.id,
                "result": "pass",
                "limit_text": "12.00-22.00",
                "measured_num": 17.51,
            }
        )
        doc.signer_name = "测试签发人"
        doc.action_issue()
        self.assertEqual(doc.state, "issued")
        self.assertEqual(doc.template_id, template)
