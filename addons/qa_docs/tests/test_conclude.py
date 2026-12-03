from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


class TestConclude(TransactionCase):
    """定论：五步走完（完成或跳过）才允许收口，少一步就报哪一步。"""

    def setUp(self):
        super().setUp()
        product = self.env["product.product"].create(
            {"name": "定论测试产品", "default_code": "HU-99009-1"}
        )
        batch = self.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": product.id,
                "lot_no": "261204-001",
                "production_date": "2026-12-04",
                "state": "running",
            }
        )
        self.work = self.env["qa.doc.batch"].create({"batch_id": batch.id})

    def test_blocked_until_all_steps_touched(self):
        with self.assertRaises(UserError) as ctx:
            self.work.conclude()
        self.assertIn("不能定论", str(ctx.exception))
        self.assertIn("① 成分表与核对", str(ctx.exception))

    def test_all_done(self):
        for step in self.work.step_ids:
            step.write({"state": "done"})
        got = self.work.conclude()
        self.assertEqual(got["state"], "done")
        self.assertEqual(got["steps"], 5)

    def test_skip_counts_as_done(self):
        for step in self.work.step_ids:
            step.write({"state": "skip" if step.code in ("msds", "coa", "tds") else "done"})
        got = self.work.conclude()
        self.assertEqual(got["state"], "done")
