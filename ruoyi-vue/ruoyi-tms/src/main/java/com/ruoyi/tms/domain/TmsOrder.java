package com.ruoyi.tms.domain;

import java.math.BigDecimal;
import java.util.List;
import com.ruoyi.common.annotation.Excel;
import com.ruoyi.common.core.domain.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 订单主对象 tms_order
 *
 * @author ruoyi
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class TmsOrder extends BaseEntity
{
    private static final long serialVersionUID = 1L;

    /** 订单ID */
    private Long orderId;

    /** 订单号 */
    @Excel(name = "订单号")
    private String orderNo;

    /** 订单来源（0手工录入 1API对接 2ERP导入） */
    @Excel(name = "订单来源", readConverterExp = "0=手工录入,1=API对接,2=ERP导入")
    private String sourceType;

    /** 客户名称 */
    @Excel(name = "客户名称")
    private String customerName;

    /** 原始地址（粘贴的完整发货原始地址） */
    @Excel(name = "原始地址")
    private String rawAddress;

    /** 费用承担部门（销售/研发/项目） */
    @Excel(name = "费用承担部门")
    private String costDept;

    /** 发货省 */
    private String shipProvince;

    /** 发货市 */
    private String shipCity;

    /** 发货区县 */
    private String shipDistrict;

    /** 发货详细地址 */
    @Excel(name = "发货地址")
    private String shipAddress;

    /** 收货省 */
    private String recvProvince;

    /** 收货市 */
    private String recvCity;

    /** 收货区县 */
    private String recvDistrict;

    /** 收货详细地址 */
    @Excel(name = "收货地址")
    private String recvAddress;

    /** 收货联系人 */
    @Excel(name = "联系人")
    private String contactPerson;

    /** 收货联系电话 */
    @Excel(name = "联系电话")
    private String contactPhone;

    /** 运距（公里） */
    @Excel(name = "运距(km)")
    private BigDecimal distanceKm;

    /** 调度状态（0待调度 1部分调度 2完全调度） */
    @Excel(name = "调度状态", readConverterExp = "0=待调度,1=部分调度,2=完全调度")
    private String dispatchStatus;

    /** 删除标志（0存在 2删除） */
    private String delFlag;

    /** 订单明细 */
    private List<TmsOrderDetail> orderDetailList;

    /** 计划数量合计（非表字段） */
    private BigDecimal totalPlanQty;

    /** 已配载数量合计（非表字段） */
    private BigDecimal totalDispatchedQty;

    /** 收货地址省市区合并展示（非表字段，供列表与详情展示） */
    public String getFullAddress()
    {
        StringBuilder sb = new StringBuilder();
        if (recvProvince != null) sb.append(recvProvince);
        if (recvCity != null && !recvCity.equals(recvProvince)) sb.append(recvCity);
        if (recvDistrict != null) sb.append(recvDistrict);
        return sb.length() == 0 ? (recvAddress == null ? "" : recvAddress) : sb.toString();
    }
}
