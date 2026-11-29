import base64
import io

import openpyxl
from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes


def _xlsx_bytes(rows, sheet='Sheet1'):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return base64.b64encode(buf.getvalue())


class TestCapsuleImport(TransactionCase):
    def _wizard(self, import_type, rows, sheet='Sheet1'):
        return self.env['qa.cap.import'].create({
            'import_type': import_type,
            'file': BinaryBytes(_xlsx_bytes(rows, sheet), 'test.xlsx'),
            'filename': 'test.xlsx',
            'dry_run': False,
        })

    def test_import_schedule(self):
        rows = [
            ['客户', '', '20260819-4\n迪拜-Amry'],
            ['产品', '', 'CS-101\nGrape Mint'],
            ['香精编号', '', 'SS-100886'],
            ['粒径', '', '2.8mm（2.85mm）'],
            ['压力值', '', '14±5N≥95%'],
            ['压缩比均值', '', '44.5±2.0'],
            ['与客户核算最少', '', '87000'],
            ['评吸要求', '', '调香师'],
            ['滴制机台', '', '1#一体机'],
            ['需求', '', '620'],
        ]
        self._wizard('schedule', rows, '二车间').action_import()
        rec = self.env['qa.cap.schedule'].search([('product_code', '=', 'CS-101')])
        self.assertEqual(len(rec), 1)
        self.assertEqual(rec.order_diameter, 2.8)
        self.assertEqual(rec.min_particles, 87000)
        self.assertEqual(rec.machine, '1#一体机')

    def test_import_spec(self):
        rows = [
            ['客户', '粒径', '压力值', '压缩比均值', '最少粒数'],
            ['迪拜-Amry', '2.8mm（2.85mm）', '14±5N≥95%', '44.5±2.0', '87000'],
        ]
        self._wizard('spec', rows, '迪拜Amry').action_import()
        spec = self.env['qa.spec'].search([('customer_name', '=', '迪拜-Amry'), ('diameter_text', '=', '2.8mm（2.85mm）')])
        self.assertEqual(len(spec), 1)
        self.assertEqual(spec.pressure_min, 9.0)
        self.assertEqual(spec.pressure_max, 19.0)
        self.assertEqual(spec.min_particles, 87000)
