# 环境自检：PostgreSQL / Odoo 进程 / 8069 / 模块版本（可选：路由指纹比对）
#
#   .\scripts\dev_check.ps1                          # 5 秒：环境是否正常
#   .\scripts\dev_check.ps1 -Smoke                   # 再比对 27 条页面/接口指纹（约 +6 秒），不一致只警告
#   .\scripts\dev_check.ps1 -Smoke -Strict           # 不一致以退出码 1 结束（改完代码 / 发布前用）
#   .\scripts\dev_check.ps1 -Smoke -Baseline <文件>  # 指定基线（默认取与版本号同名的那份）
param(
    [int]$Port = 8069,
    [string]$Db = 'erp_qc_test',
    [switch]$Smoke,
    [switch]$Strict,
    [string]$Baseline = ''
)
Write-Host "=== 环境自检 ==="

$pg = Get-Process postgres -ErrorAction SilentlyContinue
Write-Host ("PostgreSQL: " + $(if ($pg) { "运行中" } else { "没在跑" }))

$odoo = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*odoo-bin*" }
Write-Host ("Odoo 进程: " + $(if ($odoo) { $odoo.Count } else { 0 }))

$open = Test-NetConnection -ComputerName 127.0.0.1 -Port $Port -InformationLevel Quiet -WarningAction SilentlyContinue
Write-Host ("端口 " + $Port + ": " + $(if ($open) { "可访问" } else { "不通" }))

if ($open) {
    try {
        $r = Invoke-WebRequest -Uri ("http://127.0.0.1:" + $Port + "/web/login") -UseBasicParsing -TimeoutSec 10
        Write-Host ("登录页: HTTP " + $r.StatusCode)
    } catch { Write-Host ("登录页失败: " + $_.Exception.Message) }
}

$version = ''
$manifest = "D:\odoo20\erp-qc\addons\qa_docs\__manifest__.py"
if (Test-Path $manifest) {
    $ver = (Get-Content $manifest -Encoding UTF8 | Select-String '"version"' | Select-Object -First 1).Line.Trim()
    Write-Host ("qa_docs " + $ver)
    if ($ver -match '"version"\s*:\s*"([^"]+)"') { $version = $Matches[1] }
}

$smokeCode = 0
if ($Smoke) {
    $root = Split-Path -Parent $PSScriptRoot
    $smokeScript = Join-Path $root 'scripts\smoke_routes.py'
    $python = 'D:\odoo20\venv\Scripts\python.exe'
    if (-not (Test-Path $python)) { $python = 'python' }

    if (-not $Baseline) {
        if ($version) { $Baseline = Join-Path $root ("scripts\smoke-baseline-" + $version + ".txt") }
        if (-not $Baseline -or -not (Test-Path $Baseline)) {
            $newest = Get-ChildItem (Join-Path $root 'scripts') -Filter 'smoke-baseline-*.txt' -ErrorAction SilentlyContinue |
                Sort-Object LastWriteTime -Descending | Select-Object -First 1
            if ($newest) { $Baseline = $newest.FullName }
        }
    }

    if (-not (Test-Path $smokeScript)) {
        Write-Host "路由指纹: 跳过（找不到 scripts\smoke_routes.py）"
    } elseif (-not $Baseline -or -not (Test-Path $Baseline)) {
        Write-Host ("路由指纹: 跳过（没有基线文件；先跑：python scripts\smoke_routes.py --out scripts\smoke-baseline-" + $version + ".txt）")
    } elseif (-not $open) {
        Write-Host ("路由指纹: 跳过（端口 " + $Port + " 不通）")
        $smokeCode = 2
    } else {
        # python 输出是 UTF-8，控制台默认按 GBK 解码会乱码，这里临时切一下
        $prevEnc = [Console]::OutputEncoding
        $prevPyEnc = $env:PYTHONIOENCODING
        try {
            [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
            $env:PYTHONIOENCODING = 'utf-8'
            $out = & $python $smokeScript --url ("http://127.0.0.1:" + $Port) --db $Db --baseline $Baseline --quiet 2>&1
            $smokeCode = $LASTEXITCODE
        } finally {
            [Console]::OutputEncoding = $prevEnc
            $env:PYTHONIOENCODING = $prevPyEnc
        }
        switch ($smokeCode) {
            0 { Write-Host ("路由指纹: OK — " + ($out | Select-Object -Last 1)) }
            1 {
                Write-Host "路由指纹: 与基线不一致 ——"
                $out | ForEach-Object { Write-Host ("  " + $_) }
                Write-Host ("  基线：" + $Baseline)
                Write-Host "  说明：改过页面/接口、或数据变了（批次/文档 id）；确认是有意的就重存基线。"
            }
            2 { Write-Host ("路由指纹: 无法比对（登录失败或服务不可用）—— " + ($out | Select-Object -Last 1)) }
            default {
                Write-Host ("路由指纹: 异常退出 " + $smokeCode)
                $out | ForEach-Object { Write-Host ("  " + $_) }
            }
        }
    }
}

Write-Host ""
Write-Host "版本页（登录后）：资料模块 → 系统信息（版本） 或 http://127.0.0.1:$Port/qa/docs/about"

if ($Strict -and $smokeCode -ne 0) { exit $smokeCode }
