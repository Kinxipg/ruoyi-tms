package com.ruoyi.tms.service;

import java.util.Date;
import java.util.List;
import com.ruoyi.tms.domain.TmsShipment;
import com.ruoyi.tms.domain.TmsShipmentLog;
import com.ruoyi.tms.domain.dto.ShipmentCreateDto;
import com.ruoyi.tms.domain.vo.ShipmentDetailVo;

/**
 * 运单 服务层
 *
 * @author ruoyi
 */
public interface ITmsShipmentService
{
    /** 运单列表（管理端） */
    List<TmsShipment> selectShipmentList(TmsShipment tmsShipment);

    /** 运单详情（管理端） */
    ShipmentDetailVo selectShipmentDetail(Long shipmentId);

    /**
     * 按订单明细建单：原子累加已配载数量、写配载明细、回算订单调度状态
     */
    TmsShipment createByOrders(ShipmentCreateDto dto, String operator);

    /** 修改运单（仅备注、计划总重量等非关键字段） */
    int updateShipment(TmsShipment tmsShipment);

    /** 批量删除运单：仅待提货且未派车可删，删除时回退已配载数量与订单调度状态 */
    int deleteShipmentByIds(Long[] shipmentIds);

    /** 承运商端：运单列表（强制按登录承运商过滤） */
    List<TmsShipment> selectCarrierShipmentList(Long carrierId, TmsShipment query);

    /** 承运商端：运单详情（含配载明细与最新回单） */
    ShipmentDetailVo selectCarrierShipmentDetail(Long carrierId, Long shipmentId);

    /** 承运商端：派车信息录入（服务端生成司机/车辆快照） */
    int assignShipment(Long carrierId, Long shipmentId, Long driverId, Long vehicleId, String operator);

    /** 承运商端：提货确认（20 -> 30） */
    int pickupShipment(Long carrierId, Long shipmentId, Date shipTime, String companyPodNo, String pickupPhoto, String operator);

    /** 提货确认（PRD 5.4：可选计划发货量 planShipQty，传入时同步更新计划发货量） */
    int pickupShipment(Long carrierId, Long shipmentId, Date shipTime, String companyPodNo, String pickupPhoto,
            java.math.BigDecimal planShipQty, String operator);

    /** 承运商端：接单兼容（旧数据状态 10 -> 20） */
    int acceptShipment(Long carrierId, Long shipmentId, String operator);

    /** 运单流转时间轴（按发生顺序升序，用于列表抽屉与详情页展示） */
    List<TmsShipmentLog> selectTimeline(Long shipmentId);
}
