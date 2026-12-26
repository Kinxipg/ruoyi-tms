package com.ruoyi.tms.controller;

import java.util.List;
import javax.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import com.github.pagehelper.PageHelper;
import com.github.pagehelper.PageInfo;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.tms.domain.TmsDriver;
import com.ruoyi.tms.domain.app.CarrierLoginUser;
import com.ruoyi.tms.service.ITmsDriverService;

/**
 * 承运商端 - 司机管理
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/app/driver")
public class TmsAppDriverController extends TmsAppBaseController
{
    @Autowired
    private ITmsDriverService driverService;

    /** 我的司机列表（支持分页；pageNum/pageSize 缺省 1/20，上限 100） */
    @GetMapping("/list")
    public AjaxResult list(HttpServletRequest request, TmsDriver query,
            @RequestParam(value = "pageNum", required = false) Integer pageNum,
            @RequestParam(value = "pageSize", required = false) Integer pageSize)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        TmsDriver condition = query == null ? new TmsDriver() : query;
        condition.setCarrierId(loginUser.getCarrierId());
        int num = (pageNum == null || pageNum < 1) ? 1 : pageNum;
        int size = (pageSize == null || pageSize < 1) ? 20 : Math.min(pageSize, 100);
        PageHelper.startPage(num, size);
        List<TmsDriver> list = driverService.selectDriverList(condition);
        PageInfo<TmsDriver> info = new PageInfo<>(list);
        AjaxResult result = AjaxResult.success();
        result.put("rows", info.getList());
        result.put("total", info.getTotal());
        result.put("pageNum", info.getPageNum());
        result.put("pageSize", info.getPageSize());
        result.put("pages", info.getPages());
        result.put("hasNext", info.isHasNextPage());
        return result;
    }

    /** 司机详情 */
    @GetMapping("/{driverId}")
    public AjaxResult detail(HttpServletRequest request, @PathVariable("driverId") Long driverId)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        if (!driverService.belongsToCarrier(driverId, loginUser.getCarrierId()))
        {
            return AjaxResult.error("无权查看该司机");
        }
        return AjaxResult.success(driverService.selectDriverById(driverId));
    }

    /** 新增司机 */
    @PostMapping
    public AjaxResult add(HttpServletRequest request, @RequestBody TmsDriver tmsDriver)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        tmsDriver.setCarrierId(loginUser.getCarrierId());
        tmsDriver.setCreateBy(loginUser.getLoginName());
        return toAjax(driverService.insertDriver(tmsDriver));
    }

    /** 修改司机 */
    @PutMapping
    public AjaxResult edit(HttpServletRequest request, @RequestBody TmsDriver tmsDriver)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        if (!driverService.belongsToCarrier(tmsDriver.getDriverId(), loginUser.getCarrierId()))
        {
            return AjaxResult.error("无权操作该司机");
        }
        // 强制归属，防止跨承运商迁移
        tmsDriver.setCarrierId(loginUser.getCarrierId());
        tmsDriver.setUpdateBy(loginUser.getLoginName());
        return toAjax(driverService.updateDriver(tmsDriver));
    }

    /** 删除司机 */
    @DeleteMapping("/{driverIds}")
    public AjaxResult remove(HttpServletRequest request, @PathVariable Long[] driverIds)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        for (Long driverId : driverIds)
        {
            if (!driverService.belongsToCarrier(driverId, loginUser.getCarrierId()))
            {
                return AjaxResult.error("无权操作该司机");
            }
        }
        return toAjax(driverService.deleteDriverByIds(driverIds));
    }

    private AjaxResult toAjax(int rows)
    {
        return rows > 0 ? AjaxResult.success() : AjaxResult.error("操作失败");
    }
}
