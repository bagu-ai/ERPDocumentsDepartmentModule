from odoo import fields, models


class QaCapsuleSchedule(models.Model):
    _name = "qa.cap.schedule"
    _description = "胶囊生产排产"
    _order = "workshop, order_ref, product_code"

    workshop = fields.Char(string="车间", required=True, index=True)
    schedule_date = fields.Date(string="排产时间")
    order_ref = fields.Char(string="订单/客户批次")
    customer_name = fields.Char(string="客户")
    product_code = fields.Char(string="产品编号")
    product_name = fields.Char(string="产品名称")
    flavor_code = fields.Char(string="香精编号", index=True)
    blend_flavor_code = fields.Char(string="掺配香精编号")
    color = fields.Char(string="颜色")
    order_diameter_text = fields.Char(string="粒径原文")
    order_diameter = fields.Float(string="粒径", digits=(6, 2))
    pressure_text = fields.Char(string="压力值")
    ratio_text = fields.Char(string="压缩比均值")
    min_particles = fields.Integer(string="与客户核算最少")
    tasting = fields.Char(string="评吸要求")
    machine = fields.Char(string="滴制机台")
    demand_qty = fields.Float(string="需求")
    completed_qty = fields.Float(string="已完成")
    pending_qty = fields.Float(string="待完成")
    note = fields.Char(string="其它")
    batch_id = fields.Many2one("qa.batch", string="已生成批次", readonly=True)
    source_file = fields.Char(string="来源文件")
    source_ref = fields.Char(string="来源位置")

    _uniq = models.Constraint(
        "unique (source_file, source_ref)",
        "同一来源位置只保留一条排产",
    )
    def action_create_batch(self):
        self.ensure_one()
        Product = self.env["product.product"]
        product = Product.search([("default_code", "=", self.product_code)], limit=1)
        if not product:
            product = Product.create({"name": self.product_name or self.product_code, "default_code": self.product_code, "type": "consu"})
        Partner = self.env["res.partner"]
        partner = Partner.search([("name", "=", self.customer_name)], limit=1) if self.customer_name else Partner
        if self.customer_name and not partner:
            partner = Partner.create({"name": self.customer_name})
        spec = self.env["qa.spec"]
        if self.order_diameter:
            spec = spec.search(
                ["&", "|", ("customer_name", "=", self.customer_name), ("customer_name", "=", False),
                 ("order_diameter", "=", self.order_diameter)],
                limit=1,
            )
        batch = self.env["qa.batch"].create({
            "product_id": product.id,
            "capsule_code": self.product_code,
            "customer_id": partner.id if partner else False,
            "customer_name": self.customer_name,
            "flavor_code": self.flavor_code,
            "spec_id": spec.id if spec else False,
            "actual_diameter": self.order_diameter,
            "machine": self.machine,
            "tasting": self.tasting,
            "qty": self.demand_qty,
            "origin": "schedule:%s" % self.id,
        })
        self.batch_id = batch.id
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.batch",
            "res_id": batch.id,
            "view_mode": "form",
        }
