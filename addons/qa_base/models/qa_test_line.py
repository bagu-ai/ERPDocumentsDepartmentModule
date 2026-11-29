from odoo import api, fields, models

# 胶囊旧宽列 → 测量项编码（兼容映射，P2 删列后移除）
LEGACY_MEASURES = {
    "pressure": "cap.pressure",
    "indentation": "cap.indentation",
    "ratio": "cap.ratio",
    "diameter": "cap.diameter",
}
MEASURE_LEGACY = {v: k for k, v in LEGACY_MEASURES.items()}


class QaTestLine(models.Model):
    """检验明细（样品行）：一行 = 一个样品/一粒，具体读数在 qa.test.value（多次测量）。"""

    _name = "qa.test.line"
    _description = "检验明细行（样品行）"
    _order = "test_id, sequence"

    test_id = fields.Many2one("qa.test", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(required=True)
    group_no = fields.Integer(related="test_id.group_no", store=True, readonly=True)
    value_ids = fields.One2many("qa.test.value", "line_id", string="测点值")

    # 兼容列：胶囊物理检测旧字段，P2 删除；写入时自动生成对应测点值
    # default=False：未写的宽列保持 NULL，避免"0 值"被当成实测写入测点表
    pressure = fields.Float(string="压力", digits=(6, 3), default=False)
    indentation = fields.Float(string="压陷量", digits=(6, 3), default=False)
    ratio = fields.Float(string="压缩比", digits=(6, 2), default=False)
    diameter = fields.Float(string="粒径", digits=(6, 2), default=False)

    _uniq = models.Constraint("unique (test_id, sequence)", "同一检验单序号不能重复")

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        for line, vals in zip(lines, vals_list):
            given = [name for name in LEGACY_MEASURES if vals.get(name) is not None]
            if given:
                line._sync_values_from_legacy(given)
        return lines

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get("qa_no_value_sync"):
            given = [name for name in vals if name in LEGACY_MEASURES]
            if given:
                self._sync_values_from_legacy(given)
        return res

    def _sync_values_from_legacy(self, field_names=None):
        """旧宽列有值 → 生成/更新测点值（单向：宽列 → 测点值）。

        只同步"本次明确写入"的列，避免把 Float 的默认 0 当成实测值写进测点表。
        """
        for line in self:
            for field_name, code in LEGACY_MEASURES.items():
                if field_names is not None and field_name not in field_names:
                    continue
                value = line[field_name]
                if value is False or value is None:
                    continue
                measure = self.env["qa.measure"].search([("code", "=", code)], limit=1)
                if measure:
                    line._upsert_value(measure, value, str(value), parse_state="ok")

    def _upsert_value(
        self,
        measure,
        value_num=None,
        value_text=None,
        unit_text=None,
        parse_state="ok",
        condition_num=None,
        condition_text=None,
        condition_unit=None,
    ):
        self.ensure_one()
        Value = self.env["qa.test.value"]
        rec = self.value_ids.filtered(lambda v: v.measure_id == measure)[:1]
        vals = {
            "value_num": value_num if value_num is not None else False,
            "value_text": value_text or False,
            "unit_text": unit_text or measure.unit_text or False,
            "parse_state": parse_state,
            "condition_num": condition_num if condition_num is not None else False,
            "condition_text": condition_text or False,
            "condition_unit": condition_unit or False,
        }
        if rec:
            rec.write(vals)
        else:
            Value.create(dict(vals, line_id=self.id, measure_id=measure.id))
        # 兼容镜像：写测点值时同步旧宽列（单一写入口，过渡期）
        legacy = MEASURE_LEGACY.get(measure.code)
        if legacy and value_num is not None:
            self.with_context(qa_no_value_sync=True).write({legacy: value_num})
