package com.ruoyi.tms.domain;

import java.util.Date;
import com.fasterxml.jackson.annotation.JsonFormat;
import com.ruoyi.common.annotation.Excel;
import com.ruoyi.common.core.domain.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 司机档案对象 tms_driver
 *
 * @author ruoyi
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class TmsDriver extends BaseEntity
{
    private static final long serialVersionUID = 1L;

    /** 司机ID */
    private Long driverId;

    /** 所属承运商ID */
    private Long carrierId;

    /** 司机姓名 */
    @Excel(name = "司机姓名")
    private String driverName;

    /** 手机号 */
    @Excel(name = "手机号")
    private String phone;

    /** 身份证号 */
    @Excel(name = "身份证号")
    private String idCard;

    /** 身份证照片 */
    private String idCardImg;

    /** 驾驶证号 */
    @Excel(name = "驾驶证号")
    private String licenseNo;

    /** 驾驶证照片 */
    private String licenseImg;

    /** 准驾车型 */
    @Excel(name = "准驾车型", readConverterExp = "A1=A1,A2=A2,B2=B2,C1=C1")
    private String licenseType;

    /** 驾驶证有效期 */
    @JsonFormat(pattern = "yyyy-MM-dd")
    @Excel(name = "驾驶证有效期", width = 12, dateFormat = "yyyy-MM-dd")
    private Date licenseExpire;

    /** 默认车辆ID */
    private Long defaultVehicleId;

    /** 状态（0正常 1停用） */
    @Excel(name = "状态", readConverterExp = "0=正常,1=停用")
    private String status;

    /** 删除标志（0存在 2删除） */
    private String delFlag;

    /** 承运商名称（非表字段） */
    @Excel(name = "承运商")
    private String carrierName;

    /** 默认车牌号（非表字段） */
    @Excel(name = "默认车辆")
    private String defaultPlateNo;
}
