package com.ruoyi.tms.domain.dto;

import java.io.Serializable;
import java.math.BigDecimal;
import java.util.List;

/**
 * 运费单创建入参（从订单创建运单）
 *
 * @author ruoyi
 */
public class ShipmentCreateDto implements Serializable
{
    private static final long serialVersionUID = 1L;

    /** 承运商ID */
    private Long carrierId;

    /** 运输类型（整车/零担/拼车） */
    private String transportType;

    /** 计划总重量（吨） */
    private BigDecimal planTotalWeight;

    /** 备注 */
    private String remark;

    /** 配载明细 */
    private List<LoadItem> items;

    public Long getCarrierId()
    {
        return carrierId;
    }

    public void setCarrierId(Long carrierId)
    {
        this.carrierId = carrierId;
    }

    public String getTransportType()
    {
        return transportType;
    }

    public void setTransportType(String transportType)
    {
        this.transportType = transportType;
    }

    public BigDecimal getPlanTotalWeight()
    {
        return planTotalWeight;
    }

    public void setPlanTotalWeight(BigDecimal planTotalWeight)
    {
        this.planTotalWeight = planTotalWeight;
    }

    public String getRemark()
    {
        return remark;
    }

    public void setRemark(String remark)
    {
        this.remark = remark;
    }

    public List<LoadItem> getItems()
    {
        return items;
    }

    public void setItems(List<LoadItem> items)
    {
        this.items = items;
    }

    /**
     * 单条配载
     */
    public static class LoadItem implements Serializable
    {
        private static final long serialVersionUID = 1L;

        /** 订单ID */
        private Long orderId;

        /** 订单明细ID */
        private Long orderDetailId;

        /** 本次配载数量 */
        private BigDecimal loadQty;

        public Long getOrderId()
        {
            return orderId;
        }

        public void setOrderId(Long orderId)
        {
            this.orderId = orderId;
        }

        public Long getOrderDetailId()
        {
            return orderDetailId;
        }

        public void setOrderDetailId(Long orderDetailId)
        {
            this.orderDetailId = orderDetailId;
        }

        public BigDecimal getLoadQty()
        {
            return loadQty;
        }

        public void setLoadQty(BigDecimal loadQty)
        {
            this.loadQty = loadQty;
        }
    }
}
