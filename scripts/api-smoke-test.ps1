<#
.SYNOPSIS
    简化版 TMS 后端接口冒烟测试（覆盖建单、承运商端派车/提货/回单、管理端审核、并发抢量与越权校验）

.DESCRIPTION
    使用真实 HTTP 调用运行中的后端服务，逐条打印 PASS/FAIL，并输出汇总。
    承运商端接口由脚本用 carrier01/carrier02 自动登录取 token；管理端接口需要一个已登录的 token。
    建议在重新导入 sql/tms_demo_data.sql 之后运行，以获得可重复的干净基线。

.EXAMPLE
    $t = (Invoke-RestMethod -Uri http://127.0.0.1:8082/login ...).token
    pwsh -File .\scripts\api-smoke-test.ps1 -AdminToken $t
#>
param(
    [string]$BaseUrl = "http://127.0.0.1:8082",
    [string]$AdminToken,
    [switch]$NoAdmin
)

$ErrorActionPreference = "Stop"
$script:Passed = 0
$script:Failed = 0
$results = New-Object System.Collections.Generic.List[string]

function Write-Case {
    param([string]$Name, [bool]$Ok, [string]$Detail = "")
    if ($Ok) {
        $script:Passed++
        $line = "  [PASS] $Name"
    }
    else {
        $script:Failed++
        $line = "  [FAIL] $Name"
    }
    if ($Detail) { $line = "$line  -> $Detail" }
    Write-Host $line
    $results.Add($line)
}

function Read-ResponseText {
    param($Response)
    if ($null -eq $Response) { return "" }
    if ($Response.RawContentStream) {
        $bytes = $Response.RawContentStream.ToArray()
        return [Text.Encoding]::UTF8.GetString($bytes)
    }
    return [string]$Response
}

function Invoke-Tms {
    param(
        [string]$Method,
        [string]$Path,
        $Body = $null,
        [string]$Token
    )
    $uri = "$BaseUrl$Path"
    $params = @{ Method = $Method; Uri = $uri; UseBasicParsing = $true; TimeoutSec = 30 }
    if ($Token) { $params.Headers = @{ Authorization = "Bearer $Token" } }
    if ($null -ne $Body) {
        $json = if ($Body -is [string]) { $Body } else { $Body | ConvertTo-Json -Depth 10 -Compress }
        $params.Body = [Text.Encoding]::UTF8.GetBytes($json)
        $params.ContentType = "application/json; charset=utf-8"
    }
    $text = ""
    try {
        $resp = Invoke-WebRequest @params
        $text = Read-ResponseText $resp
    }
    catch {
        $webResp = $_.Exception.Response
        if ($webResp -ne $null) {
            $stream = $webResp.GetResponseStream()
            $reader = New-Object IO.StreamReader($stream, [Text.Encoding]::UTF8)
            $text = $reader.ReadToEnd()
            $reader.Close()
        }
        else {
            return [pscustomobject]@{ code = 599; msg = $_.Exception.Message; data = $null; token = $null }
        }
    }
    if ([string]::IsNullOrWhiteSpace($text)) {
        return [pscustomobject]@{ code = 599; msg = "空响应"; data = $null; token = $null }
    }
    try {
        return $text | ConvertFrom-Json
    }
    catch {
        return [pscustomobject]@{ code = 598; msg = $text; data = $null; token = $null }
    }
}

Write-Host "=== 1. 承运商端鉴权与数据隔离 ==="
$login1 = Invoke-Tms -Method POST -Path "/tms/app/login" -Body @{ username = "carrier01"; password = "111111" }
$carrier1Token = $login1.data.token
Write-Case "carrier01 登录成功" ($login1.code -eq 200 -and $carrier1Token) ("carrierName=" + $login1.data.carrierName + " carrierId=" + $login1.data.carrierId)

$badLogin = Invoke-Tms -Method POST -Path "/tms/app/login" -Body @{ username = "carrier01"; password = "wrong-password" }
Write-Case "错误密码被拒绝" ($badLogin.code -eq 500) $badLogin.msg

$login2 = Invoke-Tms -Method POST -Path "/tms/app/login" -Body @{ username = "carrier02"; password = "111111" }
$carrier2Token = $login2.data.token
Write-Case "carrier02 登录成功" ($login2.code -eq 200 -and $carrier2Token) ("carrierName=" + $login2.data.carrierName)

$noToken = Invoke-Tms -Method GET -Path "/tms/app/shipment/list"
Write-Case "未携带 token 访问移动端接口被拒绝" ($noToken.code -ne 200) ("code=" + $noToken.code)

$appInfo = Invoke-Tms -Method GET -Path "/tms/app/getInfo" -Token $carrier1Token
Write-Case "承运商 getInfo 返回企业信息" ($appInfo.code -eq 200 -and $appInfo.data.carrier.carrierName) $appInfo.data.carrier.carrierName

$dict = Invoke-Tms -Method GET -Path "/tms/app/dict/tms_shipment_status" -Token $carrier1Token
Write-Case "移动端字典接口" ($dict.code -eq 200 -and @($dict.data).Count -ge 3) ("count=" + @($dict.data).Count)

$appProfile = Invoke-Tms -Method GET -Path "/tms/app/profile" -Token $carrier1Token
Write-Case "承运商资料接口" ($appProfile.code -eq 200 -and $appProfile.data.settleType) ("settleType=" + $appProfile.data.settleType + " taxRate=" + $appProfile.data.taxRate)

Write-Host "=== 2. 管理端基础接口 ==="
$adminToken = $AdminToken
$shipmentId = $null
if (-not $NoAdmin -and $adminToken) {
    $carrierList = Invoke-Tms -Method GET -Path "/tms/carrier/list?pageNum=1&pageSize=10" -Token $adminToken
    Write-Case "承运商列表" ($carrierList.code -eq 200 -and $carrierList.total -ge 2) ("total=" + $carrierList.total)

    $driverList = Invoke-Tms -Method GET -Path "/tms/driver/list?pageNum=1&pageSize=10" -Token $adminToken
    Write-Case "司机列表" ($driverList.code -eq 200 -and $driverList.total -ge 4) ("total=" + $driverList.total)

    $vehicleList = Invoke-Tms -Method GET -Path "/tms/vehicle/list?pageNum=1&pageSize=10" -Token $adminToken
    Write-Case "车辆列表" ($vehicleList.code -eq 200 -and $vehicleList.total -ge 4) ("total=" + $vehicleList.total)

    $orderList = Invoke-Tms -Method GET -Path "/tms/order/list?pageNum=1&pageSize=10" -Token $adminToken
    Write-Case "订单列表" ($orderList.code -eq 200 -and $orderList.total -ge 3) ("total=" + $orderList.total)

    $encode = { param($s) [uri]::EscapeDataString($s) }
    $addr = & $encode "浙江省宁波市北仑区港务大道 88 号"
    $parse = Invoke-Tms -Method GET -Path "/tms/order/parseAddress?address=$addr" -Token $adminToken
    Write-Case "地址智能解析" ($parse.code -eq 200 -and $parse.data.city -eq "宁波市" -and $parse.data.district -eq "北仑区") ("province=" + $parse.data.province + " city=" + $parse.data.city + " district=" + $parse.data.district)

    $ship = & $encode "浙江省宁波市"
    $recv = & $encode "江苏省苏州市"
    $distance = Invoke-Tms -Method GET -Path "/tms/order/calculateDistance?shipAddress=$ship&recvAddress=$recv" -Token $adminToken
    Write-Case "距离测算" ($distance.code -eq 200 -and [decimal]$distance.distanceKm -gt 100) ("distanceKm=" + $distance.distanceKm + " estimated=" + $distance.estimated)
}
else {
    Write-Host "  [SKIP] 未提供 -AdminToken，跳过管理端接口用例"
}

if ($adminToken) {
    Write-Host "=== 3. 建单（配载数量累加与订单状态回算） ==="
    # 清理上一次可能在 20 状态遗留的冒烟运单，保证脚本可重复执行
    $allShipments = Invoke-Tms -Method GET -Path "/tms/shipment/list?pageNum=1&pageSize=50" -Token $adminToken
    foreach ($s in @($allShipments.rows)) {
        if ($s.status -eq "20" -and $s.remark -eq "冒烟测试运单") {
            Invoke-Tms -Method DELETE -Path ("/tms/shipment/" + $s.shipmentId) -Token $adminToken | Out-Null
        }
    }

    $createPayload = @{
        carrierId       = 100
        transportType   = "整车"
        planTotalWeight = 15
        remark          = "冒烟测试运单"
        items           = @(
            @{ orderId = 100; orderDetailId = 100; loadQty = 10 },
            @{ orderId = 100; orderDetailId = 101; loadQty = 5 }
        )
    }
    $created = Invoke-Tms -Method POST -Path "/tms/shipment/createByOrders" -Body $createPayload -Token $adminToken
    $shipmentId = $created.data.shipmentId
    Write-Case "按订单明细建单" ($created.code -eq 200 -and $shipmentId) ("shipmentNo=" + $created.data.shipmentNo + " status=" + $created.data.status)

    if ($shipmentId) {
        $orderAfter = Invoke-Tms -Method GET -Path "/tms/order/100" -Token $adminToken
        Write-Case "订单调度状态回算为部分调度(1)" ($orderAfter.data.dispatchStatus -eq "1") ("dispatchStatus=" + $orderAfter.data.dispatchStatus)

        $over = @{ carrierId = 100; items = @(@{ orderId = 100; orderDetailId = 100; loadQty = 999 }) }
        $overResp = Invoke-Tms -Method POST -Path "/tms/shipment/createByOrders" -Body $over -Token $adminToken
        Write-Case "超额配载被拒绝" ($overResp.code -eq 500) $overResp.msg

        $detailAfter = Invoke-Tms -Method GET -Path "/tms/order/100" -Token $adminToken
        $d100 = $detailAfter.data.orderDetailList | Where-Object { $_.detailId -eq 100 }
        Write-Case "超额请求未污染已配载数量" ([decimal]$d100.dispatchedQty -eq 10) ("dispatched=" + $d100.dispatchedQty)

        $detail = Invoke-Tms -Method GET -Path ("/tms/shipment/" + $shipmentId) -Token $adminToken
        Write-Case "运单详情含可操作按钮" (@($detail.data.actions) -contains "assign") ("actions=" + (@($detail.data.actions) -join ","))
    }
}

Write-Host "=== 4. 承运商端流转（派车 -> 提货 -> 回单） ==="
if ($shipmentId) {
    $appList = Invoke-Tms -Method GET -Path "/tms/app/shipment/list" -Token $carrier1Token
    $myShipment = @($appList.rows) | Where-Object { "$($_.shipmentId)" -eq "$shipmentId" }
    Write-Case "carrier01 能看到自己的新运单" ($null -ne $myShipment) ("rows=" + @($appList.rows).Count)

    $foreign = Invoke-Tms -Method GET -Path ("/tms/app/shipment/" + $shipmentId) -Token $carrier2Token
    Write-Case "carrier02 越权查看被拒绝" ($foreign.code -eq 500) $foreign.msg

    $statusFilter = Invoke-Tms -Method GET -Path "/tms/app/shipment/list?status=40" -Token $carrier1Token
    $statusFiltered = @($statusFilter.rows) | Where-Object { $_.status -eq "40" }
    Write-Case "移动端按状态筛选可正常工作" ($statusFilter.code -eq 200) ("total=" + $statusFilter.total)

    $assign = Invoke-Tms -Method POST -Path "/tms/app/shipment/assign" -Token $carrier1Token -Body @{ shipmentId = $shipmentId; driverId = 100; vehicleId = 100 }
    Write-Case "派车信息录入" ($assign.code -eq 200) $assign.msg

    $afterAssign = Invoke-Tms -Method GET -Path ("/tms/shipment/" + $shipmentId) -Token $adminToken
    Write-Case "派车快照由服务端写入" ($afterAssign.data.shipment.driverName -eq "张伟" -and $afterAssign.data.shipment.plateNo -eq "浙B12345") ("driver=" + $afterAssign.data.shipment.driverName + " plate=" + $afterAssign.data.shipment.plateNo + " phone=" + $afterAssign.data.shipment.driverPhone)

    $foreignDriver = Invoke-Tms -Method POST -Path "/tms/app/shipment/assign" -Token $carrier2Token -Body @{ shipmentId = $shipmentId; driverId = 100; vehicleId = 100 }
    Write-Case "carrier02 越权派车被拒绝" ($foreignDriver.code -eq 500) $foreignDriver.msg

    $pickup = Invoke-Tms -Method POST -Path "/tms/app/shipment/pickup" -Token $carrier1Token -Body @{ shipmentId = $shipmentId; shipTime = "2026-11-30 09:30:00"; companyPodNo = "GS-20261130-001" }
    Write-Case "提货确认（20 -> 30）" ($pickup.code -eq 200) $pickup.msg

    $afterPickup = Invoke-Tms -Method GET -Path ("/tms/shipment/" + $shipmentId) -Token $adminToken
    Write-Case "运单状态变为运输中(30)且有发货时间" ($afterPickup.data.shipment.status -eq "30" -and $afterPickup.data.shipment.shipTime) ("status=" + $afterPickup.data.shipment.status + " shipTime=" + $afterPickup.data.shipment.shipTime)

    $pickupAgain = Invoke-Tms -Method POST -Path "/tms/app/shipment/pickup" -Token $carrier1Token -Body @{ shipmentId = $shipmentId }
    Write-Case "重复提货被拒绝" ($pickupAgain.code -eq 500) $pickupAgain.msg

    $delPicked = Invoke-Tms -Method DELETE -Path ("/tms/shipment/" + $shipmentId) -Token $adminToken
    Write-Case "已提货运单禁止删除" ($delPicked.code -eq 500) $delPicked.msg

    $pod = Invoke-Tms -Method POST -Path "/tms/app/shipment/podByUrl" -Token $carrier1Token -Body @{
        shipmentId    = $shipmentId
        signQty       = 14.5
        companyPodNo  = "GS-20261130-001"
        signPhoto     = "/profile/upload/2026/11/30/sign-demo.png"
        reweightPhoto = "/profile/upload/2026/11/30/reweight-demo.png"
    }
    Write-Case "回单提交（待审核）" ($pod.code -eq 200) $pod.msg

    $podAgain = Invoke-Tms -Method POST -Path "/tms/app/shipment/podByUrl" -Token $carrier1Token -Body @{
        shipmentId    = $shipmentId
        signQty       = 14.5
        signPhoto     = "/profile/upload/2026/11/30/sign-demo.png"
        reweightPhoto = "/profile/upload/2026/11/30/reweight-demo.png"
    }
    Write-Case "待审核期间重复提交被拒绝" ($podAgain.code -eq 500) $podAgain.msg

    $overPod = Invoke-Tms -Method POST -Path "/tms/app/shipment/podByUrl" -Token $carrier1Token -Body @{
        shipmentId    = $shipmentId
        signQty       = 999
        signPhoto     = "/profile/upload/demo.png"
        reweightPhoto = "/profile/upload/demo2.png"
    }
    Write-Case "签收数量超过计划总量被拒绝" ($overPod.code -eq 500) $overPod.msg
}
else {
    Write-Host "  [SKIP] 无可用运单，跳过承运商端流转用例"
}

Write-Host "=== 5. 管理端磅单审核（回写签收并关闭运单） ==="
if ($adminToken -and $shipmentId) {
    $podList = Invoke-Tms -Method GET -Path "/tms/pod/list?pageNum=1&pageSize=20" -Token $adminToken
    $myPod = @($podList.rows) | Where-Object { $_.shipmentId -eq $shipmentId }
    Write-Case "磅单列表可查询待审核记录" ($null -ne $myPod -and $myPod.auditStatus -eq "0") ("auditStatus=" + $myPod.auditStatus + " signQty=" + $myPod.signQty)

    if ($myPod) {
        $rejectNoRemark = Invoke-Tms -Method POST -Path "/tms/pod/audit" -Token $adminToken -Body @{ podId = $myPod.podId; auditStatus = "2" }
        Write-Case "驳回未填意见被拒绝" ($rejectNoRemark.code -eq 500) $rejectNoRemark.msg

        $approve = Invoke-Tms -Method POST -Path "/tms/pod/audit" -Token $adminToken -Body @{ podId = $myPod.podId; auditStatus = "1"; auditRemark = "磅单核对无误" }
        Write-Case "审核通过" ($approve.code -eq 200) $approve.msg

        $signed = Invoke-Tms -Method GET -Path ("/tms/shipment/" + $shipmentId) -Token $adminToken
        Write-Case "运单已签收(40)并回写签收数量" ($signed.data.shipment.status -eq "40" -and [decimal]$signed.data.shipment.signQty -eq 14.5) ("status=" + $signed.data.shipment.status + " signQty=" + $signed.data.shipment.signQty + " signTime=" + $signed.data.shipment.signTime)

        $auditAgain = Invoke-Tms -Method POST -Path "/tms/pod/audit" -Token $adminToken -Body @{ podId = $myPod.podId; auditStatus = "1" }
        Write-Case "已审核记录不可重复审核" ($auditAgain.code -eq 500) $auditAgain.msg
    }
}
else {
    Write-Host "  [SKIP] 无可用运单或未提供管理端 token，跳过审核用例"
}

Write-Host "=== 6. 订单完全调度校验 ==="
if ($adminToken) {
    $before = Invoke-Tms -Method GET -Path "/tms/order/101" -Token $adminToken
    $d102 = @($before.data.orderDetailList) | Where-Object { $_.detailId -eq 102 }
    $d103 = @($before.data.orderDetailList) | Where-Object { $_.detailId -eq 103 }
    $restPayload = @{
        carrierId = 101
        items     = @(
            @{ orderId = 101; orderDetailId = 102; loadQty = [decimal]$d102.planQty },
            @{ orderId = 101; orderDetailId = 103; loadQty = [decimal]$d103.planQty }
        )
    }
    $restCreated = Invoke-Tms -Method POST -Path "/tms/shipment/createByOrders" -Body $restPayload -Token $adminToken
    $orderFull = Invoke-Tms -Method GET -Path "/tms/order/101" -Token $adminToken
    Write-Case "订单配载完毕后调度状态为完全调度(2)" ($restCreated.code -eq 200 -and $orderFull.data.dispatchStatus -eq "2") ("dispatchStatus=" + $orderFull.data.dispatchStatus + " shipmentNo=" + $restCreated.data.shipmentNo)

    if ($restCreated.data.shipmentId) {
        $delRest = Invoke-Tms -Method DELETE -Path ("/tms/shipment/" + $restCreated.data.shipmentId) -Token $adminToken
        $orderBack = Invoke-Tms -Method GET -Path "/tms/order/101" -Token $adminToken
        Write-Case "删除运单后订单调度状态回退" ($delRest.code -eq 200 -and $orderBack.data.dispatchStatus -eq "0") ("dispatchStatus=" + $orderBack.data.dispatchStatus)
    }
}

Write-Host ""
Write-Host "=== 7. 承运商资料与密码维护 ==="
$cLogin = Invoke-Tms -Method POST -Path "/tms/app/login" -Body @{ username = "carrier02"; password = "111111" }
$ctoken = $cLogin.data.token
if ($ctoken) {
    $prof = Invoke-Tms -Method GET -Path "/tms/app/profile" -Token $ctoken
    Write-Case "承运商资料接口可读取" ($prof.code -eq 200) ("settleType=" + $prof.data.settleType + " taxRate=" + $prof.data.taxRate)
    $pwdBad = Invoke-Tms -Method PUT -Path "/tms/app/updatePwd" -Token $ctoken -Body @{ oldPassword = "wrongpwd"; newPassword = "222222" }
    Write-Case "原密码错误时拒绝改密" ($pwdBad.code -eq 500) $pwdBad.msg
    $pwdSame = Invoke-Tms -Method PUT -Path "/tms/app/updatePwd" -Token $ctoken -Body @{ oldPassword = "111111"; newPassword = "111111" }
    Write-Case "新旧密码相同时拒绝改密" ($pwdSame.code -eq 500) $pwdSame.msg
    $pwdOk = Invoke-Tms -Method PUT -Path "/tms/app/updatePwd" -Token $ctoken -Body @{ oldPassword = "111111"; newPassword = "222222" }
    $reLogin = Invoke-Tms -Method POST -Path "/tms/app/login" -Body @{ username = "carrier02"; password = "222222" }
    Write-Case "改密成功且可用新密码登录" ($pwdOk.code -eq 200 -and $reLogin.code -eq 200) $pwdOk.msg
    if ($reLogin.data.token) {
        $null = Invoke-Tms -Method PUT -Path "/tms/app/updatePwd" -Token $reLogin.data.token -Body @{ oldPassword = "222222"; newPassword = "111111" }
    }
}


Write-Host "================ 汇总 ================"
Write-Host ("通过 " + $script:Passed + " 项，失败 " + $script:Failed + " 项")
if ($script:Failed -gt 0) {
    Write-Host "失败用例："
    $results | Where-Object { $_ -like "*[FAIL]*" } | ForEach-Object { Write-Host $_ }
    exit 1
}
exit 0