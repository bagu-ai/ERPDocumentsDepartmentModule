from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


class TestCapsuleOrder(TransactionCase):
    def test_order_to_batch(self):
        self.env["qa.spec"].create(
            {
                "customer_name": "迪拜-Amry",
                "order_diameter": 2.8,
                "pressure_text": "14±5N≥95%",
                "ratio_text": "44.5±2.0",
                "min_particles": 87000,
            }
        )
        order = self.env["qa.cap.order"].create(
            {
                "customer_name": "迪拜-Amry",
                "capsule_code": "TB-9001",
                "capsule_name": "Grape Mint",
                "capsule_type": "product",
                "qty": 500,
                "diameter": 2.8,
                "flavor_code": "SS-9001",
                "color_requirement": "磨砂紫色",
                "sampling_object": "workshop3",
                "production_date": "2026-12-01",
                "note": "测试",
            }
        )
        self.assertEqual(order.state, "draft")
        order.action_confirm()
        self.assertEqual(order.state, "pending")
        order.action_create_batch()
        self.assertTrue(order.batch_id)
        self.assertEqual(order.state, "batched")
        batch = order.batch_id
        self.assertEqual(batch.capsule_code, "TB-9001")
        self.assertEqual(batch.flavor_code, "SS-9001")
        self.assertEqual(batch.order_id, order)
        self.assertEqual(batch.qty, 500)
        self.assertEqual(str(batch.production_date), "2026-12-01")
        self.assertEqual(batch.sampling_object, "三车间")
        self.assertEqual(batch.pressure_text, "14±5N≥95%")
        self.assertEqual(batch.ratio_text, "44.5±2.0")
        self.assertEqual(batch.min_particles, 87000)
        with self.assertRaises(UserError):
            order.action_create_batch()
