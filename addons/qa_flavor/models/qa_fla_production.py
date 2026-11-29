from odoo import api, fields, models
from odoo.exceptions import UserError

from .qa_fla_utils import PLACEHOLDER, due_business_date, shanghai_date


class QaFlaProduction(models.Model):
    """车间批次登记：qa.batch(batch_type=flavor) 的 1:1 扩展。

    生产日取原表业务日（business_date），不靠 produced_at 直接截日（UTC 会错一天）；
    投料/放料/陈化时间分别保存。批号录错用更正字段留痕，不覆盖原值。
    """

    _name = "qa.fla.production"
    _description = "香精车间批次登记"
    _order = "business_date desc, id desc"

    name = fields.Char(string="批次登记键", required=True, default=PLACEHOLDER, index=True)
    batch_id = fields.Many2one(
        "qa.batch",
        string="内核批次",
        required=True,
        ondelete="cascade",
        index=True,
        domain=[("batch_type", "=", "flavor")],
    )
    batch_name = fields.Char(related="batch_id.name", store=True, string="批次号")
    test_id = fields.Many2one("qa.test", string="现行检验单")
    test_name = fields.Char(related="test_id.name", store=True, string="检验单号")
    source_id = fields.Many2one("qa.fla.source", string="车间台账原件", required=True, index=True)
    source_line_ref = fields.Char(string="原表行定位")
    source_batch_key = fields.Char(string="编号与批号关联键（导入幂等）", index=True)

    flavor_code = fields.Char(string="香精编号", required=True, index=True)
    flavor_name = fields.Char(string="香精名称")
    material_id = fields.Many2one("qa.fla.material", string="香精物料", index=True)
    lot_no = fields.Char(string="生产批号", default=PLACEHOLDER, index=True)
    business_date = fields.Date(
        string="生产业务日（原表 B 列）", index=True, help="原表登记的生产日，优先于投料时间推导"
    )

    quantity = fields.Float(string="重量", digits=(12, 3))
    quantity_kg = fields.Float(string="折合公斤", digits=(12, 3))
    uom_id = fields.Many2one("uom.uom", string="单位")
    produced_at = fields.Datetime(string="投料完成时间", required=True, default=fields.Datetime.now)
    release_at = fields.Datetime(string="放料时间")
    source_due_at = fields.Datetime(string="原台账陈化可用时间")
    due_at = fields.Datetime(string="排表基准时间")
    due_business_date = fields.Date(
        compute="_compute_due_business_date",
        store=True,
        string="排待检业务日（陈化时间 + 18:00 口径）",
    )
    test_date = fields.Date(string="实际检测日")

    document_kind = fields.Selection(
        [("sample", "样品"), ("product", "产品")], string="重量分类", default="product"
    )
    is_cp = fields.Boolean(string="CP 类")
    measured_cp_key = fields.Char(string="CP 匹配键", index=True, help="派生键，可重建")
    color = fields.Char(string="颜色")
    shading = fields.Char(string="遮光", help="仅旧数据核对用，不参与判定")
    tds_reading = fields.Char(string="TDS 原文")
    refraction_reading = fields.Char(string="折光指数原文")
    acid_entry = fields.Char(string="酸值/备注2 原文")
    density_note = fields.Char(string="密度读数及单位")
    ledger_annotation = fields.Char(string="台账备注")
    execution_route = fields.Char(string="台账规则分流")
    execution_policy = fields.Char(string="执行单处理")
    exception_reason = fields.Char(string="例外依据")
    schedule_basis = fields.Char(string="排表依据")
    feed_operator = fields.Char(string="投料人员")
    use_department = fields.Char(string="使用部门")

    # 标样免出（作用于这笔执行单，留痕）
    standard_waived = fields.Boolean(string="标样免出")
    waived_by = fields.Many2one("res.users", string="免出确认人")
    waived_at = fields.Datetime()
    waive_reason = fields.Char()

    # 录错更正：保留原值/原件行/正确批次/依据/确认人
    original_lot_no = fields.Char(string="原始批号（更正前）")
    original_row_ref = fields.Char(string="原始行定位")
    corrected_batch_id = fields.Many2one(
        "qa.batch", string="更正后批次", domain=[("batch_type", "=", "flavor")]
    )
    correction_reason = fields.Char(string="更正原因")
    correction_by = fields.Many2one("res.users", string="更正确认人")
    correction_at = fields.Datetime(string="更正时间")

    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("reviewed", "已复核"),
            ("pending_test", "待检验"),
            ("tested", "已检验"),
            ("released", "已放行"),
            ("excepted", "放行例外"),
        ],
        default="draft",
        required=True,
    )
    measurement_source_id = fields.Many2one("qa.fla.source", string="检测原件")
    measurement_ref = fields.Char(string="原件页/组/行")
    measurement_note = fields.Text(string="其他实测项目及条件")
    reviewed_by = fields.Many2one("res.users", string="复核人")
    reviewed_at = fields.Datetime()
    policy_confirmed_by = fields.Many2one("res.users", string="出单规则确认人")
    policy_confirmed_at = fields.Datetime()
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    department_id = fields.Many2one("plat.department", default=lambda self: self.env.user.department_id)
    active = fields.Boolean(default=True)
    global_uid = fields.Char()
    origin_type = fields.Char(default="workshop_ledger")
    origin_id = fields.Integer()
    origin_name = fields.Char()
    note = fields.Text()

    _batch_uniq = models.Constraint("unique (batch_id)", "一个内核批次只能有一条车间登记")

    @api.depends("due_at", "source_due_at", "produced_at")
    def _compute_due_business_date(self):
        # 签认口径：生产业务日取原表 B 列；排待检按"陈化时间"起算
        for rec in self:
            base = rec.source_due_at or rec.due_at or rec.produced_at
            rec.due_business_date = due_business_date(base) if base else False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("batch_id"):
                vals["batch_id"] = self._ensure_batch(vals).id
        return super().create(vals_list)

    @api.model
    def _ensure_batch(self, vals):
        """按业务键取或建香精批次；生产日优先用原表业务日。"""
        Batch = self.env["qa.batch"]
        Product = self.env["product.product"]
        code = (vals.get("flavor_code") or "").strip() or PLACEHOLDER
        material = self.env["qa.fla.material"].search(
            [("code", "=", code), ("active", "=", True)], limit=1
        )
        product = material.product_id if material else Product
        if not product:
            product = Product.search([("default_code", "=", code)], limit=1)
        if not product:
            product = Product.create(
                {"name": vals.get("flavor_name") or code, "default_code": code, "type": "consu"}
            )
        produced_at = vals.get("produced_at")
        if isinstance(produced_at, str):
            produced_at = fields.Datetime.to_datetime(produced_at)
        production_date = vals.get("business_date") or shanghai_date(produced_at)
        if isinstance(production_date, str):
            production_date = fields.Date.to_date(production_date)
        batch = Batch.find_batch("flavor", product.id, vals.get("lot_no"), production_date)
        if batch:
            return batch
        return Batch.create(
            {
                "batch_type": "flavor",
                "product_id": product.id,
                "lot_no": vals.get("lot_no") or PLACEHOLDER,
                "production_date": production_date,
                "qty": vals.get("quantity") or 0.0,
                "uom_id": vals.get("uom_id") or product.uom_id.id,
                "origin": "qa_fla_production",
                "origin_type": "workshop_ledger",
                "state": "running",
            }
        )

    def action_apply_correction(self):
        """录错批号更正：写对的批次 + 留痕，原值不被冲掉。"""
        for rec in self:
            if not rec.corrected_batch_id:
                raise UserError("请先选择更正后的批次")
            rec.write(
                {
                    "original_lot_no": rec.original_lot_no or rec.lot_no,
                    "original_row_ref": rec.original_row_ref or rec.source_line_ref,
                    "batch_id": rec.corrected_batch_id.id,
                    "lot_no": rec.corrected_batch_id.lot_no,
                    "correction_by": self.env.user.id,
                    "correction_at": fields.Datetime.now(),
                }
            )
        return True

    # ---------- 只读摘要（胶囊模块需要用到香精台账） ----------
    @api.model
    def ledger_summary(self, code, lot_no=False, limit=20):
        """按香精编号（可加批号）返回台账摘要：日期、批次、实测值与条件、检验状态。"""
        domain = [("flavor_code", "=", code)]
        if lot_no:
            domain.append(("lot_no", "=", lot_no))
        rows = self.search(domain, limit=limit, order="business_date desc, id desc")
        result = []
        for rec in rows:
            values = {}
            if rec.test_id:
                for value in rec.test_id.line_ids.value_ids:
                    values.setdefault(
                        value.measure_code,
                        {
                            "value_num": value.value_num,
                            "value_text": value.value_text,
                            "unit_text": value.unit_text,
                            "condition_num": value.condition_num,
                            "condition_unit": value.condition_unit,
                        },
                    )
            result.append(
                {
                    "ledger_id": rec.id,
                    "flavor_code": rec.flavor_code,
                    "flavor_name": rec.flavor_name,
                    "lot_no": rec.lot_no,
                    "business_date": str(rec.business_date or ""),
                    "produced_at": str(rec.produced_at or ""),
                    "release_at": str(rec.release_at or ""),
                    "batch_id": rec.batch_id.id or False,
                    "batch_name": rec.batch_name,
                    "test_id": rec.test_id.id or False,
                    "test_state": rec.test_id.state or False,
                    "test_result": rec.test_id.result or False,
                    "state": rec.state,
                    "values": values,
                }
            )
        return result

    def action_fetch_values(self):
        """把本行原文写入内核测点值（折光/TDS/酸值/密度），供判定使用。"""
        for rec in self:
            if not rec.test_id:
                raise UserError("请先建检验单（qa.test）再取数")
            values = []
            for seq, (code, text) in enumerate(
                [
                    ("fla.refractive_index", rec.refraction_reading),
                    ("fla.density", rec.density_note),
                    ("fla.tds", rec.tds_reading),
                    ("fla.acid_value", rec.acid_entry),
                ],
                1,
            ):
                if not text:
                    continue
                values.append(
                    {
                        "sequence": seq,
                        "measure_code": code,
                        "value_text": text,
                        "parse_state": "pending",
                    }
                )
            if values:
                rec.test_id.write_values(values)
        return True
