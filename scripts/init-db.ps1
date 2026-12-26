# ---------------------------------------------------------------------------
# 若依 TMS 一键建库脚本：建库 → 导入若依基础表 → 导入 5 个 TMS 脚本 → 自动校验
#
# 目标（开发规划 3.7）：保证「全新数据库导入即可登录演示」。
#
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\init-db.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\init-db.ps1 -DbName tms_demo
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\init-db.ps1 -Force      # 先 DROP 再建（危险）
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\init-db.ps1 -SkipBase   # 库里已有 sys_* 时
#
# 默认连接：127.0.0.1:3307 root/123456（本机演示环境），可用参数覆盖。
#
# 实现说明（踩过的坑，勿改）：
#   1. 导入用 Start-Process 的 -RedirectStandardInput 直接喂文件，不要用管道 Write，
#      大文件（若依主 SQL 58KB）会触发 "The pipe has been ended"。
#   2. mysql 客户端的 stderr 警告（"Using a password on the command line"）会被 PowerShell
#      当成错误记录，所以统一重定向到临时文件再读，不依赖 $ErrorActionPreference。
# ---------------------------------------------------------------------------

param(
  [string]$DbName = 'ry-vue',
  [string]$DbHost = '127.0.0.1',
  [int]   $DbPort = 3307,
  [string]$DbUser = 'root',
  [string]$DbPass = '123456',
  [switch]$Force,
  [switch]$SkipBase
)

$ErrorActionPreference = 'Stop'

$root     = Split-Path -Parent $PSScriptRoot
$mysqlExe = if ($env:MYSQL_EXE) { $env:MYSQL_EXE } else { 'mysql.exe' }
$baseDir  = Join-Path $root 'ruoyi-vue\sql'
$tmsDir   = Join-Path $root 'sql'

# 导入顺序：建表 → 时间轴表 → 索引 → 表单 Schema 表 → Schema 出厂种子 → 菜单字典 → 演示数据
# 注意：tms_form_schema_seed.sql 由 tools\gen_schema_seed.py 从 assistant-service/schemas_data/*.yaml 生成，
#      改了 YAML 就重新生成一次：python tools\gen_schema_seed.py（--check 只校验不写文件）。
$tmsFiles = @(
  'tms_schema.sql',
  'tms_shipment_log.sql',
  'tms_indexes.sql',
  'tms_form_schema.sql',
  'tms_form_schema_seed.sql',
  'tms_menu_dict.sql',
  'tms_demo_data.sql'
)

function Write-Step($m) { Write-Host "==> $m" -ForegroundColor Cyan }
function Write-Ok($m)   { Write-Host "    [OK] $m" -ForegroundColor Green }
function Write-Warn2($m){ Write-Host "    [!!] $m" -ForegroundColor Yellow }

if (-not (Test-Path $mysqlExe)) {
  $c = Get-Command mysql -ErrorAction SilentlyContinue
  if ($c) { $mysqlExe = $c.Source } else { throw "找不到 mysql 客户端：$mysqlExe" }
}

function Get-MysqlArgLine {
  param([string]$Db)
  $a = @("--host=$DbHost", "--port=$DbPort", "--user=$DbUser", "--password=$DbPass", '--default-character-set=utf8mb4')
  if ($Db) { $a += $Db }
  return ($a -join ' ')
}

function Invoke-Mysql {
  # 执行一段 SQL（带 -e），返回标准输出最后一行
  param([string]$Sql, [string]$Db)

  $out = [System.IO.Path]::GetTempFileName()
  $err = [System.IO.Path]::GetTempFileName()
  try {
    $argLine = (Get-MysqlArgLine -Db $Db) + ' -e "' + ($Sql -replace '"', '\"') + '"'
    $p = Start-Process -FilePath $mysqlExe -ArgumentList $argLine -NoNewWindow -Wait -PassThru `
         -RedirectStandardOutput $out -RedirectStandardError $err
    $stdout = [System.IO.File]::ReadAllText($out, [System.Text.Encoding]::UTF8)
    $stderr = [System.IO.File]::ReadAllText($err, [System.Text.Encoding]::UTF8)
    $realErr = ($stderr -split "`r?`n" | Where-Object { $_ -and $_ -notmatch 'Using a password on the command line' }) -join "`n"
    if ($p.ExitCode -ne 0) { throw "mysql 执行失败 (exit=$($p.ExitCode))`nSQL: $Sql`n$realErr" }
    if ($realErr.Trim()) { Write-Warn2 "mysql 警告：$($realErr.Trim())" }
    return $stdout
  }
  finally {
    Remove-Item $out, $err -Force -ErrorAction SilentlyContinue
  }
}

function Import-SqlFile {
  param([string]$Path, [string]$Db)

  if (-not (Test-Path $Path)) { throw "SQL 文件不存在：$Path" }

  $out = [System.IO.Path]::GetTempFileName()
  $err = [System.IO.Path]::GetTempFileName()
  try {
    $argLine = (Get-MysqlArgLine -Db $Db) + ' --batch'
    $p = Start-Process -FilePath $mysqlExe -ArgumentList $argLine -NoNewWindow -Wait -PassThru `
         -RedirectStandardInput (Resolve-Path $Path).Path `
         -RedirectStandardOutput $out -RedirectStandardError $err
    $stdout = [System.IO.File]::ReadAllText($out, [System.Text.Encoding]::UTF8)
    $stderr = [System.IO.File]::ReadAllText($err, [System.Text.Encoding]::UTF8)
    $realErr = ($stderr -split "`r?`n" | Where-Object { $_ -and $_ -notmatch 'Using a password on the command line' }) -join "`n"
    if ($p.ExitCode -ne 0) { throw "导入失败 (exit=$($p.ExitCode))：$Path`n$realErr" }
    if ($realErr.Trim()) { Write-Warn2 "mysql 警告($([System.IO.Path]::GetFileName($Path)))：$($realErr.Trim())" }
    return $stdout
  }
  finally {
    Remove-Item $out, $err -Force -ErrorAction SilentlyContinue
  }
}

