package com.ruoyi.tms.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.ruoyi.tms.domain.TmsVehicle;

/**
 * 车辆档案 数据层
 *
 * @author ruoyi
 */
public interface TmsVehicleMapper
{
    TmsVehicle selectVehicleById(Long vehicleId);

    List<TmsVehicle> selectVehicleList(TmsVehicle tmsVehicle);

    int insertVehicle(TmsVehicle tmsVehicle);

    int updateVehicle(TmsVehicle tmsVehicle);

    int deleteVehicleByIds(Long[] vehicleIds);

    /** 同承运商下车牌唯一校验 */
    int checkPlateNoUnique(@Param("plateNo") String plateNo, @Param("carrierId") Long carrierId, @Param("vehicleId") Long vehicleId);
}
