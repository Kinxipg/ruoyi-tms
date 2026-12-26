package com.ruoyi.tms.service;

import java.util.List;
import com.ruoyi.tms.domain.TmsDriver;

/**
 * 驾驶员 服务层
 *
 * @author ruoyi
 */
public interface ITmsDriverService
{
    /** 查询驾驶员列表 */
    List<TmsDriver> selectDriverList(TmsDriver tmsDriver);

    /** 查询驾驶员详情 */
    TmsDriver selectDriverById(Long driverId);

    /** 新增驾驶员 */
    int insertDriver(TmsDriver tmsDriver);

    /** 修改驾驶员 */
    int updateDriver(TmsDriver tmsDriver);

    /** 批量删除驾驶员（被运单引用或存在默认车辆关联时阻止删除） */
    int deleteDriverByIds(Long[] driverIds);

    /** 驾驶员是否归属指定承运商 */
    boolean belongsToCarrier(Long driverId, Long carrierId);
}
