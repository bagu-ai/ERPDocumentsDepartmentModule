from odoo.tests.common import TransactionCase


class TestParticleRule(TransactionCase):
    def _clean_specs(self, customer_name):
        # 迁移库里有真实内控数据，先清掉同客户的规格，保证断言确定（事务回滚，不影响数据）
        self.env["qa.spec"].search([("customer_name", "=", customer_name)]).unlink()

    def test_default_delta(self):
        self._clean_specs("迪拜-Amry")
        self.env["qa.spec"].create(
            {
                "customer_name": "迪拜-Amry",
                "order_diameter": 2.8,
                "pressure_text": "14±5N≥95%",
                "ratio_text": "44.5±2.0",
                "diameter_text": "2.85±0.15mm",
                "min_particles": 87000,
            }
        )
        order = self.env["qa.cap.order"].create(
            {"customer_name": "迪拜-Amry", "capsule_code": "TB-1", "diameter": 2.8}
        )
        self.assertEqual(order.min_particles, 87500)
        self.assertEqual(order.pressure_text, "14±5N≥95%")
        self.assertEqual(order.ratio_text, "44.5±2.0")
        self.assertTrue(order.spec_id)

    def test_samwha_delta(self):
        self._clean_specs("韩国-Samwha")
        self.env["qa.spec"].create(
            {
                "customer_name": "韩国-Samwha",
                "order_diameter": 3.0,
                "pressure_text": "15±5N≥95%",
                "ratio_text": "44.5±2.0",
                "min_particles": 87000,
            }
        )
        order = self.env["qa.cap.order"].create(
            {"customer_name": "韩国-Samwha", "capsule_code": "TB-2", "diameter": 3.0}
        )
        self.assertEqual(order.min_particles, 88000)

    def test_manual_override(self):
        self._clean_specs("手动客户")
        self.env["qa.spec"].create(
            {"customer_name": "手动客户", "order_diameter": 2.8, "min_particles": 87000}
        )
        order = self.env["qa.cap.order"].create(
            {"customer_name": "手动客户", "capsule_code": "TB-3", "diameter": 2.8}
        )
        self.assertEqual(order.min_particles, 87500)
        order.write({"min_particles": 99999})
        self.assertEqual(order.min_particles, 99999)
