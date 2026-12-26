package com.ruoyi.tms.mapper;

import java.math.BigDecimal;
import java.util.Date;
import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.ruoyi.tms.domain.TmsShipment;

/**
 * 运单 数据层
 *
 * @author ruoyi
 */
public interface TmsShipmentMapper
{
    TmsShipment selectShipmentById(Long shipmentId);

    List<TmsShipment> selectShipmentList(TmsShipment tmsShipment);

    int insertShipment(TmsShipment shipment);

    /** 管理端修改运单基础信息（字段白名单：运输方式/计划总重量/备注） */
    int updateShipment(TmsShipment shipment);

    /**
     * 派车：写入司机/车辆快照，带 status = '20' 前置条件，返回 0 表示状态已变更
     */
    int updateAssignInfo(TmsShipment shipment);

    int deleteShipmentByIds(Long[] shipmentIds);

    /** 承运商端：运单归属校验 */
    Long selectCarrierIdByShipmentId(Long shipmentId);

    /**
     * 状态机：待提货(20) -> 运输中(30)，一条 SQL 原子写入提货时间/公司磅单号/提货照片，
     * 带条件更新，返回 0 表示状态已变更
     */
    int updateToTransporting(@Param("shipmentId") Long shipmentId, @Param("shipTime") Date shipTime,
            @Param("companyPodNo") String companyPodNo, @Param("pickupPhoto") String pickupPhoto,
            @Param("planShipQty") java.math.BigDecimal planShipQty, @Param("updateBy") String updateBy);

    /**
     * 状态机：运输中(30) -> 已签收(40)，带条件更新
     */
    int updateToSigned(@Param("shipmentId") Long shipmentId, @Param("signQty") BigDecimal signQty,
            @Param("signTime") Date signTime, @Param("companyPodNo") String companyPodNo);

    /** 统计承运商下运单数 */
    int countShipmentByCarrierId(Long carrierId);

    /** 兼容旧数据：10 待接单 -> 20 待提货（带条件更新） */
    int updateStatus(@Param("shipmentId") Long shipmentId, @Param("fromStatus") String fromStatus,
            @Param("toStatus") String toStatus, @Param("updateBy") String updateBy);
}
