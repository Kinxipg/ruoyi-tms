<#
.SYNOPSIS
    TMS 全链路演示脚本（承运商派车 -> 提货 -> 回单提交 -> 管理端驳回 -> 承运商重新提交 -> 管理端审核通过）

.DESCRIPTION
    用真实 HTTP 调用驱动运行中的后端，把「运单状态机 + 回单审核闭环」完整走一遍，
    并把每一步的关键数据打印出来，可直接作为现场演示或验收脚本使用。

    前置条件：
      1. 后端已启动（默认 http://127.0.0.1:8082）
      2. 已导入 sql/tms_schema.sql 与 sql/tms_demo_data.sql（存在一张待提货运单 YS202611300003）

.EXAMPLE
    # 只演示承运商端（无管理端 token 时，驳回/通过步骤会输出提示并跳过）
    powershell -File .\scripts\api-demo-flow.ps1

.EXAMPLE
    # 完整演示：管理端 token 可从前端登录后浏览器的 Admin-Token Cookie 中获取
    powershell -File .\scripts\api-demo-flow.ps1 -AdminToken "eyJhbGciOi..."
#>
param(
    [string]$BaseUrl = "http://127.0.0.1:8082",
    [string]$AdminToken,
    [string]$CarrierUsername = "carrier01",
    [string]$CarrierPassword = "111111"
)

$ErrorActionPreference = "Stop"

function Read-ResponseText {
    param($Response)
    if ($null -eq $Response) { return "" }
    if ($Response.RawContentStream) {
        return [Text.Encoding]::UTF8.GetString($Response.RawContentStream.ToArray())
    }
    return [string]$Response
}

function Invoke-Tms {
    param([string]$Method, [string]$Path, $Body = $null, [string]$Token)
    $params = @{ Method = $Method; Uri = "$BaseUrl$Path"; UseBasicParsing = $true; TimeoutSec = 30 }
    if ($Token) { $params.Headers = @{ Authorization = "Bearer $Token" } }
    if ($null -ne $Body) {
        $json = if ($Body -is [string]) { $Body } else { $Body | ConvertTo-Json -Depth 10 -Compress }
        $params.Body = [Text.Encoding]::UTF8.GetBytes($json)
        $params.ContentType = "application/json; charset=utf-8"
    }
    $text = ""
    try {
        $text = Read-ResponseText (Invoke-WebRequest @params)
    }
    catch {
        $webResp = $_.Exception.Response
        if ($null -ne $webResp) {
            $reader = New-Object IO.StreamReader($webResp.GetResponseStream(), [Text.Encoding]::UTF8)
            $text = $reader.ReadToEnd()
            $reader.Close()
        }
        else {
            return [pscustomobject]@{ code = 599; msg = $_.Exception.Message; data = $null; rows = $null }
        }
    }
    if ([string]::IsNullOrWhiteSpace($text)) {
        return [pscustomobject]@{ code = 599; msg = "空响应"; data = $null; rows = $null }
    }
    try { return $text | ConvertFrom-Json }
    catch { return [pscustomobject]@{ code = 598; msg = $text; data = $null; rows = $null } }
}

function Step {
    param([string]$Title)
    Write-Host ""
    Write-Host "────────────────────────────────────────────────────────────"
    Write-Host "▶ $Title"
    Write-Host "────────────────────────────────────────────────────────────"
}

function Ok {
    param([string]$Text)
    Write-Host "  ✔ $Text" -ForegroundColor Green
}

function Info {
    param([string]$Text)
    Write-Host "  · $Text" -ForegroundColor Cyan
}

function Warn {
    param([string]$Text)
    Write-Host "  ! $Text" -ForegroundColor Yellow
}

