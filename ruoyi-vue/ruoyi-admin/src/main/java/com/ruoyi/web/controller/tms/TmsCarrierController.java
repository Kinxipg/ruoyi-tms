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
import com.ruoyi.tms.domain.TmsCarrier;
import com.ruoyi.tms.service.ITmsCarrierService;

/**
 * 承运商管理
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/carrier")
public class TmsCarrierController extends BaseController
{
    @Autowired
    private ITmsCarrierService carrierService;

    /** 查询承运商列表 */
    @PreAuthorize("@ss.hasPermi('tms:carrier:list')")
    @GetMapping("/list")
    public TableDataInfo list(TmsCarrier tmsCarrier)
    {
        startPage();
        List<TmsCarrier> list = carrierService.selectCarrierList(tmsCarrier);
        return getDataTable(list);
    }

    /** 查询"启用"状态的承运商（供建单等下拉使用） */
    @PreAuthorize("@ss.hasPermi('tms:carrier:list')")
    @GetMapping("/enabled")
    public AjaxResult enabled()
    {
        return success(carrierService.selectEnabledCarrierList());
    }

    /** 导出承运商列表 */
    @PreAuthorize("@ss.hasPermi('tms:carrier:export')")
    @Log(title = "承运商管理", businessType = BusinessType.EXPORT)
    @PostMapping("/export")
    public void export(HttpServletResponse response, TmsCarrier tmsCarrier)
    {
        List<TmsCarrier> list = carrierService.selectCarrierList(tmsCarrier);
        ExcelUtil<TmsCarrier> util = new ExcelUtil<TmsCarrier>(TmsCarrier.class);
        util.exportExcel(response, list, "承运商数据");
    }

    /** 获取承运商详细信息 */
    @PreAuthorize("@ss.hasPermi('tms:carrier:query')")
    @GetMapping(value = "/{carrierId}")
    public AjaxResult getInfo(@PathVariable("carrierId") Long carrierId)
    {
        return success(carrierService.selectCarrierById(carrierId));
    }

    /** 新增承运商 */
    @PreAuthorize("@ss.hasPermi('tms:carrier:add')")
    @Log(title = "承运商管理", businessType = BusinessType.INSERT)
    @PostMapping
    public AjaxResult add(@RequestBody TmsCarrier tmsCarrier)
    {
        tmsCarrier.setCreateBy(getUsername());
        return toAjax(carrierService.insertCarrier(tmsCarrier));
    }

    /** 修改承运商 */
    @PreAuthorize("@ss.hasPermi('tms:carrier:edit')")
    @Log(title = "承运商管理", businessType = BusinessType.UPDATE)
    @PutMapping
    public AjaxResult edit(@RequestBody TmsCarrier tmsCarrier)
    {
        tmsCarrier.setUpdateBy(getUsername());
        return toAjax(carrierService.updateCarrier(tmsCarrier));
    }

    /** 删除承运商 */
    @PreAuthorize("@ss.hasPermi('tms:carrier:remove')")
    @Log(title = "承运商管理", businessType = BusinessType.DELETE)
    @DeleteMapping("/{carrierIds}")
    public AjaxResult remove(@PathVariable Long[] carrierIds)
    {
        return toAjax(carrierService.deleteCarrierByIds(carrierIds));
    }
}
