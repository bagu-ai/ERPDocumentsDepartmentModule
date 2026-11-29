from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .qa_fla_utils import PLACEHOLDER, normalize_key


class QaFlaIncoming(models.Model):
    """来料报检行：属于一张报检单头（qa.fla.receipt），按（单头, 行号）唯一。"""

    _name = "qa.fla.incoming"
    _description = "香精来料报检行"
    _order = "receipt_id desc, line_no"

    name = fields.Char(string="行号标识", required=True, default="New", index=True)
    receipt_id = fields.Many2one(
        "qa.fla.receipt", string="报检单", required=True, ondelete="cascade", index=True
    )
    receipt_no = fields.Char(related="receipt_id.receipt_no", store=True, string="报检号", index=True)
    origin_receipt_no = fields.Char(related="receipt_id.origin_receipt_no", store=True, string="原单号")
    line_no = fields.Integer(string="单内序号", default=1, required=True)
    line_ref_text = fields.Char(string="行号原文")
    # 导入期临时分组键：同一次导入同组的行落到同一单头
    receipt_key = fields.Char(string="导入分组键", help="仅导入时使用，不落库业务含义", store=False)

    source_id = fields.Many2one("qa.fla.source", string="报检单原件", index=True)
    reference_source_id = fields.Many2one("qa.fla.source", string="到货台账参考原件")
    supplier_id = fields.Many2one("res.partner", string="供应商")
    supplier_source_id = fields.Many2one("qa.fla.source", string="厂家报告原件")
    history_id = fields.Many2one("qa.fla.incoming", string="参考历史记录")
    standard_candidate_id = fields.Many2one("qa.fla.standard", string="拟选标样")
    standard_id = fields.Many2one("qa.fla.standard", string="采用标样")
    standard_scope = fields.Char(string="标样适用性", default=PLACEHOLDER)
    standard_new = fields.Boolean(string="本次新增标样")
    # 标样免出作用于"这一笔来料"（执行单），并留痕
    standard_waived = fields.Boolean(string="标样免出")
    waived_by = fields.Many2one("res.users", string="免出确认人")
    waived_at = fields.Datetime(string="免出时间")
    waive_reason = fields.Char(string="免出原因")

    batch_id = fields.Many2one(
        "qa.batch", string="共享批次", index=True, domain=[("batch_type", "=", "flavor")]
    )
    batch_name = fields.Char(related="batch_id.name", store=True, string="批次号")
    test_id = fields.Many2one("qa.test", string="共享检验")
    test_name = fields.Char(related="test_id.name", store=True, string="检验单号")

    material_id = fields.Many2one("qa.fla.material", string="物料", index=True)
    material_code = fields.Char(string="原料编号", index=True, help="保留前导零")
    material_name = fields.Char(string="原料名称", required=True)
    material_name_key = fields.Char(compute="_compute_name_key", store=True, index=True)
    cas_no = fields.Char(string="CAS 号")
    material_form = fields.Selection(
        [
            ("liquid", "液体"),
            ("solid", "固体"),
            ("unknown", "未识别"),
            ("other", "其他"),
        ],
        required=True,
        default="unknown",
        help="原件缺固/液栏时为未识别，草稿可先存，确认后再进检测",
    )
    form_confirmed = fields.Boolean(string="形态已确认")
    material_origin_kind = fields.Selection(
        [("self_made", "自产"), ("purchased", "外购"), ("consigned", "客供"), ("other", "其他")],
        default="purchased",
        string="物料来源类别",
    )
    report_department_id = fields.Many2one("plat.department", string="报检部门")

    lot_no = fields.Char(string="来料批号", index=True)
    production_date = fields.Date(string="原料生产日期")
    received_date = fields.Date(string="到货日期")
    document_date = fields.Date(string="报检日期")
    test_date = fields.Date(string="实际检测日期")
    evaluation_date = fields.Date(string="评价日期")
    quantity = fields.Float(string="到货数量", digits=(12, 3))
    quantity_text = fields.Char(string="数量原文")
    uom_id = fields.Many2one("uom.uom", string="单位")
    package_spec = fields.Char(string="包装规格")
    receipt_note = fields.Char(string="报检备注/保质期")

    # 到货检测台账定位：从台账某行可直接反查报检行
    arrival_sheet = fields.Char(string="台账页签")
    arrival_row = fields.Integer(string="台账行号", index=True)

    # 原文快照（真值在 qa_test_value，由服务回写）
    refractive_index_text = fields.Char(string="折光实测原文")
    density_text = fields.Char(string="密度实测原文")
    temperature_text = fields.Char(string="实测温度原文")
    color_text = fields.Char(string="颜色原文")
    gc_content_text = fields.Char(string="GC 含量原文")
    refractive_requirement_text = fields.Char(string="厂家折光范围原文")
    density_requirement_text = fields.Char(string="厂家密度范围原文")
    snapshot_synced_at = fields.Datetime(string="快照同步时间")

    conditions = fields.Text(string="检测条件")
    requirement_text = fields.Text(string="适用要求及限值")
    reference_hint = fields.Text(string="历史条件及要求候选")
    reference_locator = fields.Char(string="台账参考位置")
    report_locator = fields.Char(string="要求依据定位")
    taste_observation = fields.Text(string="香味闻香结果")
    aroma_observation = fields.Text(string="香气闻香结果")
    other_results = fields.Text(string="其他项目结果及方法")
    evaluation_person_id = fields.Many2one("res.users", string="评价人")
    evaluation_person = fields.Char(string="评价人原文")
    evaluation = fields.Text(string="来料评析记录")
    conditions_confirmed = fields.Boolean(string="已核实检测条件")
    conclusion = fields.Selection(
        [("pass", "合格"), ("fail", "不合格"), ("na", "不判定"), ("pending", "待判定")],
        default="pending",
        required=True,
    )
    disposition = fields.Selection(
        [
            ("accept", "让步接收"),
            ("return", "退货"),
            ("concession", "特采"),
            ("rework", "返工"),
            ("none", "未处理"),
        ],
        default="none",
    )
    disposition_ref = fields.Char(string="退货或让步依据")
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("pending_form", "形态待核"),
            ("submitted", "已报检"),
            ("testing", "检测中"),
            ("judged", "已判定"),
            ("closed", "已关闭"),
        ],
        default="draft",
        required=True,
    )
    reviewed_by = fields.Many2one("res.users", string="复核人")
    reviewed_at = fields.Datetime()
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    department_id = fields.Many2one("plat.department", default=lambda self: self.env.user.department_id)
    active = fields.Boolean(default=True)
    global_uid = fields.Char()
    origin_type = fields.Char(default="incoming_report")
    origin_id = fields.Integer()
    origin_name = fields.Char()
    basis_ids = fields.One2many("qa.fla.incoming.basis", "incoming_id", string="逐项依据")
    note = fields.Text()

    _line_uniq = models.Constraint(
        "unique (receipt_id, line_no)", "同一报检单内行号不能重复"
    )

    @api.constrains("state", "standard_id", "standard_candidate_id", "standard_waived")
    def _check_standard(self):
        """每笔来料都要走标样：采用标样 / 拟选标样 / 明确免出，三选一。"""
        for rec in self:
            if rec.state in ("submitted", "testing", "judged", "closed") and not (
                rec.standard_id or rec.standard_candidate_id or rec.standard_waived
            ):
                raise ValidationError(
                    "报检行 %s 未指定标样：请填采用标样、拟选标样，或勾选免出并写明原因"
                    % rec.name
                )

    @api.depends("material_name")
    def _compute_name_key(self):
        for rec in self:
            rec.material_name_key = normalize_key(rec.material_name)

    @api.model_create_multi
    def create(self, vals_list):
        Receipt = self.env["qa.fla.receipt"]
        for vals in vals_list:
            if not vals.get("receipt_id"):
                receipt_key = vals.pop("receipt_key", False)
                vals["receipt_id"] = Receipt._get_or_create(
                    receipt_no=vals.pop("receipt_no_input", False) or vals.pop("receipt_no", False),
                    receipt_key=receipt_key,
                    source_id=vals.get("source_id"),
                    supplier_id=vals.get("supplier_id"),
                    document_date=vals.get("document_date"),
                    received_date=vals.get("received_date"),
                    report_department_id=vals.get("report_department_id"),
                ).id
            receipt = Receipt.browse(vals["receipt_id"])
            if not vals.get("line_no"):
                vals["line_no"] = (max(receipt.line_ids.mapped("line_no")) if receipt.line_ids else 0) + 1
            vals["name"] = "%s-%02d" % (receipt.receipt_no, vals["line_no"])
            if not vals.get("material_id") and (vals.get("material_code") or vals.get("material_name")):
                vals["material_id"] = self._match_material(
                    vals.get("material_code"), vals.get("material_name"), vals.get("supplier_id")
                )
        return super().create(vals_list)

    @api.model
    def _match_material(self, code, name, supplier_id=False):
        """匹配顺序：厂家别名 → 通用别名 → 编号 → 名称键；匹配不到不猜。"""
        Material = self.env["qa.fla.material"]
        Alias = self.env["qa.fla.material.alias"]
        if code:
            alias = Alias.search(
                [("source_code", "=", code), ("supplier_id", "=", supplier_id or False)], limit=1
            ) or Alias.search([("source_code", "=", code), ("supplier_id", "=", False)], limit=1)
            if alias:
                return alias.material_id.id
            material = Material.search([("code", "=", code)], limit=1)
            if material:
                return material.id
        if name:
            material = Material.search([("name_key", "=", normalize_key(name))], limit=1)
            if material:
                return material.id
        return False

    # ---------- 检索服务（供只读/联合查询） ----------
    @api.model
    def find_by_material(self, code=False, date_from=False, date_to=False, lot_no=False,
                         limit=20, offset=0):
        """按 公司+物料编号（可选日期/批号）分页找报检行。"""
        domain = []
        if code:
            domain += ["|", ("material_code", "=", code), ("material_id.code", "=", code)]
        if lot_no:
            domain.append(("lot_no", "=", lot_no))
        if date_from:
            domain.append(("received_date", ">=", date_from))
        if date_to:
            domain.append(("received_date", "<=", date_to))
        return self.search(domain, limit=limit, offset=offset, order="received_date desc, id desc")

    @api.model
    def find_by_ledger(self, source_id, sheet=False, row=False, lot_no=False):
        """按台账版本+页签+物理行找报检行，返回三种形态：

        status = matched（已关联）/ conflict_candidate（同批号有候选，需人工确认）/ none（无对应）。
        每条带实测值、温度、标样号、原件位置，供资料组按权限读取。
        """
        domain = [("reference_source_id", "=", source_id)]
        if sheet:
            domain.append(("arrival_sheet", "=", sheet))
        if row:
            domain.append(("arrival_row", "=", row))
        found = self.search(domain, limit=1)
        if found:
            return {"status": "matched", "lines": [found.incoming_summary()]}
        if lot_no:
            candidates = self.search([("lot_no", "=", lot_no)], limit=10)
            if candidates:
                return {
                    "status": "conflict_candidate",
                    "lines": [],
                    "candidates": [c.incoming_summary() for c in candidates],
                }
        return {"status": "none", "lines": [], "candidates": []}

    def incoming_summary(self):
        """一行报检的可回传摘要（含实测、温度、标样、原件位置与版本）。"""
        self.ensure_one()
        values = {}
        if self.test_id:
            for value in self.test_id.line_ids.value_ids:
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
        return {
            "incoming_id": self.id,
            "name": self.name,
            "receipt_no": self.receipt_no,
            "origin_receipt_no": self.origin_receipt_no or "",
            "line_no": self.line_no,
            "material_code": self.material_code or "",
            "material_name": self.material_name,
            "material_form": self.material_form,
            "lot_no": self.lot_no or "",
            "received_date": str(self.received_date or ""),
            "production_date": str(self.production_date or ""),
            "standard_id": self.standard_id.id or False,
            "standard_name": self.standard_id.name or "",
            "standard_waived": self.standard_waived,
            "test_id": self.test_id.id or False,
            "test_state": self.test_id.state or False,
            "conclusion": self.conclusion,
            "state": self.state,
            "values": values,
            "source_id": self.source_id.id or False,
            "source_name": self.source_id.name or "",
            "source_version": self.source_id.version_label or "",
            "source_sha256": self.source_id.file_sha256 or "",
            "arrival_sheet": self.arrival_sheet or "",
            "arrival_row": self.arrival_row or False,
        }

    def action_sync_snapshot(self):
        """从内核测点值回写本行的原文快照（只读展示用）。"""
        for rec in self:
            if not rec.test_id:
                continue
            values = {}
            for value in rec.test_id.line_ids.value_ids:
                values.setdefault(value.measure_code, value.value_text or value.value_num)
            rec.write(
                {
                    "refractive_index_text": values.get("fla.refractive_index") or False,
                    "density_text": values.get("fla.density") or False,
                    "color_text": values.get("fla.color") or False,
                    "gc_content_text": values.get("fla.gc_content") or False,
                    "temperature_text": values.get("gen.temperature") or False,
                    "snapshot_synced_at": fields.Datetime.now(),
                }
            )
        return True
