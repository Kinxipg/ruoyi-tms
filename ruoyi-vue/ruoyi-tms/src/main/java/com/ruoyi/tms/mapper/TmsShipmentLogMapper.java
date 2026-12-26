package com.ruoyi.tms.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.ruoyi.tms.domain.TmsShipmentLog;

/**
 * 运单状态流转日志 数据层
 *
 * @author ruoyi
 */
public interface TmsShipmentLogMapper
{
    /** 追加一条流转日志 */
    int insertLog(TmsShipmentLog log);

    /** 运单时间轴：按 log_id 升序（记录发生的先后顺序） */
    List<TmsShipmentLog> selectByShipmentId(@Param("shipmentId") Long shipmentId);

    /** 流转日志列表（管理端"全部日志"查询，条件可选） */
    List<TmsShipmentLog> selectLogList(TmsShipmentLog query);
}
