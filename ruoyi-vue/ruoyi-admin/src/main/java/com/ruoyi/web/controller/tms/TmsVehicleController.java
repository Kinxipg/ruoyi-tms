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
import com.ruoyi.tms.domain.TmsVehicle;
import com.ruoyi.tms.service.ITmsVehicleService;

/**
 * 车辆管理
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/vehicle")
public class TmsVehicleController extends BaseController
{
    @Autowired
    private ITmsVehicleService vehicleService;

    /** 查询车辆列表 */
    @PreAuthorize("@ss.hasPermi('tms:vehicle:list')")
    @GetMapping("/list")
    public TableDataInfo list(TmsVehicle tmsVehicle)
    {
        startPage();
        List<TmsVehicle> list = vehicleService.selectVehicleList(tmsVehicle);
        return getDataTable(list);
    }

    /** 导出车辆列表 */
    @PreAuthorize("@ss.hasPermi('tms:vehicle:export')")
    @Log(title = "车辆管理", businessType = BusinessType.EXPORT)
    @PostMapping("/export")
    public void export(HttpServletResponse response, TmsVehicle tmsVehicle)
    {
        List<TmsVehicle> list = vehicleService.selectVehicleList(tmsVehicle);
        ExcelUtil<TmsVehicle> util = new ExcelUtil<TmsVehicle>(TmsVehicle.class);
        util.exportExcel(response, list, "车辆数据");
    }

    /** 获取车辆详细信息 */
    @PreAuthorize("@ss.hasPermi('tms:vehicle:query')")
    @GetMapping(value = "/{vehicleId}")
    public AjaxResult getInfo(@PathVariable("vehicleId") Long vehicleId)
    {
        return success(vehicleService.selectVehicleById(vehicleId));
    }

    /** 新增车辆 */
    @PreAuthorize("@ss.hasPermi('tms:vehicle:add')")
    @Log(title = "车辆管理", businessType = BusinessType.INSERT)
    @PostMapping
    public AjaxResult add(@RequestBody TmsVehicle tmsVehicle)
    {
        tmsVehicle.setCreateBy(getUsername());
        return toAjax(vehicleService.insertVehicle(tmsVehicle));
    }

    /** 修改车辆 */
    @PreAuthorize("@ss.hasPermi('tms:vehicle:edit')")
    @Log(title = "车辆管理", businessType = BusinessType.UPDATE)
    @PutMapping
    public AjaxResult edit(@RequestBody TmsVehicle tmsVehicle)
    {
        tmsVehicle.setUpdateBy(getUsername());
        return toAjax(vehicleService.updateVehicle(tmsVehicle));
    }

    /** 删除车辆 */
    @PreAuthorize("@ss.hasPermi('tms:vehicle:remove')")
    @Log(title = "车辆管理", businessType = BusinessType.DELETE)
    @DeleteMapping("/{vehicleIds}")
    public AjaxResult remove(@PathVariable Long[] vehicleIds)
    {
        return toAjax(vehicleService.deleteVehicleByIds(vehicleIds));
    }
}
