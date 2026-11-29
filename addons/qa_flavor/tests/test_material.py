from odoo.tests.common import TransactionCase


class TestFlavorMaterial(TransactionCase):
    """物料主数据 + 别名：一物多编号。"""

    def setUp(self):
        super().setUp()
        self.material = self.env["qa.fla.material"].create(
            {"code": "0100", "name": "月桂酸", "cas_no": "143-07-7", "form": "solid"}
        )

    def test_code_keeps_leading_zero(self):
        self.assertEqual(self.material.code, "0100")

    def test_name_key_normalized(self):
        self.assertEqual(self.material.name_key, "月桂酸")
        other = self.env["qa.fla.material"].create({"code": "0101", "name": " 月 桂 酸 "})
        self.assertEqual(other.name_key, "月桂酸")

    def test_alias_unique_per_source(self):
        self.env["qa.fla.material.alias"].create(
            {"material_id": self.material.id, "source_kind": "supplier_summary", "source_code": "LA-0100"}
        )
        with self.assertRaises(Exception), self.env.cr.savepoint():
            self.env["qa.fla.material.alias"].create(
                {"material_id": self.material.id, "source_kind": "supplier_summary", "source_code": "LA-0100"}
            )

    def test_incoming_matches_material_by_alias(self):
        self.env["qa.fla.material.alias"].create(
            {"material_id": self.material.id, "source_kind": "supplier_summary", "source_code": "LA-0100"}
        )
        incoming = self.env["qa.fla.incoming"].create(
            {
                "material_code": "LA-0100",
                "material_name": "月桂酸",
                "material_form": "solid",
                "lot_no": "L-1",
            }
        )
        self.assertEqual(incoming.material_id, self.material)
        self.assertTrue(incoming.receipt_no.startswith("FLA/IN/"))
        self.assertEqual(incoming.name, "%s-01" % incoming.receipt_no)
