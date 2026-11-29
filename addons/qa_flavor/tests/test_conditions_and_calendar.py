
from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes


class TestConditionsAndCalendar(TransactionCase):
    """核对意见 ③：一个样品两项温度；生产日按上海本地日，不按 UTC 截日；18:00 排表口径。"""

    def setUp(self):
        super().setUp()
        self.product = self.env["product.product"].create({"name": "香精 X", "default_code": "SS-T1"})
        self.batch = self.env["qa.batch"].create(
            {
                "batch_type": "flavor",
                "product_id": self.product.id,
                "lot_no": "L-1",
                "production_date": "2026-11-26",
            }
        )
        self.test = self.env["qa.test"].create({"batch_id": self.batch.id, "test_type": "incoming"})

    def test_two_temperatures_on_one_sample(self):
        self.test.write_values(
            [
                {
                    "sequence": 1,
                    "measure_code": "fla.refractive_index",
                    "value_num": 1.4676,
                    "condition_num": 20.0,
                    "condition_unit": "℃",
                },
                {
                    "sequence": 1,
                    "measure_code": "fla.density",
                    "value_num": 1.0500,
                    "condition_num": 25.0,
                    "condition_unit": "℃",
                },
            ]
        )
        values = self.test.line_ids.value_ids
        self.assertEqual(len(values), 2)
        refr = values.filtered(lambda v: v.measure_code == "fla.refractive_index")
        dens = values.filtered(lambda v: v.measure_code == "fla.density")
        self.assertAlmostEqual(refr.condition_num, 20.0)
        self.assertAlmostEqual(dens.condition_num, 25.0)
        self.assertAlmostEqual(refr.value_num, 1.4676)

    def test_production_business_date_wins_over_utc(self):
        source = self.env["qa.fla.source"].create(
            {
                "name": "车间台账",
                "kind": "workshop_ledger",
                "attachment_id": self.env["ir.attachment"].create(
                    {"name": "w.xlsx", "raw": BinaryBytes(b"w", filename="w.xlsx")}
                ).id,
                "file_name": "w.xlsx",
                "file_sha256": "sha-ws",
            }
        )
        production = self.env["qa.fla.production"].create(
            {
                "source_id": source.id,
                "flavor_code": "SS-T2",
                "lot_no": "2026112308",
                "business_date": "2026-11-26",
                # UTC 2026-11-25 16:30 = 上海 11-26 00:30
                "produced_at": "2026-11-25 16:30:00",
            }
        )
        self.assertEqual(str(production.batch_id.production_date), "2026-11-26")

    def test_due_business_date_cutoff(self):
        source = self.env["qa.fla.source"].create(
            {
                "name": "车间台账2",
                "kind": "workshop_ledger",
                "attachment_id": self.env["ir.attachment"].create(
                    {"name": "w2.xlsx", "raw": BinaryBytes(b"w2", filename="w2.xlsx")}
                ).id,
                "file_name": "w2.xlsx",
                "file_sha256": "sha-ws2",
            }
        )
        before = self.env["qa.fla.production"].create(
            {
                "source_id": source.id,
                "flavor_code": "SS-T3",
                "lot_no": "D-1",
                "produced_at": "2026-11-25 08:00:00",  # 上海 16:00
                "due_at": "2026-11-25 08:55:00",  # 上海 16:55
            }
        )
        after = self.env["qa.fla.production"].create(
            {
                "source_id": source.id,
                "flavor_code": "SS-T4",
                "lot_no": "D-2",
                "produced_at": "2026-11-25 10:01:00",  # 上海 18:01
                "due_at": "2026-11-25 10:01:00",
            }
        )
        self.assertEqual(str(before.due_business_date), "2026-11-25")
        self.assertEqual(str(after.due_business_date), "2026-11-26")
