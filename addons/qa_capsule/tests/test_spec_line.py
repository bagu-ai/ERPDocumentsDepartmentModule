from odoo.tests.common import TransactionCase


class TestCapsuleSpecLine(TransactionCase):
    def test_sync_lines(self):
        spec = self.env["qa.spec"].create(
            {
                "customer_name": "测试客户",
                "customer_unit": "Nextgen",
                "diameter_text": "3.4",
                "order_diameter": 3.4,
                "diameter": 3.4,
                "diameter_tol": 0.1,
                "pressure_text": "18±5N",
                "pressure_min": 13.0,
                "pressure_max": 23.0,
                "pressure_rate_min": 95.0,
                "ratio_text": "44.5±2.0",
                "ratio_min": 42.5,
                "ratio_max": 46.5,
                "indentation_avg_text": "1.3",
                "roundness_text": "≤0.1mm",
                "single_weight": "无",
            }
        )
        spec._sync_capsule_lines()
        self.assertEqual(len(spec.spec_line_ids), 6)
        pressure = spec.spec_line_ids.filtered(lambda l: l.measure_id.code == "cap.pressure")
        self.assertEqual(pressure.limit_text, "18±5N")
        self.assertEqual(pressure.limit_min, 13.0)
        self.assertEqual(pressure.limit_max, 23.0)
        self.assertTrue(pressure.gate_release)
        diameter = spec.spec_line_ids.filtered(lambda l: l.measure_id.code == "cap.diameter")
        self.assertAlmostEqual(diameter.limit_min, 3.3)
        self.assertAlmostEqual(diameter.limit_max, 3.5)
        self.assertEqual(diameter.pass_rate_min, 95.0)
