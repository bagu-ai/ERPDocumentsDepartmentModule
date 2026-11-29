from odoo import api, fields, models

PLACEHOLDER = "-"


class QcBatch(models.Model):
    """批次（内核唯一批次事实源）：胶囊/香精/原料/成品都用这张表，batch_type 区分。

    业务键：company_id + batch_type + product_id + lot_no + production_date。
    缺失信息用占位符 "-"（文本）/ NULL（数值、日期），不伪造业务值。
    """

    _name = "qa.batch"
    _description = "批次"
    _inherit = ["plat.trace.mixin"]
    _order = "id desc"
    _rec_name = "name"

    name = fields.Char(required=True, copy=False, default="New", index=True)
    batch_type = fields.Selection(
        [("capsule", "胶囊"), ("flavor", "香精"), ("raw", "原料"), ("finished", "成品")],
        default="capsule",
        required=True,
        index=True,
    )
    product_id = fields.Many2one("product.product", required=True, index=True)
    lot_no = fields.Char(string="批号", index=True, default=PLACEHOLDER)
    production_date = fields.Date()
    qty = fields.Float(string="数量", digits="Product Unit of Measure")
    uom_id = fields.Many2one("uom.uom", string="单位")
    customer_id = fields.Many2one("res.partner", string="客户")
    supplier_id = fields.Many2one("res.partner", string="供应商")
    origin = fields.Char(string="来源")
    origin_type = fields.Char(string="来源类型", help="order / schedule / workshop_ledger / incoming_report")
    origin_id = fields.Integer(string="来源记录 ID")
    origin_name = fields.Char(string="来源名称")
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("running", "进行中"),
            ("tested", "已检验"),
            ("done", "已完成"),
            ("released", "已放行"),
            ("rejected", "不合格"),
            ("cancel", "已取消"),
        ],
        default="draft",
        required=True,
    )
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )
    department_id = fields.Many2one(
        "plat.department",
        string="部门",
        default=lambda self: self.env.user.department_id,
        index=True,
    )
    global_uid = fields.Char(string="全局标识", index=True, help="跨系统/跨库标识，集成时回填")
    note = fields.Text()
    security_level = fields.Integer(default=2, string="密级")
    test_ids = fields.One2many("qa.test", "batch_id", string="检验单")
    sample_ids = fields.One2many("qa.sample", "batch_id", string="样品")
    test_count = fields.Integer(compute="_compute_test_count")

    _batch_key = models.Constraint(
        "unique (company_id, batch_type, product_id, lot_no, production_date)",
        "同一公司+类型+产品+批号+生产日期只能有一个批次",
    )

    @api.depends("test_ids")
    def _compute_test_count(self):
        for rec in self:
            rec.test_count = len(rec.test_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "New":
                vals["name"] = self.env["plat.sequence"].next(
                    "qa.batch", name="批次", prefix="B/%(year)s/", padding=4
                )
            if vals.get("product_id") and not vals.get("uom_id"):
                product = self.env["product.product"].browse(vals["product_id"])
                vals["uom_id"] = product.uom_id.id
            if not vals.get("lot_no"):
                vals["lot_no"] = PLACEHOLDER
            if vals.get("origin_id") and not vals.get("origin_type"):
                vals["origin_type"] = vals.get("origin") or "manual"
        batches = super().create(vals_list)
        for batch in batches:
            self.env["plat.event"].emit(
                "qa.batch.created",
                {
                    "batch_id": batch.id,
                    "batch_type": batch.batch_type,
                    "name": batch.name,
                    "product_id": batch.product_id.id,
                    "lot_no": batch.lot_no,
                    "production_date": str(batch.production_date or ""),
                },
                aggregate_model="qa.batch",
                aggregate_id=batch.id,
                idempotency_key=batch.name,
                producer="qa_base",
            )
        return batches

    def init(self):
        """升级兼容：老库 qa_batch 没有 batch_type/lot_no 占位，先回填再让唯一约束生效。"""
        self.env.cr.execute(
            "UPDATE qa_batch SET batch_type = 'capsule' WHERE batch_type IS NULL"
        )
        self.env.cr.execute(
            "UPDATE qa_batch SET lot_no = %s WHERE lot_no IS NULL OR lot_no = ''",
            (PLACEHOLDER,),
        )

    @api.model
    def find_batch(self, batch_type, product_id, lot_no=None, production_date=None):
        """按业务键查批次（导入幂等用）。缺批号按占位符查。"""
        domain = [
            ("batch_type", "=", batch_type),
            ("product_id", "=", product_id),
            ("lot_no", "=", lot_no or PLACEHOLDER),
        ]
        if production_date:
            domain.append(("production_date", "=", production_date))
        return self.search(domain, limit=1)

    @api.model
    def get_batch_summary(self, batch_id):
        """跨模块只读摘要：不返回记录集，避免调用方持有写权限。"""
        batch = self.browse(batch_id).exists()
        if not batch:
            return {}
        return {
            "batch_id": batch.id,
            "name": batch.name,
            "batch_type": batch.batch_type,
            "product": batch.product_id.display_name,
            "lot_no": batch.lot_no,
            "production_date": str(batch.production_date or ""),
            "qty": batch.qty,
            "uom": batch.uom_id.display_name or "",
            "state": batch.state,
            "company_id": batch.company_id.id,
            "department_id": batch.department_id.id or False,
            "test_count": batch.test_count,
        }

    def action_start(self):
        self.write({"state": "running"})

    def action_done(self):
        self.write({"state": "done"})

    def action_release(self):
        self.write({"state": "released"})

    def action_cancel(self):
        self.write({"state": "cancel"})

    def action_create_test(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "新建检验单",
            "res_model": "qa.test",
            "view_mode": "form",
            "target": "current",
            "context": {"default_batch_id": self.id},
        }
