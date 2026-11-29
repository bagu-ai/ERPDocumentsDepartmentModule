import base64
import io
import re
from datetime import date, datetime

import openpyxl
from odoo import fields, models
from odoo.exceptions import UserError


def _num(text, default=0.0):
    m = re.search(r"-?[0-9]+(?:\.[0-9]+)?", str(text or ""))
    return float(m.group(0)) if m else default


def _range(text):
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*[±+-]\s*([0-9]+(?:\.[0-9]+)?)", str(text or ""))
    if not m:
        return 0.0, 0.0
    return float(m.group(1)), float(m.group(2))


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    for fmt in ("%Y/%m/%d", "%Y-%m-%d", "%Y.%m.%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return False


class QaCapsulePhysicalImport(models.TransientModel):
    _name = "qa.cap.physical.import"
    _description = "物理指标工作簿导入"

    file = fields.Binary(required=True)
    filename = fields.Char()
    order_id = fields.Many2one("qa.cap.order", string="关联订单")
    log = fields.Text(readonly=True)

    def _read_group(self, ws, cols):
        rows = []
        for row in range(18, ws.max_row + 1):
            vals = [ws.cell(row, col).value for col in cols]
            if vals[0] is None:
                break
            if not isinstance(vals[0], (int, float)):
                break
            rows.append(
                {
                    "pressure": float(vals[0] or 0),
                    "indentation": float(vals[1] or 0),
                    "ratio": float(vals[2] or 0),
                    "diameter": float(vals[3] or 0),
                }
            )
        return rows

    def action_import(self):
        data = base64.b64decode(bytes(self.file))
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        ws = wb["物理指标（出货抽检）"] if "物理指标（出货抽检）" in wb.sheetnames else wb.active

        def cell(ref):
            value = ws[ref].value
            return value.strip() if isinstance(value, str) else value

        customer = str(cell("B2") or "")
        capsule_code = str(cell("D2") or "").strip()
        capsule_name = str(cell("E2") or "").strip()
        flavor_code = str(cell("B3") or "").strip()
        qty = _num(cell("C3"))
        capsule_type = "sample" if "样品" in str(cell("E3") or "") else "product"
        color = str(cell("E4") or "").strip()
        sampling = str(cell("E5") or "").strip()
        production_date = _date(cell("B5"))
        lot_no = str(cell("C5") or "").strip()
        label_diameter = str(cell("B6") or "").strip()
        min_particles = int(_num(cell("C6")))
        pressure_text = str(cell("B7") or "").strip()
        ratio_text = str(cell("D7") or "").strip()
        diameter_text = str(cell("B8") or "").strip()

        groups = [rows for rows in (self._read_group(ws, (2, 3, 4, 5)), self._read_group(ws, (6, 7, 8, 9))) if rows]
        if not capsule_code or not groups:
            raise UserError("未识别到胶囊编号或测试数据，请确认是物理指标工作簿")

        p_mean, p_tol = _range(pressure_text)
        r_mean, r_tol = _range(ratio_text)
        d_mean, d_tol = _range(diameter_text)

        Order = self.env["qa.cap.order"]
        order = self.order_id or Order.search(
            [("capsule_code", "=", capsule_code), ("production_date", "=", production_date)], limit=1
        )
        order_vals = {
            "customer_name": customer,
            "customer_unit": str(cell("C2") or "").strip(),
            "capsule_code": capsule_code,
            "capsule_name": capsule_name,
            "capsule_type": capsule_type,
            "qty": qty,
            "diameter": d_mean or _num(diameter_text),
            "flavor_code": flavor_code,
            "color_requirement": color,
            "sampling_object": "process" if "工艺部" in sampling else "workshop3",
            "production_date": production_date,
            "lot_no": lot_no,
            "tasting": str(cell("D3") or "").strip(),
            "retention_person": str(cell("B4") or "").strip(),
            "retention_date": _date(cell("C4")),
            "label_diameter": label_diameter,
            "min_particles": min_particles,
            "color_standard": str(cell("E6") or "").strip(),
            "pressure_text": pressure_text,
            "ratio_text": ratio_text,
            "diameter_text": diameter_text,
            "diameter_requirement": str(cell("D8") or "").strip(),
        }
        if order:
            order.write(order_vals)
        else:
            order = Order.create(order_vals)
        if order.state == "draft":
            order.action_confirm()
        if not order.batch_id:
            order.action_create_batch()
        batch = order.batch_id
        batch.write(
            {
                "lot_no": lot_no,
                "capsule_color": color,
                "label_diameter": label_diameter,
                "min_particles": min_particles,
                "pressure_text": pressure_text,
                "ratio_text": ratio_text,
                "sampling_object": sampling,
            }
        )

        spec = self.env["qa.spec"].search(
            [("customer_name", "=", customer), ("order_diameter", "=", _num(diameter_text))], limit=1
        )
        if not spec:
            spec = self.env["qa.spec"].create(
                {
                    "customer_name": customer,
                    "diameter": d_mean or _num(diameter_text),
                    "order_diameter": _num(diameter_text),
                    "actual_diameter": d_mean or _num(diameter_text),
                    "diameter_tol": d_tol or 0.1,
                    "pressure_text": pressure_text,
                    "pressure_min": p_mean - p_tol,
                    "pressure_max": p_mean + p_tol,
                    "ratio_text": ratio_text,
                    "ratio_min": r_mean - r_tol,
                    "ratio_max": r_mean + r_tol,
                    "min_particles": min_particles,
                }
            )
        elif not spec.product_id:
            spec.product_id = batch.product_id.id
        batch.write({"spec_id": spec.id, "actual_diameter": spec.actual_diameter})

        batch.test_ids.unlink()
        tests = []
        for idx, rows in enumerate(groups, 1):
            test = self.env["qa.test"].create({"batch_id": batch.id, "test_type": "physical", "order_id": order.id, "group_no": idx})
            test.write(
                {
                    "line_ids": [
                        (0, 0, {"sequence": i + 1, **line}) for i, line in enumerate(rows)
                    ]
                }
            )
            test.action_compute_judgement()
            tests.append("第%s组(%s行,%s)" % (idx, len(rows), test.result))
        self.log = "胶囊编号 %s / 批次 %s / 检验 %s" % (order.capsule_code, batch.name, "、".join(tests))
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.cap.physical.import",
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