# ------------------------------------------------------------------
# 1. 承运商登录
# ------------------------------------------------------------------
Step "1 / 8  承运商登录（carrier01）"
$login = Invoke-Tms -Method POST -Path "/tms/app/login" -Body @{ username = $CarrierUsername; password = $CarrierPassword }
if ($login.code -ne 200) { throw "承运商登录失败：$($login.msg)" }
$token = $login.data.token
$carrier = $login.data
$profile = Invoke-Tms -Method GET -Path "/tms/app/getInfo" -Token $token
$company = $profile.data.carrier
Ok ("登录成功：{0}（承运商ID {1}，结算方式 {2}，税率 {3}%，票种 {4}）" -f $company.carrierName, $company.carrierId, $company.settleType, $company.taxRate, $company.invoiceType)

# ------------------------------------------------------------------
# 2. 找到待提货运单
# ------------------------------------------------------------------
Step "2 / 8  查询待提货运单（status=20）"
$pending = Invoke-Tms -Method GET -Path "/tms/app/shipment/list?status=20&pageNum=1&pageSize=10" -Token $token
if ($pending.code -ne 200 -or $pending.total -lt 1) { throw "没有待提货运单，请先导入 sql/tms_demo_data.sql" }
$shipment = $pending.rows[0]
$shipmentId = $shipment.shipmentId
Ok ("待提货运单：{0}（计划 {1} 吨，当前状态 {2}）" -f $shipment.shipmentNo, $shipment.planShipQty, $shipment.status)

# ------------------------------------------------------------------
# 3. 派车信息录入
# ------------------------------------------------------------------
Step "3 / 8  录入派车信息（司机 + 车辆，快照由服务端生成）"
$drivers = Invoke-Tms -Method GET -Path "/tms/app/driver/list?status=0" -Token $token
$vehicles = Invoke-Tms -Method GET -Path "/tms/app/vehicle/list?status=0" -Token $token
$driver = $drivers.data[0]
$vehicle = $vehicles.data[0]
$assign = Invoke-Tms -Method POST -Path "/tms/app/shipment/assign" -Token $token -Body @{
    shipmentId = $shipmentId; driverId = $driver.driverId; vehicleId = $vehicle.vehicleId
}
if ($assign.code -ne 200) { throw "派车失败：$($assign.msg)" }
$detail = Invoke-Tms -Method GET -Path "/tms/app/shipment/$shipmentId" -Token $token
$s = $detail.data.shipment
Ok ("派车成功：司机 {0}（{1}），车辆 {2}（{3}）" -f $s.driverName, $s.driverPhone, $s.plateNo, $s.vehicleType)
Info ("可用操作：" + ($detail.data.actions -join " / "))

# ------------------------------------------------------------------
# 4. 提货确认（20 -> 30）
# ------------------------------------------------------------------
Step "4 / 8  提货确认（状态 20 → 30，写入发货时间与磅单号）"
$shipTime = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
$pickup = Invoke-Tms -Method POST -Path "/tms/app/shipment/pickup" -Token $token -Body @{
    shipmentId = $shipmentId; shipTime = $shipTime; companyPodNo = "GS-DEMO-0001"
}
if ($pickup.code -ne 200) { throw "提货失败：$($pickup.msg)" }
$detail = Invoke-Tms -Method GET -Path "/tms/app/shipment/$shipmentId" -Token $token
Ok ("提货成功：发货时间 {0}，运单状态 {1}" -f $detail.data.shipment.shipTime, $detail.data.shipment.status)

# ------------------------------------------------------------------
# 5. 承运商提交回单（待审核）
# ------------------------------------------------------------------
Step "5 / 8  承运商提交签收回单（进入待审核）"
$signQty = [decimal]$detail.data.shipment.planShipQty - 0.1
$pod = Invoke-Tms -Method POST -Path "/tms/app/shipment/podByUrl" -Token $token -Body @{
    shipmentId = $shipmentId
    signQty = $signQty
    companyPodNo = "GS-DEMO-0001"
    signPhoto = "/profile/upload/2026/11/30/sign-demo.png"
    reweightPhoto = "/profile/upload/2026/11/30/reweight-demo.png"
    remark = "演示：现场签收，短量 0.1 吨"
}
if ($pod.code -ne 200) { throw "回单提交失败：$($pod.msg)" }
Ok ("回单已提交：签收数量 {0} 吨，状态 待审核" -f $signQty)

