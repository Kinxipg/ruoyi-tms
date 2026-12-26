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
import com.ruoyi.tms.domain.TmsVehicle;
import com.ruoyi.tms.domain.app.CarrierLoginUser;
import com.ruoyi.tms.service.ITmsVehicleService;

/**
 * 承运商端 - 车辆管理
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/app/vehicle")
public class TmsAppVehicleController extends TmsAppBaseController
{
    @Autowired
    private ITmsVehicleService vehicleService;

    /** 我的车辆列表（支持分页；pageNum/pageSize 缺省 1/20，上限 100） */
    @GetMapping("/list")
    public AjaxResult list(HttpServletRequest request, TmsVehicle query,
            @RequestParam(value = "pageNum", required = false) Integer pageNum,
            @RequestParam(value = "pageSize", required = false) Integer pageSize)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        TmsVehicle condition = query == null ? new TmsVehicle() : query;
        condition.setCarrierId(loginUser.getCarrierId());
        int num = (pageNum == null || pageNum < 1) ? 1 : pageNum;
        int size = (pageSize == null || pageSize < 1) ? 20 : Math.min(pageSize, 100);
        PageHelper.startPage(num, size);
        List<TmsVehicle> list = vehicleService.selectVehicleList(condition);
        PageInfo<TmsVehicle> info = new PageInfo<>(list);
        AjaxResult result = AjaxResult.success();
        result.put("rows", info.getList());
        result.put("total", info.getTotal());
        result.put("pageNum", info.getPageNum());
        result.put("pageSize", info.getPageSize());
        result.put("pages", info.getPages());
        result.put("hasNext", info.isHasNextPage());
        return result;
    }

    /** 车辆详情 */
    @GetMapping("/{vehicleId}")
    public AjaxResult detail(HttpServletRequest request, @PathVariable("vehicleId") Long vehicleId)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        if (!vehicleService.belongsToCarrier(vehicleId, loginUser.getCarrierId()))
        {
            return AjaxResult.error("无权查看该车辆");
        }
        return AjaxResult.success(vehicleService.selectVehicleById(vehicleId));
    }

    /** 新增车辆 */
    @PostMapping
    public AjaxResult add(HttpServletRequest request, @RequestBody TmsVehicle tmsVehicle)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        tmsVehicle.setCarrierId(loginUser.getCarrierId());
        tmsVehicle.setCreateBy(loginUser.getLoginName());
        return toAjax(vehicleService.insertVehicle(tmsVehicle));
    }

    /** 修改车辆 */
    @PutMapping
    public AjaxResult edit(HttpServletRequest request, @RequestBody TmsVehicle tmsVehicle)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        if (!vehicleService.belongsToCarrier(tmsVehicle.getVehicleId(), loginUser.getCarrierId()))
        {
            return AjaxResult.error("无权操作该车辆");
        }
        tmsVehicle.setCarrierId(loginUser.getCarrierId());
        tmsVehicle.setUpdateBy(loginUser.getLoginName());
        return toAjax(vehicleService.updateVehicle(tmsVehicle));
    }

    /** 删除车辆 */
    @DeleteMapping("/{vehicleIds}")
    public AjaxResult remove(HttpServletRequest request, @PathVariable Long[] vehicleIds)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        for (Long vehicleId : vehicleIds)
        {
            if (!vehicleService.belongsToCarrier(vehicleId, loginUser.getCarrierId()))
            {
                return AjaxResult.error("无权操作该车辆");
            }
        }
        return toAjax(vehicleService.deleteVehicleByIds(vehicleIds));
    }

    private AjaxResult toAjax(int rows)
    {
        return rows > 0 ? AjaxResult.success() : AjaxResult.error("操作失败");
    }
}
