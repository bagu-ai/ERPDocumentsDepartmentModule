from odoo.tests.common import TransactionCase


class TestEventOutbox(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env["product.product"].create({"name": "Event Capsule"})

    def test_batch_created_emits_event(self):
        batch = self.env["qa.batch"].create(
            {"product_id": self.product.id, "lot_no": "LOT-EVT"}
        )
        event = self.env["plat.event"].search(
            [("event_type", "=", "qa.batch.created"), ("aggregate_id", "=", batch.id)]
        )
        self.assertEqual(len(event), 1)
        self.assertEqual(event.state, "pending")
        self.assertEqual(event.idempotency_key, batch.name)

    def test_dispatch_marks_event(self):
        self.env["qa.batch"].create(
            {"product_id": self.product.id, "lot_no": "LOT-DISP"}
        )
        self.env["plat.event"].dispatch_pending(limit=100)
        self.assertFalse(
            self.env["plat.event"].search(
                [("event_type", "=", "qa.batch.created"), ("state", "=", "pending")]
            )
        )
