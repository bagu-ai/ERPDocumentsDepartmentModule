#!/usr/bin/env bash
# 本地安装/升级模块
set -euo pipefail
ODOO_BIN="${ODOO_BIN:-odoo-src/odoo/odoo-bin}"
ADDONS="${ADDONS:-odoo-src/odoo/addons,erp-qc/addons}"
DB="${DB:-odoo_qc}"
python "${ODOO_BIN}" -d "${DB}" --addons-path="${ADDONS}" -u platform_core,qa_base --stop-after-init