function Query-Scalar {
  param([string]$Sql, [string]$Db)
  $lines = @((Invoke-Mysql -Sql $Sql -Db $Db) -split "`r?`n" | Where-Object { $_.Trim() })
  if ($lines.Count -eq 0) { return '' }
  return $lines[$lines.Count - 1].Trim()
}

Write-Step "连接 MySQL $DbHost`:$DbPort (user=$DbUser)"
$exists = Query-Scalar -Sql "SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name='$DbName';"

if ($exists -eq '1' -and -not $Force) {
  Write-Warn2 "库 [$DbName] 已存在。确实要重建请加 -Force（会 DROP 整库）。"
  exit 2
}
if ($exists -eq '1' -and $Force) {
  Write-Warn2 "库 [$DbName] 已存在，-Force 生效：DROP DATABASE"
  Invoke-Mysql -Sql "DROP DATABASE ``$DbName``;" | Out-Null
}

Write-Step "创建数据库 $DbName (utf8mb4)"
Invoke-Mysql -Sql "CREATE DATABASE ``$DbName`` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;" | Out-Null
Write-Ok '已创建'

if (-not $SkipBase) {
  Write-Step '导入若依基础表（ruoyi-vue/sql）'
  foreach ($f in @('ry_20250522.sql', 'quartz.sql')) {
    Import-SqlFile -Path (Join-Path $baseDir $f) -Db $DbName | Out-Null
    Write-Ok "导入 $f"
  }
} else {
  Write-Warn2 '已跳过若依基础表（-SkipBase）：请自行确保 sys_user/sys_menu/sys_dict_* 存在'
}

Write-Step "导入 TMS 脚本（$($tmsFiles.Count) 个）"
foreach ($f in $tmsFiles) {
  Import-SqlFile -Path (Join-Path $tmsDir $f) -Db $DbName | Out-Null
  Write-Ok "导入 $f"
}

Write-Step '校验'
$checks = @(
  @('TMS 业务表数量', "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='$DbName' AND table_name LIKE 'tms\_%';", 10),
  @('表单Schema版本', "SELECT COUNT(*) FROM tms_form_schema WHERE status='online' AND del_flag='0';", 3),
  @('承运商数量',     "SELECT COUNT(*) FROM tms_carrier WHERE del_flag='0';", 2),
  @('司机数量',       "SELECT COUNT(*) FROM tms_driver WHERE del_flag='0';", 4),
  @('车辆数量',       "SELECT COUNT(*) FROM tms_vehicle WHERE del_flag='0';", 4),
  @('订单数量',       "SELECT COUNT(*) FROM tms_order WHERE del_flag='0';", 5),
  @('订单明细',       "SELECT COUNT(*) FROM tms_order_detail;", 9),
  @('运单数量',       "SELECT COUNT(*) FROM tms_shipment WHERE del_flag='0';", 3),
  @('回单数量',       "SELECT COUNT(*) FROM tms_pod_record;", 2),
  @('流转日志', "SELECT COUNT(*) FROM tms_shipment_log;", 12),
  @('tms 字典类型',   "SELECT COUNT(*) FROM sys_dict_type WHERE dict_type LIKE 'tms\_%';", 5),
  @('TMS 菜单数量',   "SELECT COUNT(*) FROM sys_menu WHERE menu_id BETWEEN 2000 AND 2099;", 12),
  @('承运商账号',     "SELECT COUNT(*) FROM tms_carrier WHERE login_name IN ('carrier01','carrier02');", 2),
  @('admin 账号',     "SELECT COUNT(*) FROM sys_user WHERE user_name='admin';", 1)
)

$fail = 0
foreach ($c in $checks) {
  $name = $c[0]; $sql = $c[1]; $expect = [int]$c[2]
  $raw = Query-Scalar -Sql $sql -Db $DbName
  $val = 0
  [void][int]::TryParse($raw, [ref]$val)
  $mark = 'OK '
  if ($val -lt $expect) { $mark = 'LOW'; $fail++ }
  Write-Host ("    {0} {1,-16} = {2}  (期望 >= {3})" -f $mark, $name, $val, $expect)
}

$pwdLen = Query-Scalar -Sql "SELECT IFNULL(LENGTH(password),0) FROM tms_carrier WHERE login_name='carrier01';" -Db $DbName
if ($pwdLen -ne '60') { Write-Warn2 "carrier01 密码不是 60 位 BCrypt（实际 $pwdLen）"; $fail++ }
else { Write-Host '    OK  承运商密码            = BCrypt(60)' }

if ($fail -gt 0) {
  Write-Host "`n建库完成，但存在 $fail 项未达预期，请看上行标记。" -ForegroundColor Red
  exit 1
}

Write-Host "`n全部校验通过，数据库 [$DbName] 已就绪。" -ForegroundColor Green
Write-Host '下一步：'
Write-Host '  1) 若库名不是 ry-vue，改 ruoyi-vue/ruoyi-admin/src/main/resources/application-druid.yml 的 url'
Write-Host '  2) powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start-dev.ps1'
Write-Host '  3) 管理端 admin/admin123；移动端 carrier01/111111 或 carrier02/111111'
exit 0
