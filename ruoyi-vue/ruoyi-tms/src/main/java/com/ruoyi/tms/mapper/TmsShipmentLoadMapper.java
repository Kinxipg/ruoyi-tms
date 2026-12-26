package com.ruoyi.tms.mapper;

import java.util.List;
import com.ruoyi.tms.domain.TmsShipmentLoad;

/**
 * 运单配载明细 数据层
 *
 * @author ruoyi
 */
public interface TmsShipmentLoadMapper
{
    List<TmsShipmentLoad> selectLoadListByShipmentId(Long shipmentId);

    /** 批量插入配载行 */
    int batchInsertLoad(List<TmsShipmentLoad> list);

    int deleteLoadByShipmentIds(Long[] shipmentIds);

    int deleteLoadByShipmentId(Long shipmentId);
}
