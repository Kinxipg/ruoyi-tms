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
import com.ruoyi.tms.domain.TmsDriver;
import com.ruoyi.tms.service.ITmsDriverService;

/**
 * 司机管理
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/driver")
public class TmsDriverController extends BaseController
{
    @Autowired
    private ITmsDriverService driverService;

    /** 查询司机列表 */
    @PreAuthorize("@ss.hasPermi('tms:driver:list')")
    @GetMapping("/list")
    public TableDataInfo list(TmsDriver tmsDriver)
    {
        startPage();
        List<TmsDriver> list = driverService.selectDriverList(tmsDriver);
        return getDataTable(list);
    }

    /** 出发司机列表 */
    @PreAuthorize("@ss.hasPermi('tms:driver:export')")
    @Log(title = "司机管理", businessType = BusinessType.EXPORT)
    @PostMapping("/export")
    public void export(HttpServletResponse response, TmsDriver tmsDriver)
    {
        List<TmsDriver> list = driverService.selectDriverList(tmsDriver);
        ExcelUtil<TmsDriver> util = new ExcelUtil<TmsDriver>(TmsDriver.class);
        util.exportExcel(response, list, "司机数据");
    }

    /** 获取司机详细信息 */
    @PreAuthorize("@ss.hasPermi('tms:driver:query')")
    @GetMapping(value = "/{driverId}")
    public AjaxResult getInfo(@PathVariable("driverId") Long driverId)
    {
        return success(driverService.selectDriverById(driverId));
    }

    /** 新增司机 */
    @PreAuthorize("@ss.hasPermi('tms:driver:add')")
    @Log(title = "司机管理", businessType = BusinessType.INSERT)
    @PostMapping
    public AjaxResult add(@RequestBody TmsDriver tmsDriver)
    {
        tmsDriver.setCreateBy(getUsername());
        return toAjax(driverService.insertDriver(tmsDriver));
    }

    /** 修改司机 */
    @PreAuthorize("@ss.hasPermi('tms:driver:edit')")
    @Log(title = "司机管理", businessType = BusinessType.UPDATE)
    @PutMapping
    public AjaxResult edit(@RequestBody TmsDriver tmsDriver)
    {
        tmsDriver.setUpdateBy(getUsername());
        return toAjax(driverService.updateDriver(tmsDriver));
    }

    /** 删除司机 */
    @PreAuthorize("@ss.hasPermi('tms:driver:remove')")
    @Log(title = "司机管理", businessType = BusinessType.DELETE)
    @DeleteMapping("/{driverIds}")
    public AjaxResult remove(@PathVariable Long[] driverIds)
    {
        return toAjax(driverService.deleteDriverByIds(driverIds));
    }
}
