package com.ruoyi.tms.service;

import java.util.List;
import com.ruoyi.tms.domain.TmsShipmentLog;

/**
 * 运单状态流转日志 服务层
 *
 * @author ruoyi
 */
public interface ITmsShipmentLogService
{
    /**
     * 记录一条运单流转日志（内部吞掉异常，失败绝不影响主业务）
     *
     * @param shipmentId 运单ID
     * @param shipmentNo 运单号（可空）
     * @param action     动作：create/accept/assign/pickup/pod/pod_audit
     * @param fromStatus 变更前状态（可空）
     * @param toStatus   变更后状态
     * @param content    操作说明（中文，含关键业务数据快照）
     * @param operator   操作人
     */
    void record(Long shipmentId, String shipmentNo, String action, String fromStatus, String toStatus, String content,
            String operator);

    /** 运单时间轴（按 log_id 升序） */
    List<TmsShipmentLog> selectByShipmentId(Long shipmentId);

    /** 流转日志列表（管理端"全部日志"，条件可选） */
    List<TmsShipmentLog> selectLogList(TmsShipmentLog query);
}
