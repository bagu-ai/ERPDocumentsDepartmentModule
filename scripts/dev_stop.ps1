# 停止 Odoo（不动 PostgreSQL）
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*odoo-bin*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; "已停止 PID " + $_.ProcessId }
Write-Host "Odoo 已停止（PostgreSQL 保持运行）"