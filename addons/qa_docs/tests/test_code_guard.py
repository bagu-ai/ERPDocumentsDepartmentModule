# -*- coding: utf-8 -*-
"""页眉编号防呆：编号和产品编号对不上时，生成前就拦住。"""

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

from ..services.docx_writer import naming


class TestCodeGuard(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env["product.product"].create(
            {"name": "防呆测试胶囊", "default_code": "HU-72318-2B"}
        )

        def _make_work(trade_name, lot):
            batch = cls.env["qa.batch"].create({
                "batch_type": "capsule",
                "product_id": cls.product.id,
                "lot_no": lot,
                "production_date": "2026-10-20",
                "state": "running",
            })
            return cls.env["qa.doc.batch"].create({
                "batch_id": batch.id,
                "trade_name": trade_name,
                "flavor_name": "Cherry 香",
                "flavor_code": "SS-90001-1",
                "particle_size": "3.50mm",
                "unit_weight": "21.00±1.50mg",
            })

        cls.good = _make_work("HU-72318-2B", "201026-009")
        cls.bad = _make_work("HIU-72318-20", "201026-010")

    def test_helper_allows_variant_suffix(self):
        self.assertEqual(naming.code_conflict("HU-72164-2", "HU-72164-2B"), "")

    def test_helper_flags_ocr_confusion(self):
        msg = naming.code_conflict("HIU-72318-20", "HU-72318-2B")
        self.assertIn("HIU-72318-20", msg)
        self.assertIn("HU-72318-2B", msg)

    def test_pct_blocks_wrong_trade_name(self):
        self.assertEqual(self.bad.product_id.default_code, "HU-72318-2B")
        with self.assertRaises(UserError) as ctx:
            self.env["qa.doc.pct"]._ident_of(self.bad)
        self.assertIn("HIU-72318-20", str(ctx.exception))

    def test_pct_accepts_correct_trade_name(self):
        ident, doc_code = self.env["qa.doc.pct"]._ident_of(self.good)
        self.assertEqual(doc_code, "HU-72318-2B")
        self.assertEqual(ident["product"], "HU-72318-2B")

    def test_product_code_typo_is_not_silently_fixed(self):
        """产品编号本身就是错的（HIU72318-20）时，工具不猜、照原样用——要人改产品档案。"""
        self.assertEqual(naming.code_conflict("HIU72318-20", "HIU72318-20"), "")
