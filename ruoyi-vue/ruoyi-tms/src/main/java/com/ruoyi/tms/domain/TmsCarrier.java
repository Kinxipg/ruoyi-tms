package com.ruoyi.tms.domain;

import java.math.BigDecimal;
import java.util.Date;
import com.fasterxml.jackson.annotation.JsonFormat;
import com.ruoyi.common.annotation.Excel;
import com.ruoyi.common.core.domain.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 承运商对象 tms_carrier
 *
 * @author ruoyi
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class TmsCarrier extends BaseEntity
{
    private static final long serialVersionUID = 1L;

    /** 承运商ID */
    private Long carrierId;

    /** 承运商名称 */
    @Excel(name = "承运商名称")
    private String carrierName;

    /** 承运商编码 */
    @Excel(name = "承运商编码")
    private String carrierCode;

    /** 联系人 */
    @Excel(name = "联系人")
    private String contactPerson;

    /** 联系电话 */
    @Excel(name = "联系电话")
    private String contactPhone;

    /** 邮箱 */
    @Excel(name = "邮箱")
    private String email;

    /** 地址 */
    @Excel(name = "地址")
    private String address;

    /** 道路运输经营许可证号 */
    @Excel(name = "许可证号")
    private String licenseNo;

    /** 许可证附件 */
    private String licenseFile;

    /** 承运商头像地址（App 我的页面展示） */
    private String avatar;

    /** 合同开始日期 */
    @JsonFormat(pattern = "yyyy-MM-dd")
    @Excel(name = "合同开始", width = 12, dateFormat = "yyyy-MM-dd")
    private Date contractStart;

    /** 合同结束日期 */
    @JsonFormat(pattern = "yyyy-MM-dd")
    @Excel(name = "合同结束", width = 12, dateFormat = "yyyy-MM-dd")
    private Date contractEnd;

    /** 结算方式（月结/现结/预付） */
    @Excel(name = "结算方式")
    private String settleType;

    /** 税率(%) */
    @Excel(name = "税率(%)")
    private BigDecimal taxRate;

    /** 票种（增值税专用发票/增值税普通发票） */
    @Excel(name = "票种")
    private String invoiceType;

    /** 登录账号 */
    @Excel(name = "登录账号")
    private String loginName;

    /** 登录密码（BCrypt，任何查询接口均不回传） */
    private String password;

    /** 状态（0正常 1停用） */
    @Excel(name = "状态", readConverterExp = "0=正常,1=停用")
    private String status;

    /** 删除标志（0存在 2删除） */
    private String delFlag;

    /** 司机数量（非表字段） */
    private Integer driverCount;

    /** 车辆数量（非表字段） */
    private Integer vehicleCount;
}
