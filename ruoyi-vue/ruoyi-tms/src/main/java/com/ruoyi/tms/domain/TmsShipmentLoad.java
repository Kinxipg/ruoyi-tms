package com.ruoyi.tms.domain;

import java.math.BigDecimal;
import com.ruoyi.common.core.domain.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 运单配载明细对象 tms_shipment_load
 *
 * @author ruoyi
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class TmsShipmentLoad extends BaseEntity
{
    private static final long serialVersionUID = 1L;

    /** 配载ID */
    private Long loadId;

    /** 运单ID */
    private Long shipmentId;

    /** 订单ID */
    private Long orderId;

    /** 订单明细ID */
    private Long orderDetailId;

    /** 订单号（冗余） */
    private String orderNo;

    /** 货品名称（冗余） */
    private String goodsName;

    /** 包装类型（冗余） */
    private String packageType;

    /** 配载数量 */
    private BigDecimal loadQty;

    /** 单位（冗余） */
    private String unit;

    /** 订单明细剩余可配载数量（非表字段，建单页面回显用） */
    private BigDecimal remainQty;
}
