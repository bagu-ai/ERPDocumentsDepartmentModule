import io

import openpyxl
from odoo.tests.common import TransactionCase


class TestCapsuleFlow(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env['product.product'].create({'name': 'Capsule X', 'default_code': 'TB-0001'})
        cls.batch = cls.env['qa.batch'].create({
            'product_id': cls.product.id,
            'capsule_code': 'TB-0001',
            'flavor_code': 'SS-100886',
            'production_date': '2026-11-01',
            'qty': 100.0,
        })
        cls.test = cls.env['qa.test'].create({'batch_id': cls.batch.id})
        cls.test.write({'line_ids': [(0, 0, {'sequence': 1, 'pressure': 1.5, 'diameter': 2.85})]})

    def test_export_excel(self):
        action = self.batch.action_export_excel()
        self.assertEqual(action['type'], 'ir.actions.act_url')
        attachment = self.env['ir.attachment'].search([('name', '=', 'TB-0001.xlsx')], limit=1)
        self.assertTrue(attachment)
        data = bytes(attachment.raw)
        wb = openpyxl.load_workbook(io.BytesIO(data))
        self.assertEqual(wb.sheetnames, ['批次', '明细', '判定'])
        self.assertEqual(wb['明细'].max_row, 2)
        wb.close()

    def test_schedule_to_batch(self):
        schedule = self.env['qa.cap.schedule'].create({
            'workshop': '二车间',
            'order_ref': '20260819-4',
            'customer_name': '迪拜-Amry',
            'product_code': 'TB-0002',
            'product_name': 'Grape Mint',
            'flavor_code': 'SS-100886',
            'order_diameter': 2.8,
            'demand_qty': 620,
        })
        schedule.action_create_batch()
        batch = self.env['qa.batch'].search([('capsule_code', '=', 'TB-0002')], limit=1)
        self.assertTrue(batch)
        self.assertEqual(batch.flavor_code, 'SS-100886')
        self.assertEqual(schedule.batch_id, batch)
