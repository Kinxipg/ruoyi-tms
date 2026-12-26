# TMS 一键开发环境启动脚本 v2（MySQL-3307 / Redis-6379 / 后端-8082 / 管理端-8090 / 移动端 H5-8091 / AI 侧车-8000）
#
# 用法（PowerShell 5.1 或 7 均可）：
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start-dev.ps1              # 全部拉起
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start-dev.ps1 -Build       # 先 mvn package 再拉起
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start-dev.ps1 -Swagger     # 后端额外打开 Swagger 文档
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start-dev.ps1 -SkipApp -SkipAssistant   # 只起后端+管理端
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start-dev.ps1 -Health       # 只看各端口/接口健康，不做任何改动
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start-dev.ps1 -Stop         # 停掉 8082/8090/8091/8000
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start-dev.ps1 -Stop -StopAll # 连 MySQL/Redis 一起停
#
# 说明：
#   * 本机 Node 为 24，webpack4 需要 --openssl-legacy-provider；uni-app CLI 需要 UNI_CLI_CONTEXT/UNI_INPUT_DIR。
#   * Redis 不在 Windows 侧，在 WSL(Ubuntu) 里；WSL 发行版空闲会自动关停导致 Redis 掉线，
#     所以这里用 `service redis-server start; exec sleep infinity` 常驻保活。这是后端反复启动失败的头号原因。
#   * 端口就绪判定一律轮询真实 HTTP 接口，不用固定 sleep。
#   * 移动端另有 HBuilderX 方式（端口 9090，带热更新），见脚本末尾提示。

param(
  [switch]$Build,
  [switch]$SkipApp,
  [switch]$SkipAssistant,
  [switch]$Swagger,
  [switch]$Stop,
  [switch]$StopAll,
  [switch]$Health
)

$ErrorActionPreference = 'SilentlyContinue'

$root        = Split-Path -Parent $PSScriptRoot
$jdk8        = if ($env:JAVA_HOME) { $env:JAVA_HOME } else { 'C:\Program Files\Java\jdk8' }
$mysqlHome   = if ($env:MYSQL_HOME) { $env:MYSQL_HOME } else { 'C:\mysql' }
$pythonExe   = if ($env:PYTHON_EXE) { $env:PYTHON_EXE } else { 'python' }
$wslDistro   = 'Ubuntu'
$logs        = Join-Path $root '_logs'
$jar         = Join-Path $root 'ruoyi-vue\ruoyi-admin\target\ruoyi-admin.jar'
$assistantDir = Join-Path $root 'assistant-service'
New-Item -ItemType Directory -Force $logs | Out-Null

# ---------- 基础工具 ----------
function Test-Port([int]$p) {
  return [bool](Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue)
}
function Kill-Port([int]$p) {
  Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique |
    ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
}
function Test-Http([string]$url, [int]$timeoutSec = 5) {
  try {
    $r = Invoke-WebRequest $url -UseBasicParsing -TimeoutSec $timeoutSec
    return [int]$r.StatusCode
  } catch { return 0 }
}
function Wait-Port([int]$p, [int]$seconds) {
  for ($i = 0; $i -lt $seconds; $i++) { if (Test-Port $p) { return $true }; Start-Sleep -Seconds 1 }
  return $false
}
function Wait-Http([string]$url, [int]$seconds) {
  for ($i = 0; $i -lt $seconds; $i++) { if ((Test-Http $url) -eq 200) { return $true }; Start-Sleep -Seconds 1 }
  return $false
}

