from odoo.tests.common import TransactionCase


class TestJudgement(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env["product.product"].create({"name": "Capsule A"})
        cls.spec = cls.env["qa.spec"].create(
            {
                "product_id": cls.product.id,
                "diameter": 2.85,
                "diameter_tol": 0.1,
                "diameter_pass_min": 95.0,
                "pressure_min": 1.4,
                "pressure_max": 1.8,
                "ratio_min": 40.0,
                "ratio_max": 50.0,
            }
        )
        cls.batch = cls.env["qa.batch"].create(
            {"product_id": cls.product.id, "lot_no": "LOT-JUDGE", "qty": 100.0}
        )
        cls.test = cls.env["qa.test"].create({"batch_id": cls.batch.id, "test_type": "physical"})
        cls.test.write(
            {
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "sequence": i,
                            "pressure": 1.5,
                            "indentation": 1.3,
                            "ratio": 45.0,
                            "diameter": 2.85,
                        },
                    )
                    for i in range(1, 51)
                ]
            }
        )

    def test_compute_judgement_pass(self):
        self.test.action_compute_judgement()
        self.assertEqual(self.test.result, "pass")
        self.assertEqual(len(self.test.judgement_ids), 4)
        pressure = self.test.judgement_ids.filtered(lambda j: j.indicator == "pressure")
        self.assertAlmostEqual(pressure.mean, 1.5, places=3)
        self.assertEqual(pressure.n_ok, 50)
        self.assertEqual(pressure.result, "pass")

    def test_compute_judgement_fail(self):
        self.test.line_ids.write({"pressure": 2.5})
        self.test.action_compute_judgement()
        self.assertEqual(self.test.result, "fail")
        pressure = self.test.judgement_ids.filtered(lambda j: j.indicator == "pressure")
        self.assertEqual(pressure.result, "fail")
