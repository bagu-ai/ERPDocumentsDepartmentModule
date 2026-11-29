from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes


class TestCutoffAndStandard(TransactionCase):
    """2026-11-28 签认：18:00 整归当天；排待检按陈化时间；每笔来料走标样。"""

    def setUp(self):
        super().setUp()
        self.source = self.env["qa.fla.source"].create(
            {
                "name": "车间台账",
                "kind": "workshop_ledger",
                "attachment_id": self.env["ir.attachment"]
                .create({"name": "l.xlsx", "raw": BinaryBytes(b"x", filename="l.xlsx")})
                .id,
                "file_name": "l.xlsx",
                "file_sha256": "sha-cutoff",
            }
        )

    def _production(self, code, lot, produced_at, source_due_at=None, due_at=None):
        return self.env["qa.fla.production"].create(
            {
                "source_id": self.source.id,
                "flavor_code": code,
                "lot_no": lot,
                "produced_at": produced_at,
                "source_due_at": source_due_at or False,
                "due_at": due_at or False,
            }
        )

    def test_cutoff_boundaries(self):
        # 上海 17:59 / 18:00 / 18:01 = UTC 09:59 / 10:00 / 10:01
        before = self._production("SS-B1", "L-B1", "2026-11-25 10:00:00", source_due_at="2026-11-25 09:59:00")
        exact = self._production("SS-B2", "L-B2", "2026-11-25 10:00:00", source_due_at="2026-11-25 10:00:00")
        after = self._production("SS-B3", "L-B3", "2026-11-25 10:00:00", source_due_at="2026-11-25 10:01:00")
        self.assertEqual(str(before.due_business_date), "2026-11-25")
        self.assertEqual(str(exact.due_business_date), "2026-11-25")
        self.assertEqual(str(after.due_business_date), "2026-11-26")

    def test_due_uses_aging_time(self):
        # 投料早上 08:00（UTC 00:00），陈化到 18:01 → 次日
        rec = self._production(
            "SS-A1", "L-A1", "2026-11-25 00:00:00", source_due_at="2026-11-25 10:01:00"
        )
        self.assertEqual(str(rec.due_business_date), "2026-11-26")

    def test_incoming_requires_standard(self):
        incoming = self.env["qa.fla.incoming"].create(
            {"material_name": "月桂酸", "material_form": "solid", "lot_no": "L-1"}
        )
        with self.assertRaises(Exception), self.env.cr.savepoint():
            incoming.write({"state": "submitted"})
        incoming.write({"standard_waived": True, "waive_reason": "外购免出"})
        incoming.write({"state": "submitted"})
        self.assertEqual(incoming.state, "submitted")


class TestFlavorLedgerRead(TransactionCase):
    """香精台账由香精模块提供，胶囊模块调用（只读）。"""

    def setUp(self):
        super().setUp()
        self.source = self.env["qa.fla.source"].create(
            {
                "name": "车间台账2",
                "kind": "workshop_ledger",
                "attachment_id": self.env["ir.attachment"]
                .create({"name": "l2.xlsx", "raw": BinaryBytes(b"y", filename="l2.xlsx")})
                .id,
                "file_name": "l2.xlsx",
                "file_sha256": "sha-ledger-read",
            }
        )
        self.production = self.env["qa.fla.production"].create(
            {
                "source_id": self.source.id,
                "flavor_code": "SS-101503",
                "flavor_name": "薄荷",
                "lot_no": "2026112308",
                "produced_at": "2026-11-25 09:30:00",
                "business_date": "2026-11-26",
            }
        )
        self.test = self.env["qa.test"].create(
            {"batch_id": self.production.batch_id.id, "test_type": "incoming"}
        )
        self.test.write_values(
            [
                {
                    "sequence": 1,
                    "measure_code": "fla.refractive_index",
                    "value_num": 1.4676,
                    "condition_num": 20.0,
                    "condition_unit": "℃",
                }
            ]
        )
        self.production.test_id = self.test.id

    def test_ledger_summary_has_values_and_conditions(self):
        rows = self.env["qa.fla.production"].ledger_summary("SS-101503")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["lot_no"], "2026112308")
        self.assertEqual(row["batch_name"], self.production.batch_name)
        value = row["values"]["fla.refractive_index"]
        self.assertAlmostEqual(value["value_num"], 1.4676)
        self.assertAlmostEqual(value["condition_num"], 20.0)
        self.assertEqual(row["test_state"], "in_progress")

    def test_capsule_calls_flavor_ledger(self):
        product = self.env["product.product"].create({"name": "Capsule", "default_code": "TB-L1"})
        capsule = self.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": product.id,
                "capsule_code": "TB-L1",
                "lot_no": "C-1",
                "production_date": "2026-11-26",
                "flavor_code": "SS-101503",
            }
        )
        rows = capsule.get_flavor_ledger_info()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["lot_no"], "2026112308")
        action = capsule.action_open_flavor_ledger()
        self.assertEqual(action["res_model"], "qa.fla.production")
        self.assertIn(("flavor_code", "=", "SS-101503"), action["domain"])

    def test_find_by_ledger_shapes(self):
        Incoming = self.env["qa.fla.incoming"]
        none = Incoming.find_by_ledger(self.source.id, "Sheet1", 2209)
        self.assertEqual(none["status"], "none")
        incoming = Incoming.create(
            {
                "source_id": self.source.id,
                "reference_source_id": self.source.id,
                "material_name": "乙酸香芹酯",
                "material_form": "liquid",
                "lot_no": "231102",
                "arrival_sheet": "检测数据",
                "arrival_row": 2209,
                "standard_waived": True,
                "waive_reason": "首笔",
            }
        )
        matched = Incoming.find_by_ledger(self.source.id, "检测数据", 2209)
        self.assertEqual(matched["status"], "matched")
        self.assertEqual(matched["lines"][0]["incoming_id"], incoming.id)
        self.assertEqual(matched["lines"][0]["arrival_row"], 2209)
        # 同批号但行号不同 → 冲突候选
        candidate = Incoming.find_by_ledger(self.source.id, "检测数据", 2210, lot_no="231102")
        self.assertEqual(candidate["status"], "conflict_candidate")
        self.assertEqual(len(candidate["candidates"]), 1)
