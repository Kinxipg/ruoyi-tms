package com.ruoyi.tms.domain;

import java.math.BigDecimal;
import java.util.Date;
import com.fasterxml.jackson.annotation.JsonFormat;
import com.ruoyi.common.annotation.Excel;
import com.ruoyi.common.core.domain.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 磅单记录对象 tms_pod_record
 *
 * @author ruoyi
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class TmsPodRecord extends BaseEntity
{
    private static final long serialVersionUID = 1L;

    /** 磅单ID */
    private Long podId;

    /** 运单ID */
    private Long shipmentId;

    /** 运单号（冗余） */
    @Excel(name = "运单号")
    private String shipmentNo;

    /** 签收单照片 */
    private String signPhoto;

    /** 过磅单照片 */
    private String reweightPhoto;

    /** 签收数量 */
    @Excel(name = "签收数量")
    private BigDecimal signQty;

    /** 公司回单号 */
    @Excel(name = "公司回单号")
    private String companyPodNo;

    /** 提交时间 */
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss")
    @Excel(name = "提交时间", width = 20, dateFormat = "yyyy-MM-dd HH:mm:ss")
    private Date submitTime;

    /** 审核状态（0待审核 1通过 2驳回） */
    @Excel(name = "审核状态", readConverterExp = "0=待审核,1=审核通过,2=审核驳回")
    private String auditStatus;

    /** 审核意见 */
    @Excel(name = "审核意见")
    private String auditRemark;

    /** 审核人 */
    @Excel(name = "审核人")
    private String auditBy;

    /** 审核时间 */
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss")
    @Excel(name = "审核时间", width = 20, dateFormat = "yyyy-MM-dd HH:mm:ss")
    private Date auditTime;

    /** 删除标志（0存在 2删除） */
    private String delFlag;

    /** 承运商名称（非表字段） */
    @Excel(name = "承运商")
    private String carrierName;

    /** 车牌号（非表字段） */
    @Excel(name = "车牌号")
    private String plateNo;

    /** 司机姓名（非表字段） */
    @Excel(name = "司机姓名")
    private String driverName;

    /** 运输类型（非表字段） */
    @Excel(name = "运输类型")
    private String transportType;

    /** 运单状态（非表字段） */
    private String shipmentStatus;

    /** 客户名称（非表字段，取运单下所有订单客户名拼接） */
    @Excel(name = "客户名称")
    private String customerName;
}
