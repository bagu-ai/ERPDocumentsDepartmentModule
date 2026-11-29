from odoo import api, fields, models
from odoo.exceptions import UserError


class QaCapsuleOrder(models.Model):
    _name = "qa.cap.order"
    _table = "qa_cap_order"
    _description = "胶囊台账（订单）"
    _order = "id desc"
    _rec_name = "capsule_code"

    customer_name = fields.Char(string="客户", required=True)
    customer_id = fields.Many2one("res.partner", string="客户档案", index=True)
    customer_product_code = fields.Char(string="客户产品编号")
    filter_rod_company = fields.Char(string="滤棒企业")
    machine = fields.Char(string="机台及滴制部门")
    drying_cage = fields.Char(string="干燥转笼间")
    designated_line = fields.Char(string="专线")
    dropping_process = fields.Char(string="滴制工艺")
    actual_production_date = fields.Date(string="实际生产日期")
    delivery_date = fields.Date(string="交货日期")
    sampling_date = fields.Date(string="抽检日期")
    report_qty = fields.Float(string="报检数量(kg)", digits=(12, 2))
    box_range = fields.Char(string="箱号范围")
    sample_box_no = fields.Char(string="抽检箱号")
    sample_qty = fields.Float(string="抽检数量(kg)", digits=(12, 2))
    bag_weight = fields.Float(string="单袋/瓶重量(kg)", digits=(12, 3))
    pressure_range = fields.Char(string="压力值范围")
    pressure_mean = fields.Float(string="压力均值", digits=(10, 3))
    pressure_min = fields.Float(string="最小压力值", digits=(10, 3))
    pressure_sd = fields.Float(string="压力SD", digits=(10, 4))
    pressure_cv = fields.Float(string="压力CV", digits=(8, 2))
    pressure_rate = fields.Float(string="压力合格率(%)", digits=(6, 2))
    cv_level = fields.Char(string="CV等级判定")
    diameter_range = fields.Char(string="粒径范围")
    diameter_mean = fields.Float(string="粒径均值", digits=(8, 3))
    diameter_sd = fields.Float(string="粒径SD", digits=(8, 4))
    diameter_rate = fields.Float(string="粒径合格率(%)", digits=(6, 2))
    ratio_mean = fields.Float(string="压缩比均值", digits=(8, 2))
    ratio_range = fields.Char(string="压缩比均值范围")
    indentation_actual = fields.Float(string="压陷量实测(mm)", digits=(8, 3))
    tds = fields.Char(string="TDS")
    roundness_mean = fields.Float(string="圆度均值", digits=(8, 3))
    roundness_sd = fields.Float(string="圆度SD", digits=(8, 4))
    roundness_cv = fields.Float(string="圆度CV", digits=(8, 2))
    irregular_result = fields.Char(string="圆度异形检测结果")
    tower_ok = fields.Selection([("yes", "合格"), ("no", "不合格"), ("na", "不适用")], string="圆度塔是否合格")
    sieve_ok = fields.Selection([("yes", "合格"), ("no", "不合格"), ("na", "不适用")], string="筛分是否合格")
    light_ok = fields.Selection([("yes", "合格"), ("no", "不合格"), ("na", "不适用")], string="灯选是否合格")
    static_ok = fields.Selection([("yes", "合格"), ("no", "不合格"), ("na", "不适用")], string="袋子内静电")
    temp_humidity = fields.Char(string="打包环境温湿度")
    single_weight = fields.Float(string="单粒胶囊重(mg)", digits=(10, 2))
    shell_weight = fields.Float(string="单粒壁材(mg)", digits=(10, 2))
    core_weight = fields.Float(string="单粒芯材(mg)", digits=(10, 2))
    actual_particles = fields.Integer(string="实测单公斤粒数")
    required_particles = fields.Integer(string="客户要求单公斤粒数")
    color_code = fields.Char(string="颜色标识码")
    package_spec = fields.Char(string="包装规格")
    light_select_staff = fields.Char(string="灯选人员")
    recorder = fields.Char(string="信息录入人员")
    reviewer = fields.Char(string="信息审核人员")
    qc_owner = fields.Char(string="品管责任人")
    final_reviewer = fields.Char(string="审核人员")
    evaluation_staff = fields.Char(string="评析人员")
    evaluation_result = fields.Char(string="评析结果")
    judgement = fields.Selection(
        [("pass", "合格"), ("fail", "不合格"), ("pending", "待判定")], string="判定", default="pending"
    )
    nonconformity_qty = fields.Char(string="不合格数量")
    nonconformity_reason = fields.Text(string="不合格原因")
    problem_description = fields.Text(string="问题描述")
    responsibility = fields.Char(string="责任归属")
    solution = fields.Text(string="解决方案")
    deadline = fields.Date(string="整改期限")
    rectification_result = fields.Text(string="整改结果")
    special_note = fields.Text(string="特殊情况备注")
    special_packaging = fields.Text(string="特殊打包记录")

    customer_unit = fields.Char(string="做棒单位")
    tasting = fields.Char(string="评吸要求")
    retention_person = fields.Char(string="留样人员")
    retention_date = fields.Date(string="留样时间")
    lot_no = fields.Char(string="生产批号")
    label_diameter = fields.Char(string="标签粒径")
    min_particles = fields.Integer(
        string="最少核算粒数",
        help="内控表最少核算 + 规则增量（默认500，例外见粒数规则）；可手动修改，改客户/粒径会重算",
    )
    color_standard = fields.Char(string="色标")
    pressure_text = fields.Char(string="压力指标")
    ratio_text = fields.Char(string="压缩比范围")
    diameter_text = fields.Char(string="粒径指标")
    diameter_requirement = fields.Char(string="粒径要求")
    capsule_code = fields.Char(string="胶囊编号", required=True, index=True)
    capsule_name = fields.Char(string="胶囊名称")
    capsule_type = fields.Selection(
        [("product", "产品"), ("sample", "样品")], string="胶囊类型", default="product", required=True
    )
    qty = fields.Float(string="数量(kg)", digits=(12, 2))
    diameter = fields.Float(string="粒径(mm)", digits=(6, 2))
    flavor_code = fields.Char(string="香精编号", index=True)
    flavor_lot_no = fields.Char(string="香精批次号")
    color_requirement = fields.Char(string="颜色要求")
    sampling_object = fields.Selection(
        [("workshop3", "三车间"), ("process", "工艺部")], string="抽检对象", default="workshop3"
    )
    production_date = fields.Date(string="生产日期")
    note = fields.Text(string="备注")
    state = fields.Selection(
        [("draft", "草稿"), ("pending", "待建批"), ("batched", "已建批"), ("cancelled", "已取消")],
        default="draft",
        required=True,
    )
    batch_id = fields.Many2one("qa.batch", string="已生成批次", readonly=True)
    spec_id = fields.Many2one("qa.spec", string="内控规格", readonly=True)
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "qa_cap_order_attachment_rel",
        "order_id",
        "attachment_id",
        string="图片",
    )
    test_ids = fields.One2many("qa.test", "order_id", string="检验单")
    line_ids = fields.One2many("qa.test.line", "order_id", string="检测明细")
    judgement_ids = fields.One2many("qa.judgement", "order_id", string="判定明细")
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company)
    department_id = fields.Many2one("plat.department", default=lambda self: self.env.user.department_id)
    security_level = fields.Integer(default=2)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._ensure_customer(vals)
            if vals.get("capsule_code") and not vals.get("capsule_name"):
                product = self.env["product.product"].search(
                    [("default_code", "=", vals["capsule_code"])], limit=1
                )
                if product:
                    vals["capsule_name"] = product.name
        orders = super().create(vals_list)
        for order in orders:
            order._autofill_from_spec()
        return orders

    def _ensure_customer(self, vals):
        if vals.get("customer_id"):
            if not vals.get("customer_name"):
                partner = self.env["res.partner"].browse(vals["customer_id"])
                vals["customer_name"] = partner.name
            return vals
        name = vals.get("customer_name")
        if name:
            partner = self.env["res.partner"].search([("name", "=", name)], limit=1)
            if not partner:
                partner = self.env["res.partner"].create({"name": name})
            vals["customer_id"] = partner.id
        return vals

    def write(self, vals):
        if vals.get("customer_name") and not vals.get("customer_id"):
            self._ensure_customer(vals)
        res = super().write(vals)
        if not self.env.context.get("qa_autofill") and {"customer_name", "diameter"} & set(vals):
            for order in self:
                order.with_context(qa_autofill=True)._autofill_from_spec()
        return res

    def _find_spec(self):
        self.ensure_one()
        if not self.customer_name or not self.diameter:
            return self.env["qa.spec"]
        Spec = self.env["qa.spec"]
        spec = Spec.search(
            [("customer_name", "=", self.customer_name), ("order_diameter", "=", self.diameter), ("active", "=", True)],
            limit=1,
        )
        if not spec:
            spec = Spec.search(
                [("customer_name", "=", False), ("order_diameter", "=", self.diameter), ("active", "=", True)],
                limit=1,
            )
        return spec

    def _particle_delta(self):
        self.ensure_one()
        rule = self.env["qa.cap.particle.rule"].search(
            [("customer_name", "=", self.customer_name), ("active", "=", True)], limit=1
        )
        return rule.delta if rule else 500

    def _autofill_from_spec(self):
        for order in self:
            spec = order._find_spec()
            if not spec:
                continue
            vals = {
                "spec_id": spec.id,
                "pressure_text": spec.pressure_text or order.pressure_text,
                "ratio_text": spec.ratio_text or order.ratio_text,
                "diameter_text": spec.diameter_text or order.diameter_text,
                "diameter_requirement": spec.diameter_text or order.diameter_requirement,
                "min_particles": spec.min_particles + order._particle_delta() if spec.min_particles else order.min_particles,
            }
            order.with_context(qa_autofill=True).write(vals)

    def action_confirm(self):
        for order in self:
            if order.state != "draft":
                raise UserError("只有草稿订单可以确认待建")
            order.state = "pending"

    def action_cancel(self):
        for order in self:
            if order.state == "batched":
                raise UserError("已建批订单不能取消")
            order.state = "cancelled"

    def action_create_batch(self):
        self.ensure_one()
        if self.batch_id:
            raise UserError("该订单已生成批次")
        if self.state not in ("draft", "pending"):
            raise UserError("当前状态不能生成批次")
        product = self.env["product.product"].search([("default_code", "=", self.capsule_code)], limit=1)
        if not product:
            product = self.env["product.product"].create(
                {"name": self.capsule_name or self.capsule_code, "default_code": self.capsule_code, "type": "consu"}
            )
        partner = self.env["res.partner"].search([("name", "=", self.customer_name)], limit=1)
        if not partner:
            partner = self.env["res.partner"].create({"name": self.customer_name})
        spec = self.env["qa.spec"]
        if self.diameter:
            spec = spec.search(
                ["&", "|", ("customer_name", "=", self.customer_name), ("customer_name", "=", False),
                 ("order_diameter", "=", self.diameter)],
                limit=1,
            )
        batch = self.env["qa.batch"].create(
            {
                "product_id": product.id,
                "capsule_code": self.capsule_code,
                "customer_id": partner.id,
                "customer_name": self.customer_name,
                "flavor_code": self.flavor_code,
                "spec_id": spec.id if spec else False,
                "actual_diameter": self.diameter,
                "pressure_text": spec.pressure_text if spec else False,
                "ratio_text": spec.ratio_text if spec else False,
                "min_particles": spec.min_particles if spec else 0,
                "sampling_object": dict(self._fields["sampling_object"].selection).get(self.sampling_object),
                "qty": self.qty,
                "production_date": self.production_date,
                "origin": "order:%s" % self.id,
                "order_id": self.id,
            }
        )
        self.write({"batch_id": batch.id, "state": "batched"})
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.batch",
            "res_id": batch.id,
            "view_mode": "form",
        }

    def action_open_physical_import(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "导入物理指标",
            "res_model": "qa.cap.physical.import",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_id": self.id},
        }

    def action_open_image_import(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "图片识别",
            "res_model": "qa.cap.image.import",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_id": self.id},
        }

    def action_open_new_order(self):
        return {
            "type": "ir.actions.act_window",
            "name": "新建订单",
            "res_model": "qa.cap.order",
            "view_mode": "form",
            "target": "current",
            "context": {"default_state": "draft"},
        }
