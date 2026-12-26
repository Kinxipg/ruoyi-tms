package com.ruoyi.tms.domain;

import java.math.BigDecimal;
import com.ruoyi.common.annotation.Excel;
import com.ruoyi.common.core.domain.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 订单明细对象 tms_order_detail
 *
 * @author ruoyi
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class TmsOrderDetail extends BaseEntity
{
    private static final long serialVersionUID = 1L;

    /** 明细ID */
    private Long detailId;

    /** 订单ID */
    private Long orderId;

    /** 物料编码 */
    @Excel(name = "物料编码")
    private String materialCode;

    /** 货品名称 */
    @Excel(name = "货品名称")
    private String goodsName;

    /** 包装类型 */
    @Excel(name = "包装类型")
    private String packageType;

    /** 计划数量 */
    @Excel(name = "计划数量")
    private BigDecimal planQty;

    /** 已配载数量 */
    @Excel(name = "已配载数量")
    private BigDecimal dispatchedQty;

    /** 单位 */
    @Excel(name = "单位")
    private String unit;

    /** 订单号（非表字段） */
    private String orderNo;

    /** 剩余可配载数量（非表字段，planQty - dispatchedQty） */
    private BigDecimal remainQty;
}
