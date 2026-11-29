from odoo.tests.common import TransactionCase


class TestImagePreview(TransactionCase):
    def _wizard(self, code, rows):
        return self.env["qa.cap.image.import"].create(
            {
                "code": code,
                "name": "Blueberry",
                "flavor": "SS-9001",
                "prod_date": "2026-12-01",
                "lot_no": "20261201",
                "qty_kg": 10,
                "state": "preview",
                "line_ids": [
                    (0, 0, {"sequence": i, "pressure": p, "diameter": 2.85, "indentation": 1.3, "ratio": 45.0})
                    for i, p in enumerate(rows, 1)
                ],
            }
        )

    def test_confirm_creates_test(self):
        wizard = self._wizard("TB-IMG-1", [1.5] * 50)
        wizard.action_confirm()
        order = self.env["qa.cap.order"].search([("capsule_code", "=", "TB-IMG-1")], limit=1)
        self.assertTrue(order)
        self.assertTrue(order.batch_id)
        self.assertEqual(len(order.test_ids), 1)
        self.assertEqual(len(order.test_ids.line_ids), 50)
        self.assertEqual(wizard.state, "done")

    def test_compare_accuracy(self):
        order = self.env["qa.cap.order"].create(
            {"customer_name": "C", "capsule_code": "TB-IMG-2", "production_date": "2026-12-01"}
        )
        order.action_create_batch()
        test = self.env["qa.test"].create({"batch_id": order.batch_id.id, "group_no": 1})
        test.write(
            {
                "line_ids": [
                    (0, 0, {"sequence": i, "pressure": 1.5, "diameter": 2.85, "indentation": 1.3, "ratio": 45.0})
                    for i in range(1, 51)
                ]
            }
        )
        wizard = self._wizard("TB-IMG-2", [1.5] * 50)
        wizard.truth_test_id = test.id
        wizard.action_compare()
        self.assertIn("100.0%", wizard.log)
