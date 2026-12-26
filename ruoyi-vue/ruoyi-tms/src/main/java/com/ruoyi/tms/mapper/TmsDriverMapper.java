package com.ruoyi.tms.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.ruoyi.tms.domain.TmsDriver;

/**
 * 司机档案 数据层
 *
 * @author ruoyi
 */
public interface TmsDriverMapper
{
    TmsDriver selectDriverById(Long driverId);

    List<TmsDriver> selectDriverList(TmsDriver tmsDriver);

    int insertDriver(TmsDriver tmsDriver);

    int updateDriver(TmsDriver tmsDriver);

    int deleteDriverByIds(Long[] driverIds);

    /** 车辆被删除时清空司机默认车辆引用 */
    int clearDefaultVehicle(Long vehicleId);

    /** 司机被删除时只清空该司机自己的默认车辆绑定 */
    int clearDefaultVehicleByDriverId(@Param("driverId") Long driverId);

    /** 该车辆是否被司机引用 */
    int countDriverByVehicleId(Long vehicleId);
}
