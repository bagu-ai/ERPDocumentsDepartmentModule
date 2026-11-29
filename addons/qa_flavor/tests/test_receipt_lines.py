from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes


class TestReceiptLines(TransactionCase):
    """核对意见 ①：一单多行不冲突；单头发一个号，行按（单头, 行号）唯一。"""

    def setUp(self):
        super().setUp()
        self.source = self.env["qa.fla.source"].create(
            {
                "name": "报检单 20261123",
                "kind": "incoming_report",
                "attachment_id": self.env["ir.attachment"]
                .create({"name": "r.xlsx", "raw": BinaryBytes(b"r", filename="r.xlsx")})
                .id,
                "file_name": "r.xlsx",
                "file_sha256": "sha-receipt",
            }
        )

    def _line(self, line_no=None, key="doc-20261123", **kw):
        vals = {
            "receipt_key": key,
            "source_id": self.source.id,
            "material_name": "月桂酸",
            "material_form": "solid",
            "lot_no": "L-1",
        }
        if line_no is not None:
            vals["line_no"] = line_no
        vals.update(kw)
        return self.env["qa.fla.incoming"].create(vals)

    def test_ten_lines_one_receipt(self):
        for _ in range(10):
            self._line()
        receipts = self.env["qa.fla.receipt"].search([])
        self.assertEqual(len(receipts), 1)
        self.assertEqual(len(receipts.line_ids), 10)
        self.assertEqual(sorted(receipts.line_ids.mapped("line_no")), list(range(1, 11)))
        self.assertEqual(receipts.line_ids.mapped("receipt_no"), [receipts.receipt_no] * 10)
        self.assertEqual(len(set(receipts.line_ids.mapped("name"))), 10)

    def test_line_no_unique_in_receipt(self):
        receipt = self.env["qa.fla.receipt"].create({})
        self._line(line_no=1, receipt_id=receipt.id)
        with self.assertRaises(Exception), self.env.cr.savepoint():
            self._line(line_no=1, receipt_id=receipt.id)

    def test_origin_receipt_no_kept(self):
        receipt = self.env["qa.fla.receipt"].create({"origin_receipt_no": "无号单-纸-01"})
        self._line(receipt_id=receipt.id, line_no=1)
        self.assertEqual(receipt.origin_receipt_no, "无号单-纸-01")
        self.assertTrue(receipt.receipt_no.startswith("FLA/IN/"))

    def test_form_unknown_allowed_on_draft(self):
        line = self._line(material_form="unknown")
        self.assertEqual(line.state, "draft")
        self.assertFalse(line.form_confirmed)
