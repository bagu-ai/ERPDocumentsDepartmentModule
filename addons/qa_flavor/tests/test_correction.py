from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes


class TestCorrection(TransactionCase):
    """核对意见 ④：录错批号保留原件行/原值/正确批次/依据/确认人。"""

    def test_correction_keeps_original_lot(self):
        source = self.env["qa.fla.source"].create(
            {
                "name": "车间台账",
                "kind": "workshop_ledger",
                "attachment_id": self.env["ir.attachment"]
                .create({"name": "c.xlsx", "raw": BinaryBytes(b"c", filename="c.xlsx")})
                .id,
                "file_name": "c.xlsx",
                "file_sha256": "sha-corr",
            }
        )
        wrong = self.env["qa.fla.production"].create(
            {
                "source_id": source.id,
                "flavor_code": "SS-C1",
                "lot_no": "20261123080",
                "source_line_ref": "台账!A19094",
                "produced_at": "2026-11-25 08:00:00",
            }
        )
        right_batch = self.env["qa.batch"].create(
            {
                "batch_type": "flavor",
                "product_id": wrong.batch_id.product_id.id,
                "lot_no": "2026112308",
                "production_date": "2026-11-25",
            }
        )
        wrong.write(
            {"corrected_batch_id": right_batch.id, "correction_reason": "台账录错一位批号"}
        )
        wrong.action_apply_correction()
        self.assertEqual(wrong.original_lot_no, "20261123080")
        self.assertEqual(wrong.original_row_ref, "台账!A19094")
        self.assertEqual(wrong.batch_id, right_batch)
        self.assertEqual(wrong.lot_no, "2026112308")
        self.assertTrue(wrong.correction_by)
        self.assertTrue(wrong.correction_at)
