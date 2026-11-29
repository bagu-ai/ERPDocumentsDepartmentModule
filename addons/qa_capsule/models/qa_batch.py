import io

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.binary import BinaryBytes


class QaBatch(models.Model):
    """胶囊批次扩展字段。

    注意：这是过渡期实现（_inherit 方式给内核表加列），P2 收敛为 qa.cap.batch 1:1 扩展表。
    香精只以"编号快照 + 可选批次外键"出现，主数据与台账归 qa_flavor，不在本模块建表。
    """

    _inherit = "qa.batch"

    capsule_code = fields.Char(string="胶囊编号", index=True)
    customer_name = fields.Char(string="客户名称")
    spec_id = fields.Many2one("qa.spec", string="内控规格")
    actual_diameter = fields.Float(string="实际粒径(mm)", digits=(6, 2))
    pressure_text = fields.Char(string="压力指标")
    ratio_text = fields.Char(string="压缩比范围")
    flavor_code = fields.Char(string="香精编号", index=True)
    flavor_batch_id = fields.Many2one(
        "qa.batch",
        string="香精批次",
        index=True,
        domain=[("batch_type", "=", "flavor")],
        help="指向内核批次（batch_type=flavor）；一个胶囊批次只对应一个香精编号/香精批次",
    )
    flavor_link_state = fields.Selection(
        [
            ("linked", "已关联具体香精批次"),
            ("code_only", "仅有香精编号"),
            ("none", "未关联香精"),
        ],
        compute="_compute_flavor_link_state",
        store=True,
        index=True,
        string="香精关联状态",
    )
    order_id = fields.Many2one("qa.cap.order", string="订单", index=True)
    color_code = fields.Char(string="颜色标识码")
    capsule_color = fields.Char(string="胶囊颜色")
    label_diameter = fields.Char(string="标签粒径")
    machine = fields.Char(string="滴制机台")
    tasting = fields.Char(string="评吸要求")
    sampling_object = fields.Char(string="抽检对象")
    min_particles = fields.Integer(string="最少核算粒数")
    retention_person = fields.Char(string="留样人员")

    @api.depends("flavor_batch_id", "flavor_code")
    def _compute_flavor_link_state(self):
        for rec in self:
            if rec.flavor_batch_id:
                rec.flavor_link_state = "linked"
            elif rec.flavor_code:
                rec.flavor_link_state = "code_only"
            else:
                rec.flavor_link_state = "none"

    @api.model
    def search_capsules_by_flavor(self, flavor_batch_id=False, flavor_code=False, limit=50, offset=0):
        """反查：哪些胶囊批次用了某批香精/某个香精编号（返回 dict，不返回记录集）。"""
        domain = [("batch_type", "=", "capsule")]
        if flavor_batch_id:
            domain.append(("flavor_batch_id", "=", flavor_batch_id))
        elif flavor_code:
            domain.append(("flavor_code", "=", flavor_code))
        batches = self.search(domain, limit=limit, offset=offset, order="production_date desc, id desc")
        return [
            {
                "batch_id": batch.id,
                "name": batch.name,
                "capsule_code": batch.capsule_code,
                "product": batch.product_id.display_name,
                "lot_no": batch.lot_no,
                "production_date": str(batch.production_date or ""),
                "flavor_code": batch.flavor_code,
                "flavor_batch_id": batch.flavor_batch_id.id or False,
                "flavor_link_state": batch.flavor_link_state,
                "state": batch.state,
            }
            for batch in batches
        ]

    # ---------- 香精台账：香精模块提供，胶囊模块调用（只读） ----------
    def _flavor_lot_no(self):
        self.ensure_one()
        if self.flavor_batch_id:
            return self.flavor_batch_id.lot_no
        return False

    def get_flavor_ledger_info(self, limit=20):
        """调用香精模块的只读摘要；未安装香精模块时返回空。"""
        self.ensure_one()
        if "qa.fla.production" not in self.env or not self.flavor_code:
            return []
        return self.env["qa.fla.production"].ledger_summary(
            self.flavor_code, self._flavor_lot_no(), limit=limit
        )

    def action_open_flavor_ledger(self):
        self.ensure_one()
        if not self.flavor_code:
            raise UserError("该批次没有香精编号，无法查看香精台账")
        if "qa.fla.production" not in self.env:
            raise UserError("香精模块未安装")
        domain = [("flavor_code", "=", self.flavor_code)]
        lot_no = self._flavor_lot_no()
        if lot_no:
            domain.append(("lot_no", "=", lot_no))
        return {
            "type": "ir.actions.act_window",
            "name": "香精台账（%s）" % self.flavor_code,
            "res_model": "qa.fla.production",
            "view_mode": "list,form",
            "domain": domain,
            "context": {"create": False, "edit": False, "delete": False},
        }

    def action_open_related(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "关联数据（%s）" % (self.capsule_code or self.name),
            "res_model": "plat.trace",
            "view_mode": "list,form",
            "domain": [
                "|",
                "&", ("source_model", "=", self._name), ("source_id", "=", self.id),
                "&", ("target_model", "=", self._name), ("target_id", "=", self.id),
            ],
        }

    def action_export_excel(self):
        from openpyxl import Workbook

        self.ensure_one()
        wb = Workbook()
        ws = wb.active
        ws.title = "批次"
        for key, value in [
            ("胶囊编号", self.capsule_code),
            ("产品编号", self.product_id.default_code),
            ("产品名称", self.product_id.name),
            ("香精编号", self.flavor_code),
            ("香精批次", self.flavor_batch_id.name or ""),
            ("生产日期", str(self.production_date or "")),
            ("生产批号", self.lot_no),
            ("客户", self.customer_name or (self.customer_id.name if self.customer_id else "")),
            ("数量", self.qty),
            ("机台", self.machine),
            ("评吸要求", self.tasting),
            ("粒径", self.actual_diameter),
            ("颜色", self.capsule_color),
            ("状态", self.state),
            ("判定", self.test_ids[:1].result if self.test_ids else ""),
        ]:
            ws.append([key, value])
        lines = wb.create_sheet("明细")
        lines.append(["检验单", "序号", "压力", "压陷量", "压缩比", "粒径"])
        for test in self.test_ids:
            for line in test.line_ids:
                lines.append([test.name, line.sequence, line.pressure, line.indentation, line.ratio, line.diameter])
        judgement = wb.create_sheet("判定")
        judgement.append(["检验单", "指标", "样本数", "合格数", "合格率", "均值", "标准差", "CV", "下限", "上限", "结果"])
        for test in self.test_ids:
            for j in test.judgement_ids:
                judgement.append([test.name, j.indicator, j.n_total, j.n_ok, j.pass_rate, j.mean, j.sd, j.cv, j.limit_min, j.limit_max, j.result])
        buf = io.BytesIO()
        wb.save(buf)
        attachment = self.env["ir.attachment"].create({
            "name": "%s.xlsx" % (self.capsule_code or self.name),
            "raw": BinaryBytes(buf.getvalue(), filename="%s.xlsx" % (self.capsule_code or self.name)),
            "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        })
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/%s?download=true" % attachment.id,
            "target": "self",
        }
