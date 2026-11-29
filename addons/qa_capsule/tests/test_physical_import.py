import base64
import io

import openpyxl
from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes


def _workbook():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "物理指标（出货抽检）"
    ws["B2"] = "韩国-James（GWG075）"
    ws["D2"] = "TB-60349-5"
    ws["E2"] = "Blueberry"
    ws["B3"] = "SS-101123-1"
    ws["C3"] = "640kg"
    ws["D3"] = "自评"
    ws["E3"] = "产品"
    ws["B4"] = "张迪"
    ws["E4"] = "蓝色"
    ws["B5"] = "2026/11/1"
    ws["C5"] = "20261101"
    ws["E5"] = "三车间"
    ws["B6"] = "2.8mm"
    ws["C6"] = 87500
    ws["B7"] = "1.40±0.60kg.f≥95%"
    ws["D7"] = "44.50±2.00"
    ws["B8"] = "2.85±0.15mm≥95%"
    for i in range(50):
        row = 18 + i
        ws.cell(row, 1).value = i + 1
        ws.cell(row, 2).value = 1.4
        ws.cell(row, 3).value = 1.3
        ws.cell(row, 4).value = 44.5
        ws.cell(row, 5).value = 2.85
    buf = io.BytesIO()
    wb.save(buf)
    return base64.b64encode(buf.getvalue())


class TestPhysicalImport(TransactionCase):
    def test_import_workbook(self):
        wizard = self.env["qa.cap.physical.import"].create(
            {"file": BinaryBytes(_workbook(), "phys.xlsx"), "filename": "phys.xlsx"}
        )
        wizard.action_import()
        order = self.env["qa.cap.order"].search([("capsule_code", "=", "TB-60349-5")], limit=1)
        self.assertTrue(order)
        self.assertEqual(order.customer_name, "韩国-James（GWG075）")
        self.assertEqual(order.qty, 640)
        self.assertEqual(order.diameter, 2.85)
        self.assertTrue(order.batch_id)
        batch = order.batch_id
        self.assertEqual(batch.lot_no, "20261101")
        self.assertEqual(batch.pressure_text, "1.40±0.60kg.f≥95%")
        self.assertEqual(batch.min_particles, 87500)
        test = batch.test_ids[:1]
        self.assertEqual(len(test.line_ids), 50)
        self.assertEqual(test.result, "pass")
        pressure = test.judgement_ids.filtered(lambda j: j.indicator == "pressure")
        self.assertEqual(pressure.result, "pass")
