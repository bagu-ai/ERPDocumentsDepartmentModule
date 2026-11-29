# 从数据库移除 Odoo 应用商店菜单（在 Odoo shell 中执行）
# 用法：odoo-bin shell -d odoo_m1 --addons-path=... < scripts/remove_apps.py
for xid in [
    "base.menu_management",
    "base.menu_apps",
    "base.menu_module_tree",
    "base.menu_theme_store",
    "base.theme_store",
    "base.menu_third_party",
    "base.menu_view_base_module_update",
    "base.menu_view_base_module_upgrade",
    "base_import_module.menu_view_base_module_import",
    "base.menu_tests",
]:
    rec = env.ref(xid, raise_if_not_found=False)
    if rec:
        rec.unlink()
env.cr.commit()
print("apps menus removed")
