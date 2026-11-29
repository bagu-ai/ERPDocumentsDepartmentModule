from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    department_id = fields.Many2one("plat.department", string="部门")
    job_title = fields.Char(string="岗位")
    job_level = fields.Selection(
        [
            ("staff", "员工"),
            ("supervisor", "主管"),
            ("manager", "经理"),
            ("director", "总监"),
        ],
        default="staff",
        required=True,
        string="职级",
    )
    clearance_level = fields.Integer(
        default=2,
        required=True,
        string="密级权限",
        help="1=公开 2=内部 3=敏感 4=个人；可查看密级不高于该值的记录",
    )