function Show-Health {
  Write-Host ''
  Write-Host '==> 健康检查' -ForegroundColor Cyan
  $items = @(
    @{ Name = 'MySQL      :3307'; Port = 3307; Url = '' },
    @{ Name = 'Redis      :6379'; Port = 6379; Url = '' },
    @{ Name = '后端接口   :8082'; Port = 8082; Url = 'http://localhost:8082/tms/app/dict/tms_license_type' },
    @{ Name = '管理端 UI  :8090'; Port = 8090; Url = 'http://localhost:8090/' },
    @{ Name = '移动端 H5  :8091'; Port = 8091; Url = 'http://localhost:8091/static/preview.html' },
    @{ Name = 'AI 智能填报:8000'; Port = 8000; Url = 'http://127.0.0.1:8000/health' }
  )
  $bad = 0
  foreach ($it in $items) {
    $portOk = Test-Port $it.Port
    $httpOk = $true
    if ($it.Url -ne '') { $httpOk = ((Test-Http $it.Url) -eq 200) }
    $ok = $portOk -and $httpOk
    if (-not $ok) { $bad++ }
    $mark = if ($ok) { 'UP  ' } else { 'DOWN' }
    $color = if ($ok) { 'Green' } else { 'Red' }
    Write-Host ("  [{0}] {1}  端口={2} 接口={3}" -f $mark, $it.Name, $portOk, $(if ($it.Url -eq '') { 'n/a' } else { $httpOk })) -ForegroundColor $color
  }
  Write-Host ''
  Write-Host '管理后台   http://localhost:8090          admin / admin123（验证码：算术题）' -ForegroundColor Green
  Write-Host '移动端 H5  http://localhost:8091/static/preview.html   carrier01 / 111111  carrier02 / 111111' -ForegroundColor Green
  Write-Host '后端接口   http://localhost:8082' -ForegroundColor Green
  Write-Host ('Druid 监控 http://localhost:8082/druid    ruoyi / Tms@Druid#2026') -ForegroundColor Green
  if ($Swagger) { Write-Host 'Swagger    http://localhost:8082/swagger-ui/index.html' -ForegroundColor Green }
  Write-Host "日志目录   $logs" -ForegroundColor Green
  Write-Host ''
  Write-Host 'HBuilderX 方式跑移动端（热更新，端口 9090）：' -ForegroundColor DarkGray
  Write-Host ('  & "HBuilderX cli.exe" launch web --project "{0}\ruoyi-app" --ui true --browser Chrome' -f $root) -ForegroundColor DarkGray
  return $bad
}

# ---------- -Stop ----------
if ($Stop) {
  Write-Host '==> 停止开发服务' -ForegroundColor Cyan
  foreach ($p in 8090, 8091, 8000, 8082) {
    Kill-Port $p
    Write-Host ("  已停止端口 {0} : {1}" -f $p, (-not (Test-Port $p)))
  }
  if ($StopAll) {
    Write-Host '  停止 WSL 内 redis...' -ForegroundColor Yellow
    & wsl.exe -d $wslDistro -u root -- bash -lc 'service redis-server stop' 2>&1 | Out-Null
    Write-Host '  停止 MySQL 3307...' -ForegroundColor Yellow
    Get-Process mysqld -ErrorAction SilentlyContinue | Stop-Process -Force
  }
  Write-Host '  完成。' -ForegroundColor Green
  exit 0
}

# ---------- -Health ----------
if ($Health) {
  [void](Show-Health)
  exit 0
}

# ---------- [1/5] 依赖：MySQL 3307 + Redis 6379 ----------
Write-Host '==> [1/5] 依赖检查（MySQL 3307 / Redis 6379）' -ForegroundColor Cyan

if (-not (Test-Port 3307)) {
  Write-Host '  mysql 3307 未监听，启动本机实例...' -ForegroundColor Yellow
  Start-Process "$mysqlHome\bin\mysqld.exe" -ArgumentList "--defaults-file=$root\_mysql\my3307.ini" -WindowStyle Hidden
  [void](Wait-Port 3307 30)
}
Write-Host ("  mysql 3307 : " + (Test-Port 3307))

if (-not (Test-Port 6379)) {
  Write-Host '  redis 6379 未监听，启动 WSL 内 redis-server 并保活...' -ForegroundColor Yellow
  Start-Process 'wsl.exe' `
    -ArgumentList '-d', $wslDistro, '-u', 'root', '--', 'bash', '-lc', 'service redis-server start >/dev/null 2>&1; exec sleep infinity' `
    -WindowStyle Hidden
  [void](Wait-Port 6379 30)
}
Write-Host ("  redis 6379 : " + (Test-Port 6379))
if (-not (Test-Port 6379)) {
  Write-Host '  [致命] Redis 未起来，后端会在启动时抛 PoolException。请检查 WSL：wsl -d Ubuntu -u root -- service redis-server status' -ForegroundColor Red
}

