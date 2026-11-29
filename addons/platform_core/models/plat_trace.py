from odoo import api, fields, models


class PlatTrace(models.Model):
    _name = "plat.trace"
    _description = "数据溯源关系"
    _order = "id desc"

    source_model = fields.Char(required=True, index=True)
    source_id = fields.Integer(required=True, index=True)
    source_display = fields.Char(compute="_compute_display", store=False)
    target_model = fields.Char(required=True, index=True)
    target_id = fields.Integer(required=True, index=True)
    target_display = fields.Char(compute="_compute_display", store=False)
    relation = fields.Selection(
        [
            ("created_from", "由…创建"),
            ("derived", "由…派生"),
            ("attached", "关联附件"),
            ("approved_by", "审批"),
        ],
        default="derived",
        required=True,
    )
    note = fields.Char()

    @api.depends("source_model", "source_id", "target_model", "target_id")
    def _compute_display(self):
        for rec in self:
            rec.source_display = rec._display_of(rec.source_model, rec.source_id)
            rec.target_display = rec._display_of(rec.target_model, rec.target_id)

    @api.model
    def _display_of(self, model, res_id):
        if not model or not res_id:
            return ""
        try:
            record = self.env[model].sudo().browse(res_id).exists()
            return record.display_name if record else ""
        except Exception:
            return ""

    @api.model
    def link(self, source, target, relation="derived", note=None):
        """记录一条 source -> target 的溯源边（幂等：同一对记录不重复写）。"""
        vals = {
            "source_model": source._name,
            "source_id": source.id,
            "target_model": target._name,
            "target_id": target.id,
            "relation": relation,
            "note": note,
        }
        domain = [
            ("source_model", "=", vals["source_model"]),
            ("source_id", "=", vals["source_id"]),
            ("target_model", "=", vals["target_model"]),
            ("target_id", "=", vals["target_id"]),
            ("relation", "=", relation),
        ]
        existing = self.sudo().search(domain, limit=1)
        return existing or self.sudo().create(vals)

    @api.model
    def related_traces(self, record):
        """返回与该记录相关的溯源边（上游 + 下游）。"""
        return self.sudo().search(
            [
                "|",
                "&",
                ("source_model", "=", record._name),
                ("source_id", "=", record.id),
                "&",
                ("target_model", "=", record._name),
                ("target_id", "=", record.id),
            ]
        )


class PlatTraceMixin(models.AbstractModel):
    _name = "plat.trace.mixin"
    _description = "溯源混入"

    def action_view_traces(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "关联数据",
            "res_model": "plat.trace",
            "view_mode": "list,form",
            "domain": [
                "|",
                "&",
                ("source_model", "=", self._name),
                ("source_id", "=", self.id),
                "&",
                ("target_model", "=", self._name),
                ("target_id", "=", self.id),
            ],
            "context": {"create": False},
        }
