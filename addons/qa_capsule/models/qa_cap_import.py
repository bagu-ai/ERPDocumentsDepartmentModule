import base64
import io
import re
from datetime import date, datetime

import openpyxl
from odoo import fields, models
from odoo.exceptions import UserError

NUM_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)")
RANGE_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*[±+-]\s*([0-9]+(?:\.[0-9]+)?)")


def _text(value):
    if value is None:
        return ""
    return str(value).replace("_x000D_", "").replace("\r", "").strip()


def _first_line(value):
    return _text(value).split("\n")[0].strip()


def _first_float(value):
    m = NUM_RE.search(_text(value))
    return float(m.group(1)) if m else 0.0


def _range(value):
    m = RANGE_RE.search(_text(value))
    if not m:
        return 0.0, 0.0
    return float(m.group(1)), float(m.group(2))


def _diameter(value):
    text = _text(value)
    order = _first_float(text)
    m = re.search(r"[（(]([0-9]+(?:\.[0-9]+)?)", text)
    actual = float(m.group(1)) if m else order
    return order, actual


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _text(value)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return False


class QaCapsuleImport(models.TransientModel):
    _name = "qa.cap.import"
    _description = "胶囊基础数据导入"

    import_type = fields.Selection(
        [("schedule", "生产排产计划"), ("spec", "内控表")],
        required=True,
        default="schedule",
    )
    file = fields.Binary(required=True)
    filename = fields.Char()
    dry_run = fields.Boolean(default=True, string="只预演不写库")
    log = fields.Text(readonly=True)

    def action_import(self):
        self.ensure_one()
        data = base64.b64decode(bytes(self.file))
        try:
            wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        except Exception as exc:  # noqa: BLE001
            raise UserError("无法读取 Excel：%s" % exc) from exc
        if self.import_type == "schedule":
            created, skipped, errors = self._import_schedule(wb)
        else:
            created, skipped, errors = self._import_spec(wb)
        wb.close()
        lines = [
            "类型：%s" % dict(self._fields["import_type"].selection).get(self.import_type),
            "结果：新增 %s，更新/跳过 %s，错误 %s" % (created, skipped, len(errors)),
            "模式：%s" % ("预演（未写库）" if self.dry_run else "已写库"),
        ]
        lines += ["错误：%s" % e for e in errors[:50]]
        self.log = "\n".join(lines)
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.cap.import",
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

    # ---------- 排产 ----------
    def _import_schedule(self, wb):
        created = skipped = 0
        errors = []
        row_keys = {
            "客户": "customer",
            "产品": "product",
            "香精编号": "flavor",
            "掺配香精编号": "blend_flavor",
            "颜色": "color",
            "粒径": "diameter",
            "压力值": "pressure",
            "压缩比均值": "ratio",
            "与客户核算最少": "min_particles",
            "评吸要求": "tasting",
            "滴制机台": "machine",
            "需求": "demand",
            "已完成": "completed",
            "待完成": "pending",
            "其它": "note",
        }
        source_file = self.filename or "排产表"
        for ws in wb.worksheets:
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                continue
            label_rows = {}
            for idx, row in enumerate(rows[:30]):
                label = _text(row[0]) if row else ""
                if label in row_keys:
                    label_rows[row_keys[label]] = idx
            if "customer" not in label_rows or "product" not in label_rows:
                continue
            max_col = max((len(r) for r in rows), default=0)
            for col in range(2, min(max_col, 200)):
                customer_cell = _text(rows[label_rows["customer"]][col]) if col < len(rows[label_rows["customer"]]) else ""
                product_cell = _text(rows[label_rows["product"]][col]) if col < len(rows[label_rows["product"]]) else ""
                if not customer_cell and not product_cell:
                    continue
                order_ref = _first_line(customer_cell)
                customer = _text(customer_cell).split("\n")[-1].strip() or order_ref
                product_code = _first_line(product_cell)
                product_name = _text(product_cell).split("\n")[-1].strip()
                flavor = _text(rows[label_rows["flavor"]][col]) if "flavor" in label_rows else ""
                diameter_text = _text(rows[label_rows["diameter"]][col]) if "diameter" in label_rows else ""
                order_d, actual_d = _diameter(diameter_text)
                vals = {
                    "workshop": ws.title,
                    "order_ref": order_ref,
                    "customer_name": customer,
                    "product_code": product_code,
                    "product_name": product_name,
                    "flavor_code": flavor,
                    "blend_flavor_code": _text(rows[label_rows["blend_flavor"]][col]) if "blend_flavor" in label_rows else "",
                    "color": _text(rows[label_rows["color"]][col]) if "color" in label_rows else "",
                    "order_diameter_text": diameter_text,
                    "order_diameter": order_d,
                    "pressure_text": _text(rows[label_rows["pressure"]][col]) if "pressure" in label_rows else "",
                    "ratio_text": _text(rows[label_rows["ratio"]][col]) if "ratio" in label_rows else "",
                    "min_particles": int(_first_float(rows[label_rows["min_particles"]][col])) if "min_particles" in label_rows else 0,
                    "tasting": _text(rows[label_rows["tasting"]][col]) if "tasting" in label_rows else "",
                    "machine": _text(rows[label_rows["machine"]][col]) if "machine" in label_rows else "",
                    "demand_qty": _first_float(rows[label_rows["demand"]][col]) if "demand" in label_rows else 0.0,
                    "completed_qty": _first_float(rows[label_rows["completed"]][col]) if "completed" in label_rows else 0.0,
                    "pending_qty": _first_float(rows[label_rows["pending"]][col]) if "pending" in label_rows else 0.0,
                    "note": _text(rows[label_rows["note"]][col]) if "note" in label_rows else "",
                    "source_file": source_file,
                    "source_ref": "%s:%s" % (ws.title, col),
                }
                Schedule = self.env["qa.cap.schedule"]
                rec = Schedule.search(
                    [("source_file", "=", vals["source_file"]), ("source_ref", "=", vals["source_ref"])], limit=1
                )
                if rec:
                    rec.write(vals)
                else:
                    Schedule.create(vals)
                created += 1
        return created, skipped, errors

    # ---------- 内控 ----------
    def _create_once(self, model, vals, keys):
        domain = [(key, "=", vals.get(key) or False) for key in keys]
        if self.env[model].search_count(domain):
            return False
        if not self.dry_run:
            self.env[model].create(vals)
        return True

    def _save_spec(self, vals, touched):
        Spec = self.env["qa.spec"]
        spec = Spec.browse()
        if vals.get("source_file") and vals.get("source_row"):
            spec = Spec.search(
                [("source_file", "=", vals["source_file"]), ("source_row", "=", vals["source_row"])], limit=1
            )
        if not spec and vals.get("customer_name") and vals.get("diameter_text"):
            candidate = Spec.search(
                [("customer_name", "=", vals["customer_name"]), ("diameter_text", "=", vals["diameter_text"])],
                limit=1,
            )
            if candidate and not candidate.source_row:
                spec = candidate
        if spec:
            spec.write(vals)
        else:
            spec = Spec.create(vals)
        touched.append(spec.id)

    def _import_spec(self, wb):
        created = updated = 0
        errors = []
        touched = []
        source_file = self.filename or "内控表"
        for ws in wb.worksheets:
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                continue
            header = [_text(c).replace("\n", "").replace(" ", "") for c in rows[0]]
            index = {name: i for i, name in enumerate(header) if name}
            if "压力范围" in index and "订单粒径" in index:
                for ridx, row in enumerate(rows[1:], start=2):
                    if not any(row):
                        continue
                    customer = _text(row[index["客户"]]) if "客户" in index else ws.title
                    if not customer:
                        continue
                    order_d = _first_float(row[index["订单粒径"]]) if "订单粒径" in index else 0.0
                    actual_d = _first_float(row[index["实际粒径"]]) if "实际粒径" in index else order_d
                    a_text = _text(row[index["粒径均值Amm"]]) if "粒径均值Amm" in index else ""
                    d_mean, d_tol = _range(a_text)
                    pressure_text = _text(row[index["压力范围"]]) if "压力范围" in index else ""
                    p_mean, p_tol = _range(pressure_text)
                    ratio_text = _text(row[index["压缩比均值%"]]) if "压缩比均值%" in index else ""
                    r_mean, r_tol = _range(ratio_text)
                    vals = {
                        "customer_name": customer,
                        "specific_note": _text(row[index["具体说明"]]) if "具体说明" in index else "",
                        "customer_unit": _text(row[index["滤棒厂"]]) if "滤棒厂" in index else "",
                        "machine": _text(row[index["成型机"]]) if "成型机" in index else "",
                        "diameter_text": a_text or str(order_d),
                        "order_diameter": order_d,
                        "actual_diameter": actual_d,
                        "diameter": d_mean or order_d,
                        "diameter_tol": d_tol or 0.1,
                        "pressure_text": pressure_text,
                        "pressure_min": p_mean - p_tol if p_tol else 0.0,
                        "pressure_max": p_mean + p_tol if p_tol else 0.0,
                        "pressure_mean_text": _text(row[index["压力均值"]]) if "压力均值" in index else "",
                        "pressure_min_text": _text(row[index["最小压力值"]]) if "最小压力值" in index else "",
                        "pressure_rate_min": _first_float(row[index["压力范围合格率"]]) if "压力范围合格率" in index else 0.0,
                        "ratio_text": ratio_text,
                        "ratio_min": r_mean - r_tol if r_tol else 0.0,
                        "ratio_max": _first_float(row[index["最大压缩比%"]]) if "最大压缩比%" in index else (r_mean + r_tol if r_tol else 0.0),
                        "min_particles": int(_first_float(row[index["粒数要求粒/kg"]])) if "粒数要求粒/kg" in index else 0,
                        "indentation_avg_text": _text(row[index["平均压陷量"]]) if "平均压陷量" in index else "",
                        "roundness_text": _text(row[index["圆度mm"]]) if "圆度mm" in index else "",
                        "diameter_a_text": a_text,
                        "diameter_b_text": _text(row[index["粒径均值Bmm"]]) if "粒径均值Bmm" in index else "",
                        "pass_rate_a": _first_float(row[index["A项合格率"]]) * 100 if "A项合格率" in index else 0.0,
                        "pass_rate_b": _first_float(row[index["B项合格率"]]) * 100 if "B项合格率" in index else 0.0,
                        "shell_weight": _text(row[index["壁材重mg"]]) if "壁材重mg" in index else "",
                        "core_weight": _text(row[index["芯材重mg"]]) if "芯材重mg" in index else "",
                        "single_weight": _text(row[index["单粒重mg"]]) if "单粒重mg" in index else "",
                        "bubble_control": _text(row[index["气泡/凹坑控制率‱"]]) if "气泡/凹坑控制率‱" in index else "",
                        "defect_control": _text(row[index["超大异形/连体/带帽/串色/软丸控制率"]]) if "超大异形/连体/带帽/串色/软丸控制率" in index else "",
                        "color_requirement": _text(row[index["颜色要求"]]) if "颜色要求" in index else "",
                        "bag_pack": _text(row[index["袋装要求"]]) if "袋装要求" in index else "",
                        "box_pack": _text(row[index["箱装要求"]]) if "箱装要求" in index else "",
                        "source_file": source_file,
                        "source_row": ridx,
                        "version": "v1",
                    }
                    self._save_spec(vals, touched)
                    created += 1
                continue
            if "粒径" not in header or "压力值" not in header:
                continue
            for ridx, row in enumerate(rows[1:], start=2):
                if not any(row):
                    continue
                diameter_text = _text(row[index["粒径"]]) if "粒径" in index and index["粒径"] < len(row) else ""
                if not diameter_text:
                    continue
                order_d, actual_d = _diameter(diameter_text)
                customer = _text(row[index["客户"]]) if "客户" in index and index["客户"] < len(row) else ws.title
                pressure_text = _text(row[index["压力值"]]) if "压力值" in index and index["压力值"] < len(row) else ""
                mean, tol = _range(pressure_text)
                ratio_text = _text(row[index["压缩比均值"]]) if "压缩比均值" in index and index["压缩比均值"] < len(row) else ""
                r_mean, r_tol = _range(ratio_text)
                vals = {
                    "customer_name": customer or ws.title,
                    "diameter_text": diameter_text,
                    "order_diameter": order_d,
                    "actual_diameter": actual_d,
                    "pressure_text": pressure_text,
                    "pressure_min": mean - tol if tol else 0.0,
                    "pressure_max": mean + tol if tol else 0.0,
                    "ratio_text": ratio_text,
                    "ratio_min": r_mean - r_tol if r_tol else 0.0,
                    "ratio_max": r_mean + r_tol if r_tol else 0.0,
                    "min_particles": int(_first_float(row[index["最少粒数"]])) if "最少粒数" in index and index["最少粒数"] < len(row) else 0,
                    "indentation_text": _text(row[index["压陷量"]]) if "压陷量" in index and index["压陷量"] < len(row) else "",
                    "source_file": source_file,
                    "source_row": ridx,
                    "version": "v1",
                }
                self._save_spec(vals, touched)
                created += 1
        for spec in self.env["qa.spec"].browse(list(set(touched))):
            spec._sync_capsule_lines()
        return created, updated, errors