# ---------- [2/5] 后端 8082 ----------
Write-Host '==> [2/5] 后端 Spring Boot :8082' -ForegroundColor Cyan
if ($Build) {
  Write-Host '  停止占用 jar 的 java 进程并重新打包...' -ForegroundColor Yellow
  Get-Process java -ErrorAction SilentlyContinue | Stop-Process -Force
  Start-Sleep -Seconds 2
  Push-Location (Join-Path $root 'ruoyi-vue')
  $env:JAVA_HOME = $jdk8
  & mvn -q '-DskipTests' '-Dmaven.test.skip=true' package
  Pop-Location
}
if (-not (Test-Path $jar)) {
  Write-Host '  未找到 ruoyi-admin.jar，请先执行：scripts\start-dev.ps1 -Build' -ForegroundColor Red
} else {
  Kill-Port 8082
  $javaTmp = Join-Path $root '_tmp\java-tmp'
  New-Item -ItemType Directory -Force $javaTmp | Out-Null
  $jArgs = @('-Dfile.encoding=UTF-8', "-Djava.io.tmpdir=$javaTmp", '-jar', $jar, '--server.port=8082')
  if ($Swagger) { $jArgs += '--swagger.enabled=true' }
  Start-Process "$jdk8\bin\java.exe" -ArgumentList $jArgs -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logs 'backend.log') `
    -RedirectStandardError (Join-Path $logs 'backend-err.log')
  Write-Host '  已启动，等待接口就绪...' -NoNewline
  $ok = Wait-Http 'http://localhost:8082/tms/app/dict/tms_license_type' 90
  Write-Host ''
  if ($ok) { Write-Host '  backend 8082 : UP' -ForegroundColor Green }
  else {
    Write-Host '  backend 8082 : 启动失败/超时，日志尾部：' -ForegroundColor Red
    Get-Content (Join-Path $logs 'backend.log') -Tail 25
  }
}

# ---------- [3/5] 管理端 8090 ----------
Write-Host '==> [3/5] 管理前端 :8090' -ForegroundColor Cyan
Kill-Port 8090
$env:NODE_OPTIONS = '--openssl-legacy-provider'
$env:VUE_APP_BACKEND_URL = 'http://localhost:8082'
$env:BROWSER = 'none'
Start-Process 'npm.cmd' -ArgumentList 'run', 'dev', '--', '--port', '8090', '--no-open' `
  -WorkingDirectory (Join-Path $root 'ruoyi-vue\ruoyi-ui') -WindowStyle Hidden `
  -RedirectStandardOutput (Join-Path $logs 'ui.log') -RedirectStandardError (Join-Path $logs 'ui-err.log')
Write-Host '  已启动，等待编译...' -NoNewline
$ok = Wait-Http 'http://localhost:8090/' 180
Write-Host ''
Write-Host ('  ruoyi-ui 8090 : ' + $(if ($ok) { 'UP' } else { 'DOWN（看 _logs\ui.log）' })) -ForegroundColor $(if ($ok) { 'Green' } else { 'Red' })

# ---------- [4/5] 移动端 H5 8091 ----------
if (-not $SkipApp) {
  Write-Host '==> [4/5] 移动端 H5 :8091' -ForegroundColor Cyan
  Kill-Port 8091
  $appDir = Join-Path $root 'ruoyi-app'
  $env:NODE_OPTIONS = '--openssl-legacy-provider'
  $env:PORT = '8091'
  $env:UNI_CLI_CONTEXT = $appDir
  $env:UNI_INPUT_DIR = (Join-Path $appDir 'src')
  Start-Process 'npm.cmd' -ArgumentList 'run', 'dev:h5' `
    -WorkingDirectory $appDir -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logs 'app.log') -RedirectStandardError (Join-Path $logs 'app-err.log')
  Write-Host '  已启动，等待编译...' -NoNewline
  $ok = Wait-Http 'http://localhost:8091/static/preview.html' 240
  Write-Host ''
  Write-Host ('  ruoyi-app 8091: ' + $(if ($ok) { 'UP' } else { 'DOWN（看 _logs\app.log）' })) -ForegroundColor $(if ($ok) { 'Green' } else { 'Red' })
}

# ---------- [5/5] AI 智能填报侧车 8000 ----------
if (-not $SkipAssistant) {
  Write-Host '==> [5/5] AI 智能填报侧车 :8000' -ForegroundColor Cyan
  if (-not (Test-Path $pythonExe)) {
    Write-Host "  未找到 python：$pythonExe，跳过" -ForegroundColor Yellow
  } elseif (-not (Test-Path (Join-Path $assistantDir 'app\main.py'))) {
    Write-Host "  未找到 $assistantDir\app\main.py，跳过" -ForegroundColor Yellow
  } else {
    Kill-Port 8000
    # 用 run-assistant.py（SelectorEventLoop）启动：它会自动读仓库根 .llm-relay.json 的网关模型
    Start-Process $pythonExe -ArgumentList (Join-Path $assistantDir 'scripts\run-assistant.py'), '--host', '127.0.0.1', '--port', '8000' `
      -WorkingDirectory $assistantDir -WindowStyle Hidden `
      -RedirectStandardOutput (Join-Path $logs 'assistant.log') `
      -RedirectStandardError (Join-Path $logs 'assistant-err.log')
    Write-Host '  已启动，等待 /health...' -NoNewline
    $ok = Wait-Http 'http://127.0.0.1:8000/health' 60
    Write-Host ''
    Write-Host ('  assistant 8000: ' + $(if ($ok) { 'UP' } else { 'DOWN（看 _logs\assistant.log）' })) -ForegroundColor $(if ($ok) { 'Green' } else { 'Red' })
  }
}

# ---------- 汇总 ----------
[void](Show-Health)
