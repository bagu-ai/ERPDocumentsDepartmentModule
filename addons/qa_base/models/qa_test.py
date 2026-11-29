import statistics
from datetime import datetime

from odoo import api, fields, models
from odoo.exceptions import UserError

# 胶囊旧指标枚举兼容（P2 删除）
INDICATOR_BY_CODE = {
    "cap.pressure": "pressure",
    "cap.indentation": "indentation",
    "cap.ratio": "ratio",
    "cap.diameter": "diameter",
}


class QaTest(models.Model):
    """检验单：一张单 = 一次检验（主检/复测/复核各一张，不覆盖历史）。"""

    _name = "qa.test"
    _description = "检验单"
    _inherit = ["plat.trace.mixin"]
    _order = "id desc"

    name = fields.Char(required=True, copy=False, default="New", index=True)
    batch_id = fields.Many2one("qa.batch", required=True, index=True, ondelete="cascade")
    sample_id = fields.Many2one("qa.sample", string="样品", index=True)
    group_no = fields.Integer(string="组号", default=1)
    test_type = fields.Selection(
        [
            ("physical", "物理指标"),
            ("appearance", "外观"),
            ("incoming", "来料检验"),
            ("sensory", "感官评价"),
            ("retest", "复测"),
            ("verify", "复核"),
            ("other", "其他"),
        ],
        default="physical",
        required=True,
    )
    test_seq = fields.Integer(string="同类型序号", default=1)
    test_date = fields.Datetime(default=fields.Datetime.now)
    instrument = fields.Char(string="仪器")
    instrument_id = fields.Many2one("product.product", string="仪器档案")
    method = fields.Char(string="检测方法/标准")
    operator_id = fields.Many2one(
        "res.users", string="检验员", default=lambda self: self.env.user
    )
    reviewer_id = fields.Many2one("res.users", string="复核人")
    company_id = fields.Many2one(related="batch_id.company_id", store=True, index=True)
    department_id = fields.Many2one(
        "plat.department",
        string="部门",
        default=lambda self: self.env.user.department_id,
        index=True,
    )
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("in_progress", "检验中"),
            ("done", "已完成"),
            ("approved", "已批准"),
            ("superseded", "已被替代"),
            ("cancel", "已取消"),
        ],
        default="draft",
        required=True,
    )
    result = fields.Selection(
        [("pending", "待判定"), ("pass", "合格"), ("fail", "不合格"), ("na", "不判定")],
        default="pending",
        required=True,
    )
    judged_at = fields.Datetime(string="判定时间")
    judged_by = fields.Many2one("res.users", string="判定人")
    superseded_by_id = fields.Many2one("qa.test", string="被哪张单替代")
    line_ids = fields.One2many("qa.test.line", "test_id", string="明细")
    judgement_ids = fields.One2many("qa.judgement", "test_id", string="判定")
    origin = fields.Char(string="来源")
    note = fields.Text()
    security_level = fields.Integer(default=2, string="密级")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "New":
                vals["name"] = self.env["plat.sequence"].next(
                    "qa.test", name="检验单", prefix="T/%(year)s/", padding=4
                )
        for vals in vals_list:
            if vals.get("batch_id") and not vals.get("department_id"):
                batch = self.env["qa.batch"].browse(vals["batch_id"])
                vals["department_id"] = batch.department_id.id or False
            if vals.get("batch_id") and not vals.get("sample_id"):
                sample = self.env["qa.sample"].search(
                    [("batch_id", "=", vals["batch_id"])], order="seq", limit=1
                )
                if sample:
                    vals["sample_id"] = sample.id
        tests = super().create(vals_list)
        for test in tests:
            if test.batch_id:
                self.env["plat.trace"].link(test.batch_id, test, "derived")
        return tests

    # ---------- 写入服务（唯一实测入口） ----------
    def write_values(self, values, group_no=None):
        """写入测点值。values = [{sequence, measure_code, value_num, value_text, unit_text, parse_state}]

        一条样品行可有多个测量项；同一样品行重复写同一测量项则更新。
        """
        self.ensure_one()
        Line = self.env["qa.test.line"]
        Measure = self.env["qa.measure"]
        by_seq = {}
        for item in values:
            if not item.get("measure_code"):
                raise UserError("缺少 measure_code")
            by_seq.setdefault(int(item.get("sequence") or 1), []).append(item)
        for seq, items in by_seq.items():
            line = self.line_ids.filtered(lambda ln: ln.sequence == seq)[:1]
            if not line:
                line = Line.create(
                    {
                        "test_id": self.id,
                        "sequence": seq,
                        "group_no": group_no or self.group_no,
                    }
                )
            for item in items:
                measure = Measure.search([("code", "=", item["measure_code"])], limit=1)
                if not measure:
                    raise UserError("测量项未登记：%s" % item["measure_code"])
                line._upsert_value(
                    measure,
                    item.get("value_num"),
                    item.get("value_text"),
                    item.get("unit_text"),
                    item.get("parse_state") or "ok",
                    item.get("condition_num"),
                    item.get("condition_text"),
                    item.get("condition_unit"),
                )
        if self.state == "draft":
            self.write({"state": "in_progress"})
        return True

    # ---------- 判定 ----------
    def _get_spec(self):
        self.ensure_one()
        domain = [("product_id", "=", self.batch_id.product_id.id), ("active", "=", True)]
        if self.batch_id.customer_id:
            domain += ["|", ("customer_id", "=", self.batch_id.customer_id.id), ("customer_id", "=", False)]
        spec = self.env["qa.spec"].search(domain, order="version desc, id desc", limit=1)
        if not spec and "customer_name" in self.batch_id._fields and self.batch_id.customer_name:
            spec = self.env["qa.spec"].search(
                [
                    ("customer_name", "=", self.batch_id.customer_name),
                    ("order_diameter", "=", self.batch_id.actual_diameter),
                    ("active", "=", True),
                ],
                order="version desc, id desc",
                limit=1,
            )
        return spec

    @staticmethod
    def _stats(values):
        n = len(values)
        if not n:
            return 0.0, 0.0, 0.0
        mean = sum(values) / n
        sd = statistics.stdev(values) if n > 1 else 0.0
        cv = (sd / mean * 100) if mean else 0.0
        return mean, sd, cv

    def _values_by_measure(self):
        self.ensure_one()
        res = {}
        for line in self.line_ids:
            for value in line.value_ids:
                if value.measure_id and value.value_num is not None:
                    res.setdefault(value.measure_id, []).append(value.value_num)
        return res

    def _limits(self, measure, spec):
        """返回 (下限, 上限, 判定方式, 限值原文, 采用的规格行)。判定方式：mean/rate/na。"""
        code = measure.code
        if not spec:
            return 0.0, 0.0, "na", "", self.env["qa.spec.line"]
        if code == "cap.pressure":
            return spec.pressure_min, spec.pressure_max, "mean", spec.pressure_text, self.env["qa.spec.line"]
        if code == "cap.ratio":
            return spec.ratio_min, spec.ratio_max, "mean", spec.ratio_text, self.env["qa.spec.line"]
        if code == "cap.diameter":
            low = (spec.diameter or 0.0) - (spec.diameter_tol or 0.0)
            high = (spec.diameter or 0.0) + (spec.diameter_tol or 0.0)
            return low, high, "rate", spec.diameter_text, self.env["qa.spec.line"]
        if code == "cap.indentation":
            if "indentation_min" in spec._fields and (spec.indentation_min or spec.indentation_max):
                return spec.indentation_min, spec.indentation_max, "mean", spec.indentation_text, self.env["qa.spec.line"]
            return 0.0, 0.0, "na", spec.indentation_text, self.env["qa.spec.line"]
        spec_line = spec.spec_line_ids.filtered(lambda ln: ln.measure_id == measure)[:1]
        if spec_line:
            direction = spec_line.direction or measure.direction
            mode = "na" if direction == "none" else "mean"
            return spec_line.limit_min, spec_line.limit_max, mode, spec_line.limit_text, spec_line
        return 0.0, 0.0, "na", "", self.env["qa.spec.line"]

    def action_compute_judgement(self):
        for test in self:
            if not test.line_ids:
                raise UserError("请先录入检验明细再判定")
            values = test._values_by_measure()
            if not values:
                raise UserError("检验明细没有测点值，请先录入或导入")
            spec = test._get_spec()
            revision = max(test.judgement_ids.mapped("revision") or [0]) + 1
            vals_list = []
            overall_fail = False
            for measure, samples in values.items():
                low, high, mode, limit_text, spec_line = test._limits(measure, spec)
                mean, sd, cv = self._stats(samples)
                n_total = len(samples)
                if mode == "na":
                    n_ok, rate, result = n_total, 100.0, "na"
                else:
                    n_ok = sum(1 for v in samples if low <= v <= high)
                    rate = n_ok / n_total * 100 if n_total else 0.0
                    if mode == "rate":
                        gate = (spec.diameter_pass_min or 95.0) if spec else 95.0
                        result = "pass" if rate >= gate else "fail"
                    else:
                        result = "pass" if low <= mean <= high else "fail"
                    if result == "fail":
                        overall_fail = True
                vals_list.append(
                    {
                        "test_id": test.id,
                        "measure_id": measure.id,
                        "indicator": INDICATOR_BY_CODE.get(measure.code),
                        "group_no": test.group_no,
                        "revision": revision,
                        "spec_line_id": spec_line.id or False,
                        "spec_version": spec.version if spec else False,
                        "n_total": n_total,
                        "n_ok": n_ok,
                        "pass_rate": rate,
                        "mean": mean,
                        "sd": sd,
                        "cv": cv,
                        "maximum": max(samples),
                        "minimum": min(samples),
                        "limit_min": low,
                        "limit_max": high,
                        "limit_text": limit_text,
                        "result": result,
                    }
                )
            test.judgement_ids.filtered(lambda j: j.measure_id).unlink()
            self.env["qa.judgement"].create(vals_list)
            test.write(
                {
                    "result": "fail" if overall_fail else "pass",
                    "judged_at": fields.Datetime.now(),
                    "judged_by": self.env.user.id,
                    "state": "done",
                }
            )
            self.env["plat.event"].emit(
                "qa.test.completed",
                {
                    "test_id": test.id,
                    "batch_id": test.batch_id.id,
                    "test_type": test.test_type,
                    "result": test.result,
                    "judged_at": str(test.judged_at),
                    "operator_id": test.operator_id.id or False,
                    "measures": sorted(values_measure.code for values_measure in values),
                },
                aggregate_model="qa.test",
                aggregate_id=test.id,
                idempotency_key="%s-%s" % (test.name, datetime.now().isoformat()),
                producer="qa_base",
            )
        return True

    def action_submit(self):
        self.write({"state": "done"})

    def action_done(self):
        """兼容旧视图/按钮：完成 = 提交。"""
        return self.action_submit()

    def action_approve(self):
        self.write({"state": "approved", "judged_by": self.env.user.id, "judged_at": fields.Datetime.now()})

    @api.model
    def get_test_summary(self, test_ids):
        """跨模块只读摘要（资料组/事件消费方用）：不返回记录集。"""
        tests = self.browse(test_ids).exists()
        return [
            {
                "test_id": test.id,
                "name": test.name,
                "batch_id": test.batch_id.id,
                "batch_name": test.batch_id.name,
                "test_type": test.test_type,
                "group_no": test.group_no,
                "state": test.state,
                "result": test.result,
                "judged_at": str(test.judged_at or ""),
                "judgements": [
                    {
                        "measure": judgement.measure_id.code,
                        "result": judgement.result,
                        "mean": judgement.mean,
                        "pass_rate": judgement.pass_rate,
                    }
                    for judgement in test.judgement_ids
                ],
            }
            for test in tests
        ]
