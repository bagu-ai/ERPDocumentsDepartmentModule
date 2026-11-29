# 创建/重置系统管理员账号（在 Odoo shell 中执行）
# 用法：
#   ADMIN_LOGIN=qa_admin ADMIN_PASSWORD='强密码' \
#     odoo-bin shell -d odoo_m0 --addons-path=... < scripts/create_admin.py
import os

LOGIN = os.getenv("ADMIN_LOGIN", "qa_admin")
PASSWORD = os.getenv("ADMIN_PASSWORD", "")
assert PASSWORD, "ADMIN_PASSWORD 未设置"

Dept = env["plat.department"]
dept = Dept.search([("code", "=", "QA")], limit=1) or Dept.create({"name": "品管部", "code": "QA"})
group_xmlids = [
    "base.group_system",
    "base.group_erp_manager",
    "base.group_user",
    "base.group_no_one",
    "platform_core.group_platform_user",
    "qa_base.group_qa_manager",
    "qa_base.group_qa_user",
    "qa_base.group_qa_readonly",
]
gids = [env.ref(x).id for x in group_xmlids]
User = env["res.users"]
user = User.search([("login", "=", LOGIN)], limit=1)
vals = {
    "name": "系统管理员",
    "login": LOGIN,
    "password": PASSWORD,
    "email": "qa_admin@example.com",
    "department_id": dept.id,
    "job_title": "系统管理员",
    "job_level": "manager",
    "clearance_level": 4,
    "group_ids": [(6, 0, gids)],
}
if user:
    user.write(vals)
else:
    user = User.create(vals)
env.cr.commit()
print("ADMIN", user.id, user.login, "groups", len(user.group_ids), "dept", user.department_id.code)
