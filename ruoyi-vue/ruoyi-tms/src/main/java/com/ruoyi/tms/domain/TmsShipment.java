package com.ruoyi.tms.domain;

import java.math.BigDecimal;
import java.util.Date;
import java.util.List;
import com.fasterxml.jackson.annotation.JsonFormat;
import com.ruoyi.common.annotation.Excel;
import com.ruoyi.common.core.domain.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 运单对象 tms_shipment
 *
 * 说明：driver_name/driver_phone/driver_id_card/driver_license_no/plate_no/vehicle_type
 * 均为派车瞬间从司机、车辆档案复制下来的<b>快照字段</b>，司机档案后续变更不影响历史运单。
 *
 * @author ruoyi
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class TmsShipment extends BaseEntity
{
    private static final long serialVersionUID = 1L;

    /** 运单ID */
    private Long shipmentId;

    /** 运单号 */
    @Excel(name = "运单号")
    private String shipmentNo;

    /** 承运商ID */
    private Long carrierId;

    /** 运输类型（整车/零担/拼车） */
    @Excel(name = "运输类型")
    private String transportType;

    /** 计划发货数量合计 */
    @Excel(name = "计划发货数量")
    private BigDecimal planShipQty;

    /** 计划总重量 */
    @Excel(name = "计划总重量")
    private BigDecimal planTotalWeight;

    /** 司机ID */
    private Long driverId;

    /** 司机姓名（快照） */
    @Excel(name = "司机姓名")
    private String driverName;

    /** 司机电话（快照） */
    @Excel(name = "司机电话")
    private String driverPhone;

    /** 司机身份证号（快照） */
    private String driverIdCard;

    /** 驾驶证号（快照） */
    private String driverLicenseNo;

    /** 车辆ID */
    private Long vehicleId;

    /** 车牌号（快照） */
    @Excel(name = "车牌号")
    private String plateNo;

    /** 车型（快照） */
    private String vehicleType;

    /** 提货时间 */
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss")
    @Excel(name = "提货时间", width = 20, dateFormat = "yyyy-MM-dd HH:mm:ss")
    private Date shipTime;

    /** 签收数量 */
    @Excel(name = "签收数量")
    private BigDecimal signQty;

    /** 签收时间 */
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss")
    @Excel(name = "签收时间", width = 20, dateFormat = "yyyy-MM-dd HH:mm:ss")
    private Date signTime;

    /** 运单状态（20待提货 30运输中 40已签收） */
    @Excel(name = "运单状态", readConverterExp = "20=待提货,30=运输中,40=已签收")
    private String status;

    /** 公司回单号 */
    @Excel(name = "公司回单号")
    private String companyPodNo;

    /** 提货磅单图片 */
    @Excel(name = "提货磅单图片")
    private String pickupPhoto;

    /** 删除标志（0存在 2删除） */
    private String delFlag;

    /** 承运商名称（非表字段） */
    @Excel(name = "承运商")
    private String carrierName;

    /** 磅单审核状态（非表字段，列表展示用） */
    private String auditStatus;

    /** 配载明细（非表字段） */
    private List<TmsShipmentLoad> loadList;

    /** 起运地拼接展示（非表字段，按来源订单汇总） */
    private String originAddress;

    /** 目的地拼接展示（非表字段，按来源订单汇总） */
    private String destAddress;

    /** 关联内部订单号（非表字段，多个用 / 分隔） */
    private String orderNos;
}
