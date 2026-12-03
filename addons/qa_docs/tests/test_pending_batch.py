from odoo.tests.common import TransactionCase


class TestPendingBatches(TransactionCase):
    """「还没开单的批次」：认领列表里有它；开了单就消失。"""

    def setUp(self):
        super().setUp()
        self.product = self.env["product.product"].create(
            {"name": "待开单测试产品", "default_code": "HU-99008-1"}
        )

    def _batch(self, lot, batch_type="capsule"):
        return self.env["qa.batch"].create(
            {
                "batch_type": batch_type,
                "product_id": self.product.id,
                "lot_no": lot,
                "production_date": "2026-12-01",
                "state": "running",
            }
        )

    def test_capsule_batch_without_work_is_pending(self):
        batch = self._batch("261201-001")
        pending = self.env["qa.doc.batch"].pending_batches()
        self.assertIn(batch, pending)

    def test_batch_disappears_after_claiming(self):
        batch = self._batch("261201-002")
        self.env["qa.doc.batch"].create({"batch_id": batch.id})
        self.assertNotIn(batch, self.env["qa.doc.batch"].pending_batches())

    def test_non_capsule_batches_are_not_listed(self):
        flavor = self._batch("261201-003", batch_type="flavor")
        self.assertNotIn(flavor, self.env["qa.doc.batch"].pending_batches())
