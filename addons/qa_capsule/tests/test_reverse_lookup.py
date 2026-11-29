from odoo.tests.common import TransactionCase


class TestFlavorReverseLookup(TransactionCase):
    """核对意见 ④/⑤：链接在胶囊批次一端；按批查只命中已关联，按编号查可区分两类。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env["product.product"].create(
            {"name": "Capsule R", "default_code": "TB-R1"}
        )
        cls.flavor_product = cls.env["product.product"].create(
            {"name": "Flavor F", "default_code": "SS-R1"}
        )
        cls.flavor_batch = cls.env["qa.batch"].create(
            {
                "batch_type": "flavor",
                "product_id": cls.flavor_product.id,
                "lot_no": "FL-R1",
                "production_date": "2026-11-20",
            }
        )
        cls.linked = cls.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": cls.product.id,
                "capsule_code": "TB-R1",
                "lot_no": "C-1",
                "production_date": "2026-11-21",
                "flavor_code": "SS-R1",
                "flavor_batch_id": cls.flavor_batch.id,
            }
        )
        cls.code_only = cls.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": cls.product.id,
                "capsule_code": "TB-R1",
                "lot_no": "C-2",
                "production_date": "2026-11-22",
                "flavor_code": "SS-R1",
            }
        )

    def test_link_state(self):
        self.assertEqual(self.linked.flavor_link_state, "linked")
        self.assertEqual(self.code_only.flavor_link_state, "code_only")

    def test_by_batch_only_linked(self):
        rows = self.env["qa.batch"].search_capsules_by_flavor(
            flavor_batch_id=self.flavor_batch.id
        )
        self.assertEqual([r["batch_id"] for r in rows], [self.linked.id])
        self.assertEqual(rows[0]["flavor_link_state"], "linked")

    def test_by_code_distinguishes(self):
        rows = self.env["qa.batch"].search_capsules_by_flavor(flavor_code="SS-R1")
        states = {r["batch_id"]: r["flavor_link_state"] for r in rows}
        self.assertEqual(states[self.linked.id], "linked")
        self.assertEqual(states[self.code_only.id], "code_only")
