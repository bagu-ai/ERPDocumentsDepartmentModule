import base64
import io
from datetime import date, datetime

import openpyxl
from odoo import fields, models


def _text(value):
    if value is None:
        return ""
    return str(value).replace("_x000D_", "").replace("\r", "").strip()


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _text(value)
    if not text:
        return False
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"):
        try:
            return datetime.strptime(text[:19], fmt).date()
        except ValueError:
            continue
    return False


def _datetime(value):
    if isinstance(value, datetime):
        return value
    text = _text(value)
    if not text:
        return False
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return False


def _int(value):
    text = _text(value)
    digits = "".join(ch for ch in text if ch.isdigit())
    return int(digits) if digits else 0


class QaCapLedgerImport(models.TransientModel):
    _name = "qa.cap.three.ledger.import"
    _description = "胶囊三台账导入"

    import_type = fields.Selection(
        [("retention", "留样台账"), ("label_check", "标识与标签核对"), ("label_issue", "标签领用")],
        required=True,
        default="retention",
    )
    file = fields.Binary(required=True)
    filename = fields.Char()
    log = fields.Text(readonly=True)

    def action_import(self):
        data = base64.b64decode(bytes(self.file))
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        if self.import_type == "retention":
            created = self._import_retention(wb)
        elif self.import_type == "label_check":
            created = self._import_label_check(wb)
        else:
            created = self._import_label_issue(wb)
        wb.close()
        self.log = "导入类型：%s，新增 %s 条" % (self.import_type, created)
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.cap.ledger.import",
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

    def _rows(self, wb, sheet_name):
        ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.active
        return list(ws.iter_rows(min_row=4, values_only=True))

    def _import_retention(self, wb):
        Model = self.env["qa.cap.retention.ledger"]
        created = 0
        for row in self._rows(wb, "JL01-16-01 留样台账记录"):
            row = list(row) + [None] * 40
            if not _text(row[3]):
                continue
            vals = {
                "seq": _int(row[0]),
                "customer_name": _text(row[1]),
                "flavor_code": _text(row[2]),
                "product_code": _text(row[3]),
                "product_name": _text(row[4]),
                "delivery_qty": _text(row[5]),
                "capsule_color": _text(row[6]),
                "production_date": _date(row[7]),
                "retention_date": _date(row[8]),
                "retention_qty": _text(row[9]),
                "location": _text(row[10]),
                "retention_person": _text(row[11]),
                "days": _int(row[12]),
                "stored": _text(row[13]),
                "match_record": _text(row[14]),
                "label_ok": _text(row[15]),
                "seal_ok": _text(row[16]),
                "leak": _text(row[17]),
                "mold": _text(row[18]),
                "temp_ok": _text(row[19]),
                "env_ok": _text(row[20]),
                "shelf_ok": _text(row[21]),
                "destroyed": _text(row[22]),
                "destroy_date": _date(row[23]),
                "destroy_person": _text(row[24]),
                "use_purpose": _text(row[25]),
                "caller": _text(row[26]),
                "call_time": _datetime(row[27]),
                "approver": _text(row[28]),
                "returned": _text(row[29]),
                "return_date": _date(row[30]),
                "recorder": _text(row[31]),
            }
            if not Model.search_count([("seq", "=", vals["seq"]), ("product_code", "=", vals["product_code"])]):
                Model.create(vals)
                created += 1
        return created

    def _import_label_check(self, wb):
        Model = self.env["qa.cap.label.check.ledger"]
        created = 0
        for row in self._rows(wb, "JL01-05-01 产品标识与标签核对记录表"):
            row = list(row) + [None] * 20
            if not _text(row[3]):
                continue
            vals = {
                "seq": _int(row[0]),
                "check_date": _date(row[1]),
                "customer": _text(row[2]),
                "product_code": _text(row[3]),
                "product_name": _text(row[4]),
                "flavor_code": _text(row[5]),
                "diameter": _text(row[6]),
                "color_standard": _text(row[7]),
                "printer": _text(row[8]),
                "internal_checker": _text(row[9]),
                "internal_result": _text(row[10]),
                "qc_label": _text(row[11]),
                "check_result": _text(row[12]),
                "conclusion": _text(row[13]),
                "market_checker": _text(row[14]),
                "qc_confirmer": _text(row[15]),
            }
            if not Model.search_count([("seq", "=", vals["seq"]), ("product_code", "=", vals["product_code"])]):
                Model.create(vals)
                created += 1
        return created

    def _import_label_issue(self, wb):
        Model = self.env["qa.cap.label.issue.ledger"]
        created = 0
        for row in self._rows(wb, "JL01-05-02 标签领用记录"):
            row = list(row) + [None] * 15
            if not _text(row[1]):
                continue
            vals = {
                "seq": _int(row[0]),
                "product_code": _text(row[1]),
                "product_name": _text(row[2]),
                "diameter": _text(row[3]),
                "production_batch": _text(row[4]),
                "detail": _text(row[5]),
                "issuer": _text(row[6]),
                "receiver": _text(row[7]),
                "issue_date": _date(row[8]),
                "note": _text(row[9]),
            }
            if not Model.search_count([("seq", "=", vals["seq"]), ("product_code", "=", vals["product_code"])]):
                Model.create(vals)
                created += 1
        return created
