from odoo import fields, models


class QaCapsuleParticleRule(models.Model):
    _name = "qa.cap.particle.rule"
    _table = "qa_cap_particle_rule"
    _description = "最少核算粒数规则"
    _order = "customer_name"

    customer_name = fields.Char(string="客户", required=True, index=True)
    delta = fields.Integer(string="在內控基础上增加", default=500, required=True)
    reason = fields.Char(string="原因")
    active = fields.Boolean(default=True)
