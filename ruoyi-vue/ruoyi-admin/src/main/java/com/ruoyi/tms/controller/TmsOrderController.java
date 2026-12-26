package com.ruoyi.tms.controller;

import java.math.BigDecimal;
import java.util.List;
import javax.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import com.ruoyi.common.annotation.Log;
import com.ruoyi.common.core.controller.BaseController;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.common.core.page.TableDataInfo;
import com.ruoyi.common.enums.BusinessType;
import com.ruoyi.common.utils.poi.ExcelUtil;
import com.ruoyi.tms.domain.TmsOrder;
import com.ruoyi.tms.service.ITmsOrderService;
import com.ruoyi.tms.util.AddressUtils;

/**
 * 订单管理
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/order")
public class TmsOrderController extends BaseController
{
    @Autowired
    private ITmsOrderService orderService;

    /** 查询订单列表 */
    @PreAuthorize("@ss.hasPermi('tms:order:list')")
    @GetMapping("/list")
    public TableDataInfo list(TmsOrder tmsOrder)
    {
        startPage();
        List<TmsOrder> list = orderService.selectOrderList(tmsOrder);
        return getDataTable(list);
    }

    /** 查询可配载订单（未完全调度且存在剩余量） */
    @PreAuthorize("@ss.hasPermi('tms:order:list')")
    @GetMapping("/dispatchable")
    public TableDataInfo dispatchable(TmsOrder tmsOrder)
    {
        startPage();
        List<TmsOrder> list = orderService.selectDispatchableOrderList(tmsOrder);
        return getDataTable(list);
    }

    /** 导出订单列表 */
    @PreAuthorize("@ss.hasPermi('tms:order:export')")
    @Log(title = "订单管理", businessType = BusinessType.EXPORT)
    @PostMapping("/export")
    public void export(HttpServletResponse response, TmsOrder tmsOrder)
    {
        List<TmsOrder> list = orderService.selectOrderList(tmsOrder);
        ExcelUtil<TmsOrder> util = new ExcelUtil<TmsOrder>(TmsOrder.class);
        util.exportExcel(response, list, "订单数据");
    }

    /** 获取订单详细信息（含货品明细） */
    @PreAuthorize("@ss.hasPermi('tms:order:query')")
    @GetMapping(value = "/{orderId}")
    public AjaxResult getInfo(@PathVariable("orderId") Long orderId)
    {
        TmsOrder scopeQuery = new TmsOrder();
        scopeQuery.setOrderId(orderId);
        if (orderService.selectOrderList(scopeQuery).isEmpty())
        {
            return error("无权查看该订单");
        }
        return success(orderService.selectOrderById(orderId));
    }

    /** 新增订单 */
    @PreAuthorize("@ss.hasPermi('tms:order:add')")
    @Log(title = "订单管理", businessType = BusinessType.INSERT)
    @PostMapping
    public AjaxResult add(@RequestBody TmsOrder tmsOrder)
    {
        tmsOrder.setCreateBy(getUsername());
        orderService.insertOrder(tmsOrder);
        return success(tmsOrder);
    }

    /** 修改订单 */
    @PreAuthorize("@ss.hasPermi('tms:order:edit')")
    @Log(title = "订单管理", businessType = BusinessType.UPDATE)
    @PutMapping
    public AjaxResult edit(@RequestBody TmsOrder tmsOrder)
    {
        tmsOrder.setUpdateBy(getUsername());
        return toAjax(orderService.updateOrder(tmsOrder));
    }

    /** 删除订单 */
    @PreAuthorize("@ss.hasPermi('tms:order:remove')")
    @Log(title = "订单管理", businessType = BusinessType.DELETE)
    @DeleteMapping("/{orderIds}")
    public AjaxResult remove(@PathVariable Long[] orderIds)
    {
        return toAjax(orderService.deleteOrderByIds(orderIds));
    }

    /** 地址智能解析 */
    @PreAuthorize("@ss.hasPermi('tms:order:add')")
    @GetMapping("/parseAddress")
    public AjaxResult parseAddress(@RequestParam("address") String address)
    {
        if (address == null || address.trim().isEmpty())
        {
            return error("地址不能为空");
        }
        return success(AddressUtils.parse(address));
    }

    /** 地址智能解析（POST 兼容契约） */
    @PreAuthorize("@ss.hasPermi('tms:order:add')")
    @PostMapping("/parseAddress")
    public AjaxResult parseAddressByPost(@RequestBody java.util.Map<String, String> body)
    {
        String address = body == null ? null : body.get("address");
        if (address == null || address.trim().isEmpty())
        {
            return error("地址不能为空");
        }
        return success(AddressUtils.parse(address));
    }

    /** 运输距离测算 */
    @PreAuthorize("@ss.hasPermi('tms:order:add')")
    @GetMapping("/calculateDistance")
    public AjaxResult calculateDistance(@RequestParam("shipAddress") String shipAddress,
            @RequestParam("recvAddress") String recvAddress)
    {
        return buildDistanceResult(shipAddress, recvAddress);
    }

    /** 运输距离测算（POST 兼容契约） */
    @PreAuthorize("@ss.hasPermi('tms:order:add')")
    @PostMapping("/calculateDistance")
    public AjaxResult calculateDistanceByPost(@RequestBody java.util.Map<String, String> body)
    {
        if (body == null)
        {
            return error("参数不能为空");
        }
        return buildDistanceResult(body.get("shipAddress"), body.get("recvAddress"));
    }

    private AjaxResult buildDistanceResult(String shipAddress, String recvAddress)
    {
        if (shipAddress == null || recvAddress == null)
        {
            return error("始发地和目的地不能为空");
        }
        BigDecimal distance = AddressUtils.estimateDistance(shipAddress, recvAddress);
        AjaxResult result = AjaxResult.success();
        if (distance == null)
        {
            result.put("distanceKm", 0);
            result.put("estimated", false);
            result.put("message", "无法识别城市，请手工填写运输距离");
        }
        else
        {
            result.put("distanceKm", distance);
            result.put("estimated", true);
        }
        return result;
    }
}
