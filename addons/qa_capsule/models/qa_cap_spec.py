from odoo import fields, models


class QaSpec(models.Model):
    _inherit = "qa.spec"

    # 表头严格按内控表 Excel（汇总表）列名
    state = fields.Selection(default="draft")
    customer_name = fields.Char(string="客户")
    customer_id = fields.Many2one("res.partner", string="客户档案")
    specific_note = fields.Char(string="具体说明")
    customer_unit = fields.Char(string="滤棒厂")
    machine = fields.Char(string="成型机")
    order_diameter = fields.Float(string="订单粒径", digits=(6, 2))
    actual_diameter = fields.Float(string="实际粒径", digits=(6, 2))
    pressure_text = fields.Char(string="压力范围")
    roundness_text = fields.Char(string="圆度mm")
    pressure_mean_text = fields.Char(string="压力均值")
    pressure_min_text = fields.Char(string="最小压力值")
    pressure_rate_min = fields.Float(string="压力范围合格率")
    min_particles = fields.Integer(string="粒数要求粒/kg")
    shell_weight = fields.Char(string="壁材重mg")
    core_weight = fields.Char(string="芯材重mg")
    single_weight = fields.Char(string="单粒重mg")
    diameter_a_text = fields.Char(string="粒径均值A mm")
    pass_rate_a = fields.Float(string="A项合格率")
    diameter_b_text = fields.Char(string="粒径均值B mm")
    pass_rate_b = fields.Float(string="B项合格率")
    ratio_text = fields.Char(string="压缩比均值%")
    ratio_max = fields.Float(string="最大压缩比%")
    indentation_avg_text = fields.Char(string="平均压陷量")
    bubble_control = fields.Char(string="气泡/凹坑控制率‱")
    defect_control = fields.Char(string="超大异形/连体/带帽/串色/软丸控制率")
    color_requirement = fields.Char(string="颜色要求")
    bag_pack = fields.Char(string="袋装要求")
    box_pack = fields.Char(string="箱装要求")
    source_file = fields.Char(string="来源文件")
    source_row = fields.Integer(string="来源行号")
    capacity_12 = fields.Integer(string="12头日产能")
    capacity_24 = fields.Integer(string="24头日产能")
    capacity_6 = fields.Integer(string="6头日产能")
    capacity_5 = fields.Integer(string="5头日产能")
    capacity_18 = fields.Integer(string="18头日产能")
    indentation_min = fields.Float(string="压陷量下限", digits=(8, 3))
    indentation_max = fields.Float(string="压陷量上限", digits=(8, 3))



















    def _sync_capsule_lines(self):
        """把宽表字段同步成 qa.spec.line（按测量项）。"""
        self.ensure_one()
        Measure = self.env["qa.measure"]
        Line = self.env["qa.spec.line"]
        measures = {m.code: m for m in Measure.search([("category", "=", "capsule")])}

        def put(code, text, low, high, rate=0.0, direction=None, gate=True):
            measure = measures.get(code)
            if not measure:
                return
            Line.search([("spec_id", "=", self.id), ("measure_id", "=", measure.id)]).unlink()
            Line.create(
                {
                    "spec_id": self.id,
                    "measure_id": measure.id,
                    "limit_text": text or "",
                    "limit_min": low or 0.0,
                    "limit_max": high or 0.0,
                    "pass_rate_min": rate or 0.0,
                    "direction": direction or measure.direction,
                    "gate_release": gate,
                }
            )

        put("cap.pressure", self.pressure_text, self.pressure_min, self.pressure_max, self.pressure_rate_min)
        d_text = self.diameter_a_text or self.diameter_text
        d_low = (self.diameter or 0) - (self.diameter_tol or 0)
        d_high = (self.diameter or 0) + (self.diameter_tol or 0)
        put("cap.diameter", d_text, d_low, d_high, self.pass_rate_a or self.diameter_pass_min)
        put("cap.ratio", self.ratio_text, self.ratio_min, self.ratio_max)
        put(
            "cap.indentation",
            self.indentation_avg_text or self.indentation_text,
            self.indentation_min,
            self.indentation_max,
            gate=False,
        )
        put("cap.roundness", self.roundness_text, 0.0, 0.0, gate=False)
        put("cap.single_weight", self.single_weight, 0.0, 0.0, gate=False)

    def action_sync_capsule_lines(self):
        for spec in self:
            spec._sync_capsule_lines()
        return True

    def action_open_new_spec(self):
        return {
            "type": "ir.actions.act_window",
            "name": "新建内控",
            "res_model": "qa.spec",
            "view_mode": "form",
            "target": "current",
            "context": {"default_state": "draft", "default_version": "v1"},
        }
