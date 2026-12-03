from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes


class TestThreeDepartments(TransactionCase):
    """三部门联调：香精车间登记 / 胶囊订单 / 资料部 CoA / 共享事件。

    只通过公开模型与公开服务断言，不直接读写 SQL，不依赖各模块内部实现。
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env["product.product"].create(
            {"name": "联调胶囊", "default_code": "TB-INT-0001"}
        )
        cls.flavor_source = cls.env["qa.fla.source"].create(
            {
                "name": "联调车间台账",
                "kind": "workshop_ledger",
                "attachment_id": cls.env["ir.attachment"]
                .create(
                    {
                        "name": "int.xlsx",
                        "raw": BinaryBytes(b"int", filename="int.xlsx"),
                    }
                )
                .id,
                "file_name": "int.xlsx",
                "file_sha256": "sha-int-001",
            }
        )
        cls.spec = cls.env["qa.spec"].create(
            {
                "customer_name": "联调客户",
                "order_diameter": 2.8,
                "pressure_text": "14±5N≥95%",
                "ratio_text": "44.5±2.0",
                "min_particles": 87000,
            }
        )

    def _flavor_production(self, lot_no="FL-INT-001", flavor_code="SS-INT-886"):
        return self.env["qa.fla.production"].create(
            {
                "source_id": self.flavor_source.id,
                "flavor_code": flavor_code,
                "flavor_name": "联调香精",
                "lot_no": lot_no,
                "produced_at": "2026-11-01 08:00:00",
                "quantity": 20.0,
            }
        )

    def _capsule_order(self, capsule_code="TB-INT-0001", flavor_code="SS-INT-886"):
        order = self.env["qa.cap.order"].create(
            {
                "customer_name": "联调客户",
                "capsule_code": capsule_code,
                "capsule_name": "联调胶囊",
                "capsule_type": "product",
                "qty": 500,
                "diameter": 2.8,
                "flavor_code": flavor_code,
                "color_requirement": "磨砂紫色",
                "sampling_object": "workshop3",
                "production_date": "2026-12-01",
            }
        )
        order.action_confirm()
        order.action_create_batch()
        return order

    def test_flavor_and_capsule_meet_on_shared_batch_kernel(self):
        """香精批次与胶囊批次都落在 qa.batch；胶囊批次引用香精编号。"""
        production = self._flavor_production()
        flavor_batch = production.batch_id
        self.assertEqual(flavor_batch.batch_type, "flavor")
        self.assertEqual(flavor_batch.lot_no, "FL-INT-001")
        self.assertEqual(flavor_batch.product_id.default_code, "SS-INT-886")

        order = self._capsule_order()
        capsule_batch = order.batch_id
        self.assertEqual(capsule_batch.batch_type, "capsule")
        self.assertEqual(capsule_batch.product_id, self.product)
        self.assertEqual(capsule_batch.flavor_code, "SS-INT-886")
        self.assertEqual(capsule_batch.order_id, order)
        self.assertEqual(capsule_batch.qty, 500)

        # 香精模块的公开只读服务，胶囊/资料部可直接消费
        rows = self.env["qa.fla.production"].ledger_summary("SS-INT-886")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["batch_id"], flavor_batch.id)
        self.assertEqual(rows[0]["lot_no"], "FL-INT-001")

    def test_capsule_batch_is_readable_from_docs_and_can_be_issued(self):
        """胶囊建批 → 放行 → 资料部挂批次出 CoA → 判定汇总 → 签发。"""
        order = self._capsule_order()
        batch = order.batch_id
        batch.action_release()
        self.assertEqual(batch.state, "released")

        doc = self.env["qa.doc.document"].create(
            {
                "doc_type": "coa",
                "product_id": batch.product_id.id,
                "batch_id": batch.id,
                "entity_key": batch.name,
                "variant": "customer",
            }
        )
        Check = self.env["qa.doc.check"]
        Check.create(
            {
                "name": "压破力",
                "document_id": doc.id,
                "object_kind": "measure",
                "measure_code": "cap.pressure",
                "limit_min": 12.0,
                "limit_max": 22.0,
                "measured_num": 17.51,
                "result": "pass",
            }
        )
        Check.create(
            {
                "name": "压缩比",
                "document_id": doc.id,
                "object_kind": "measure",
                "measure_code": "cap.ratio",
                "limit_min": 40.0,
                "limit_max": 50.0,
                "measured_num": 44.5,
                "result": "pass",
            }
        )

        summary = self.env["qa.doc.check.summary"].search(
            [("document_id", "=", doc.id)]
        )
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary.total_count, 2)
        self.assertEqual(summary.tested_count, 2)
        self.assertEqual(summary.pass_count, 2)
        self.assertEqual(summary.pending_count, 0)

        doc.signer_name = "联调签发人"
        doc.action_issue()
        self.assertEqual(doc.state, "issued")
        self.assertEqual(doc.batch_id.state, "released")
        self.assertEqual(doc.issue_count, 1)

    def test_batch_created_events_from_both_departments_dispatch(self):
        """两个部门各建一个批次，共享 outbox 都能投递。"""
        production = self._flavor_production()
        order = self._capsule_order()
        batch_ids = [production.batch_id.id, order.batch_id.id]

        events = self.env["plat.event"].search(
            [
                ("event_type", "=", "qa.batch.created"),
                ("aggregate_id", "in", batch_ids),
            ]
        )
        self.assertEqual(len(events), 2)
        self.assertEqual(set(events.mapped("state")), {"pending"})

        self.env["plat.event"].dispatch_pending(limit=500)
        self.assertEqual(set(events.mapped("state")), {"dispatched"})

    def test_three_module_groups_and_models_are_installed(self):
        """联调前提：三个部门模块都装在同一库，公开组与模型可用。"""
        for xmlid in (
            "qa_docs.group_docs_user",
            "qa_flavor.group_flavor_user",
            "qa_base.group_qa_user",
        ):
            self.assertTrue(self.env.ref(xmlid))
        for model in (
            "qa.batch",
            "qa.fla.production",
            "qa.cap.order",
            "qa.doc.document",
        ):
            self.assertIn(model, self.env)
