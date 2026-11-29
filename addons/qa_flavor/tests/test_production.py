from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes


class TestFlavorProduction(TransactionCase):
    """车间登记 1:1 内核批次；批次唯一键；标样号唯一；依据 adopted 唯一。"""

    def setUp(self):
        super().setUp()
        self.source = self.env["qa.fla.source"].create(
            {
                "name": "车间台账 20261120",
                "kind": "workshop_ledger",
                "attachment_id": self.env["ir.attachment"]
                .create({"name": "l.xlsx", "raw": BinaryBytes(b"x", filename="l.xlsx")})
                .id,
                "file_name": "l.xlsx",
                "file_sha256": "sha-prod",
            }
        )

    def _production(self, lot_no="FL-001", code="SS-100886"):
        return self.env["qa.fla.production"].create(
            {
                "source_id": self.source.id,
                "flavor_code": code,
                "flavor_name": "Grape Mint",
                "lot_no": lot_no,
                "produced_at": "2026-11-01 08:00:00",
                "quantity": 20.0,
            }
        )

    def test_auto_creates_flavor_batch(self):
        production = self._production()
        self.assertTrue(production.batch_id)
        self.assertEqual(production.batch_id.batch_type, "flavor")
        self.assertEqual(production.batch_id.lot_no, "FL-001")
        self.assertEqual(str(production.batch_id.production_date), "2026-11-01")

    def test_one_production_per_batch(self):
        production = self._production()
        with self.assertRaises(Exception), self.env.cr.savepoint():
            self.env["qa.fla.production"].create(
                {
                    "source_id": self.source.id,
                    "batch_id": production.batch_id.id,
                    "flavor_code": "SS-100886",
                    "lot_no": "FL-001",
                    "produced_at": "2026-11-01 08:00:00",
                }
            )

    def test_same_lot_reuses_batch_but_row_is_1_to_1(self):
        """同一香精批次只允许一条车间登记（1:1）：重复登记应被拒绝，而不是建第二个批次。"""
        first = self._production()
        with self.assertRaises(Exception), self.env.cr.savepoint():
            self._production()
        self.assertEqual(self.env["qa.batch"].search_count([("batch_type", "=", "flavor")]), 1)
        self.assertTrue(first.batch_id)

    def test_standard_no_unique(self):
        vals = {
            "name": "SS-0001",
            "material_name": "月桂酸",
            "production_date": "2026-01-01",
        }
        self.env["qa.fla.standard"].create(vals)
        with self.assertRaises(Exception), self.env.cr.savepoint():
            self.env["qa.fla.standard"].create(vals)

    def test_basis_only_one_adopted(self):
        material = self.env["qa.fla.material"].create({"code": "M-1", "name": "月桂酸"})
        incoming = self.env["qa.fla.incoming"].create(
            {"material_id": material.id, "material_name": "月桂酸", "material_form": "solid"}
        )
        measure = self.env["qa.measure"].search([("code", "=", "fla.density")], limit=1)
        Basis = self.env["qa.fla.incoming.basis"]
        basis = Basis.create(
            {
                "incoming_id": incoming.id,
                "measure_id": measure.id,
                "basis_kind": "limit_range",
                "source_id": self.source.id,
                "raw_value": "1.040-1.060",
                "state": "adopted",
            }
        )
        self.assertEqual(basis.state, "adopted")
        with self.assertRaises(Exception), self.env.cr.savepoint():
            Basis.create(
                {
                    "incoming_id": incoming.id,
                    "measure_id": measure.id,
                    "basis_kind": "limit_range",
                    "source_id": self.source.id,
                    "raw_value": "1.050-1.070",
                    "state": "adopted",
                    "revision": 2,
                }
            )
