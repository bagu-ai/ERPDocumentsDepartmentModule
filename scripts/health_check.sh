#!/usr/bin/env bash
# 检查两个 Odoo 实例与 Agent
set -euo pipefail
for port in 8069 8070; do
  code=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:${port}/web/login")
  echo "odoo:${port} -> ${code}"
done
curl -fsS http://127.0.0.1:8000/health && echo
