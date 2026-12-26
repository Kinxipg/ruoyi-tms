package com.ruoyi.tms.domain;

import java.math.BigDecimal;
import java.util.Date;
import com.fasterxml.jackson.annotation.JsonFormat;
import com.ruoyi.common.annotation.Excel;
import com.ruoyi.common.core.domain.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 车辆档案对象 tms_vehicle
 *
 * @author ruoyi
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class TmsVehicle extends BaseEntity
{
    private static final long serialVersionUID = 1L;

    /** 车辆ID */
    private Long vehicleId;

    /** 所属承运商ID */
    private Long carrierId;

    /** 车牌号 */
    @Excel(name = "车牌号")
    private String plateNo;

    /** 号牌类型 */
    @Excel(name = "号牌类型")
    private String plateType;

    /** 车型 */
    @Excel(name = "车型")
    private String vehicleType;

    /** 车长（米） */
    @Excel(name = "车长(米)")
    private BigDecimal lengthM;

    /** 核定载重（吨） */
    @Excel(name = "核定载重(吨)")
    private BigDecimal loadTon;

    /** 所有人 */
    @Excel(name = "所有人")
    private String ownerName;

    /** 道路运输证号 */
    @Excel(name = "道路运输证号")
    private String roadTransportNo;

    /** 保险到期日 */
    @JsonFormat(pattern = "yyyy-MM-dd")
    @Excel(name = "保险到期日", width = 12, dateFormat = "yyyy-MM-dd")
    private Date insuranceExpire;

    /** 状态（0正常 1停用） */
    @Excel(name = "状态", readConverterExp = "0=正常,1=停用")
    private String status;

    /** 删除标志（0存在 2删除） */
    private String delFlag;

    /** 承运商名称（非表字段） */
    @Excel(name = "承运商")
    private String carrierName;
}
