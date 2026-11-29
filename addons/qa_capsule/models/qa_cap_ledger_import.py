import base64
import io
import re
from datetime import date, datetime

import openpyxl
from odoo import fields, models


def _text(value):
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text in ("/", "None") else text


def _num(value, default=0.0):
    m = re.search(r"-?[0-9]+(?:\.[0-9]+)?", str(value or ""))
    return float(m.group(0)) if m else default


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _text(value)
    for fmt in ("%Y/%m/%d", "%Y-%m-%d", "%Y.%m.%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return False


def _code(value):
    m = re.search(r"TB-[0-9]+(?:-[0-9]+)?", str(value or ""))
    return m.group(0) if m else ""


def _customer_product(value):
    text = _text(value)
    return text.split("|")[0].strip() if "|" in text else ""


def _type(value):
    return "sample" if "样品" in _text(value) else "product"


def _sampling(value):
    return "process" if "工艺部" in _text(value) else "workshop3"


def _judgement(value):
    text = _text(value)
    if "不合格" in text:
        return "fail"
    if "合格" in text:
        return "pass"
    return "pending"


def _yn(value):
    text = _text(value)
    if "是" in text or "合格" in text:
        return "yes"
    if "否" in text or "不合格" in text:
        return "no"
    return "na"


class QaCapsuleLedgerImport(models.TransientModel):
    _name = "qa.cap.ledger.import"
    _description = "胶囊台账导入（杨林主表）"

    file = fields.Binary(required=True)
    filename = fields.Char()
    update_existing = fields.Boolean(string="已存在则更新", default=True)
    log = fields.Text(readonly=True)

    def action_import(self):
        data = base64.b64decode(bytes(self.file))
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        ws = wb["品管检验台账汇总"] if "品管检验台账汇总" in wb.sheetnames else wb.active
        rows = ws.iter_rows(min_row=3, values_only=True)
        Order = self.env["qa.cap.order"]
        created = updated = skipped = 0
        total_rows = 0
        keys = set()
        errors = []
        for raw in rows:
            row = list(raw) + [None] * 80

            def g(i):
                return row[i - 1]

            capsule_code = _code(g(4))
            if not capsule_code:
                continue
            production_date = _date(g(14))
            lot_no = _text(g(15))
            total_rows += 1
            keys.add((capsule_code, production_date, lot_no))
            vals = {
                "customer_name": _text(g(2)),
                "filter_rod_company": _text(g(3)),
                "customer_product_code": _customer_product(g(4)),
                "capsule_code": capsule_code,
                "capsule_name": _text(g(5)),
                "flavor_code": _text(g(6)),
                "flavor_lot_no": _text(g(7)),
                "qty": _num(g(8)),
                "capsule_type": _type(g(9)),
                "machine": _text(g(10)),
                "drying_cage": _text(g(11)),
                "color_requirement": _text(g(12)),
                "production_date": production_date,
                "lot_no": lot_no,
                "sampling_object": _sampling(g(16)),
                "designated_line": _text(g(17)),
                "sampling_date": _date(g(18)),
                "actual_production_date": _date(g(19)),
                "delivery_date": _date(g(20)),
                "report_qty": _num(g(21)),
                "box_range": _text(g(22)),
                "sample_box_no": _text(g(23)),
                "sample_qty": _num(g(24)),
                "diameter_range": _text(g(25)),
                "diameter_rate": _num(g(26)),
                "diameter_mean": _num(g(27)),
                "pressure_range": _text(g(28)),
                "pressure_rate": _num(g(29)),
                "pressure_mean": _num(g(30)),
                "pressure_min": _num(g(31)),
                "pressure_sd": _num(g(32)),
                "pressure_cv": _num(g(33)),
                "cv_level": _text(g(34)),
                "tds": _text(g(35)),
                "roundness_mean": _num(g(36)),
                "roundness_sd": _num(g(37)),
                "roundness_cv": _num(g(38)),
                "ratio_range": _text(g(39)),
                "ratio_mean": _num(g(40)),
                "indentation_actual": _num(g(41)),
                "single_weight": _num(g(42)),
                "shell_weight": _num(g(43)),
                "core_weight": _num(g(44)),
                "actual_particles": int(_num(g(45))),
                "required_particles": int(_num(g(46))),
                "min_particles": int(_num(g(47))),
                "bag_weight": _num(g(48)),
                "irregular_result": _text(g(49)),
                "tower_ok": _yn(g(50)),
                "sieve_ok": _yn(g(51)),
                "light_ok": _yn(g(52)),
                "static_ok": _yn(g(53)),
                "temp_humidity": _text(g(54)),
                "color_code": _text(g(56)),
                "light_select_staff": _text(g(57)),
                "recorder": _text(g(58)),
                "reviewer": _text(g(59)),
                "qc_owner": _text(g(60)),
                "final_reviewer": _text(g(61)),
                "judgement": _judgement(g(62)),
                "evaluation_staff": _text(g(63)),
                "evaluation_result": _text(g(64)),
                "retention_person": _text(g(65)),
                "dropping_process": _text(g(66)),
                "nonconformity_reason": _text(g(67)),
                "problem_description": _text(g(68)),
                "special_note": _text(g(69)),
                "special_packaging": _text(g(70)),
                "responsibility": _text(g(71)),
                "solution": _text(g(72)),
                "deadline": _date(g(73)),
                "rectification_result": _text(g(74)),
            }
            try:
                existing = Order.search(
                    [
                        ("capsule_code", "=", capsule_code),
                        ("production_date", "=", production_date),
                        ("lot_no", "=", lot_no),
                    ],
                    limit=1,
                )
                if existing:
                    if self.update_existing:
                        existing.write(vals)
                        updated += 1
                    else:
                        skipped += 1
                else:
                    Order.create(vals)
                    created += 1
            except Exception as exc:  # noqa: BLE001
                errors.append("%s/%s: %s" % (capsule_code, lot_no, exc))
        wb.close()
        self.log = "源行 %s，唯一批次 %s；新增 %s，更新 %s，跳过 %s，错误 %s\n%s" % (
            total_rows,
            len(keys),
            created,
            updated,
            skipped,
            len(errors),
            "\n".join(errors[:30]),
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.cap.ledger.import",
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
