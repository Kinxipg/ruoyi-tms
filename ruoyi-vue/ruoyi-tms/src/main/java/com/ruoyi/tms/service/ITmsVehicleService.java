package com.ruoyi.tms.service;

import java.util.List;
import com.ruoyi.tms.domain.TmsVehicle;

/**
 * 车辆 服务层
 *
 * @author ruoyi
 */
public interface ITmsVehicleService
{
    /** 查询车辆列表 */
    List<TmsVehicle> selectVehicleList(TmsVehicle tmsVehicle);

    /** 查询车辆详情 */
    TmsVehicle selectVehicleById(Long vehicleId);

    /** 新增车辆 */
    int insertVehicle(TmsVehicle tmsVehicle);

    /** 修改车辆 */
    int updateVehicle(TmsVehicle tmsVehicle);

    /** 批量删除车辆（被运单引用时阻止删除） */
    int deleteVehicleByIds(Long[] vehicleIds);

    /** 车辆是否归属指定承运商 */
    boolean belongsToCarrier(Long vehicleId, Long carrierId);
}