# ------------------------------------------------------------------
# 6. 管理端驳回
# ------------------------------------------------------------------
Step "6 / 8  管理端驳回回单（必须填写驳回原因）"
if (-not $AdminToken) {
    Warn "未提供 -AdminToken，跳过管理端驳回与审核通过两步；可从前端登录后的 Admin-Token Cookie 取值后重跑。"
    Write-Host ""
    Write-Host "演示结束（承运商端已完成派车 → 提货 → 回单提交）。" -ForegroundColor Yellow
    exit 0
}
$pods = Invoke-Tms -Method GET -Path "/tms/pod/list?auditStatus=0&pageNum=1&pageSize=50" -Token $AdminToken
$target = @($pods.rows) | Where-Object { $_.shipmentId -eq $shipmentId } | Select-Object -First 1
if (-not $target) { throw "未找到该运单的待审核回单（返回码 $($pods.code)：$($pods.msg)）" }
$podId = $target.podId
$reject = Invoke-Tms -Method POST -Path "/tms/pod/audit" -Token $AdminToken -Body @{
    podId = $podId; auditStatus = "2"; auditRemark = "演示：复磅单照片不清晰，请重新上传。"
}
if ($reject.code -ne 200) { throw "驳回失败：$($reject.msg)" }
Ok "驳回成功：承运商端将看到驳回原因"

# ------------------------------------------------------------------
# 7. 承运商重新提交（审核信息应被清空）
# ------------------------------------------------------------------
Step "7 / 8  承运商查看驳回原因并重新提交"
$detail = Invoke-Tms -Method GET -Path "/tms/app/shipment/$shipmentId" -Token $token
$rejected = $detail.data.pod
Ok ("驳回可见：审核状态 {0}，驳回原因「{1}」" -f $rejected.auditStatus, $rejected.auditRemark)
$resubmit = Invoke-Tms -Method POST -Path "/tms/app/shipment/podByUrl" -Token $token -Body @{
    shipmentId = $shipmentId
    signQty = $signQty
    companyPodNo = "GS-DEMO-0002"
    signPhoto = "/profile/upload/2026/11/30/sign-demo.png"
    reweightPhoto = "/profile/upload/2026/11/30/reweight-demo.png"
    remark = "演示：已按驳回意见重新上传"
}
if ($resubmit.code -ne 200) { throw "重新提交失败：$($resubmit.msg)" }
$detail = Invoke-Tms -Method GET -Path "/tms/app/shipment/$shipmentId" -Token $token
$again = $detail.data.pod
$cleared = (-not $again.auditRemark) -and (-not $again.auditBy) -and (-not $again.auditTime)
Ok ("重新提交成功：审核状态 {0}，旧的审核信息已清空：{1}" -f $again.auditStatus, $cleared)

# ------------------------------------------------------------------
# 8. 管理端审核通过（运单 -> 40 已签收）
# ------------------------------------------------------------------
Step "8 / 8  管理端审核通过（运单关闭为已签收）"
$approve = Invoke-Tms -Method POST -Path "/tms/pod/audit" -Token $AdminToken -Body @{
    podId = $podId; auditStatus = "1"; auditRemark = "演示：复核通过"
}
if ($approve.code -ne 200) { throw "审核失败：$($approve.msg)" }
$detail = Invoke-Tms -Method GET -Path "/tms/app/shipment/$shipmentId" -Token $token
$final = $detail.data.shipment
Ok ("运单已签收：状态 {0}，签收数量 {1} 吨，签收时间 {2}" -f $final.status, $final.signQty, $final.signTime)

Write-Host ""
Write-Host "全链路演示完成：派车 → 提货 → 回单提交 → 驳回 → 重新提交 → 审核通过。" -ForegroundColor Green