package com.ruoyi.tms.controller;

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
import org.springframework.web.bind.annotation.RestController;
import com.ruoyi.common.annotation.Log;
import com.ruoyi.common.core.controller.BaseController;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.common.core.page.TableDataInfo;
import com.ruoyi.common.enums.BusinessType;
import com.ruoyi.common.utils.poi.ExcelUtil;
import com.ruoyi.tms.domain.TmsShipment;
import com.ruoyi.tms.domain.dto.ShipmentCreateDto;
import com.ruoyi.tms.service.ITmsShipmentService;

/**
 * 运单管理（管理端）
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/shipment")
public class TmsShipmentController extends BaseController
{
    @Autowired
    private ITmsShipmentService shipmentService;

    /** 查询运单列表 */
    @PreAuthorize("@ss.hasPermi('tms:shipment:list')")
    @GetMapping("/list")
    public TableDataInfo list(TmsShipment tmsShipment)
    {
        startPage();
        List<TmsShipment> list = shipmentService.selectShipmentList(tmsShipment);
        return getDataTable(list);
    }

    /** 导出运单列表 */
    @PreAuthorize("@ss.hasPermi('tms:shipment:export')")
    @Log(title = "运单管理", businessType = BusinessType.EXPORT)
    @PostMapping("/export")
    public void export(HttpServletResponse response, TmsShipment tmsShipment)
    {
        List<TmsShipment> list = shipmentService.selectShipmentList(tmsShipment);
        ExcelUtil<TmsShipment> util = new ExcelUtil<TmsShipment>(TmsShipment.class);
        util.exportExcel(response, list, "运单数据");
    }

    /** 获取运单详细信息（含配载明细、回单、可操作按钮） */
    @PreAuthorize("@ss.hasPermi('tms:shipment:query')")
    @GetMapping(value = "/{shipmentId}")
    public AjaxResult getInfo(@PathVariable("shipmentId") Long shipmentId)
    {
        TmsShipment scopeQuery = new TmsShipment();
        scopeQuery.setShipmentId(shipmentId);
        if (shipmentService.selectShipmentList(scopeQuery).isEmpty())
        {
            return error("无权查看该运单");
        }
        return success(shipmentService.selectShipmentDetail(shipmentId));
    }

    /** 运单流转时间轴（创建/接单/派车/提货/回单/审核全过程，按发生顺序升序） */
    @PreAuthorize("@ss.hasPermi('tms:shipment:query')")
    @GetMapping(value = "/{shipmentId}/timeline")
    public AjaxResult timeline(@PathVariable("shipmentId") Long shipmentId)
    {
        TmsShipment scopeQuery = new TmsShipment();
        scopeQuery.setShipmentId(shipmentId);
        if (shipmentService.selectShipmentList(scopeQuery).isEmpty())
        {
            return error("无权查看该运单");
        }
        return AjaxResult.success(shipmentService.selectTimeline(shipmentId));
    }

    /** 按订单货品明细建单（配载） */
    @PreAuthorize("@ss.hasPermi('tms:shipment:add')")
    @Log(title = "运单管理", businessType = BusinessType.INSERT)
    @PostMapping("/createByOrders")
    public AjaxResult createByOrders(@RequestBody ShipmentCreateDto dto)
    {
        TmsShipment shipment = shipmentService.createByOrders(dto, getUsername());
        return success(shipment);
    }

    /** 修改运单 */
    @PreAuthorize("@ss.hasPermi('tms:shipment:edit')")
    @Log(title = "运单管理", businessType = BusinessType.UPDATE)
    @PutMapping
    public AjaxResult edit(@RequestBody TmsShipment tmsShipment)
    {
        tmsShipment.setUpdateBy(getUsername());
        return toAjax(shipmentService.updateShipment(tmsShipment));
    }

    /** 删除运单（反向需退配载数量与订单调度状态） */
    @PreAuthorize("@ss.hasPermi('tms:shipment:remove')")
    @Log(title = "运单管理", businessType = BusinessType.DELETE)
    @DeleteMapping("/{shipmentIds}")
    public AjaxResult remove(@PathVariable Long[] shipmentIds)
    {
        return toAjax(shipmentService.deleteShipmentByIds(shipmentIds));
    }
}
