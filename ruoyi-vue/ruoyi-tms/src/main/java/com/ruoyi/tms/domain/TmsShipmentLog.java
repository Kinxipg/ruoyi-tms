package com.ruoyi.tms.domain;

import com.ruoyi.common.core.domain.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 运单状态流转日志对象 tms_shipment_log
 *
 * 说明：该表只追加不修改，用于审计运单完整生命周期；log_id 自增即时间顺序，
 * 时间轴按 (shipment_id, log_id) 升序返回。create_time 复用 BaseEntity.createTime，
 * 与其它 TMS 实体保持一致（BaseEntity 已带 yyyy-MM-dd HH:mm:ss 的 @JsonFormat）。
 *
 * @author ruoyi
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class TmsShipmentLog extends BaseEntity
{
    private static final long serialVersionUID = 1L;

    /** 日志ID */
    private Long logId;

    /** 运单ID */
    private Long shipmentId;

    /** 运单号（冗余，便于脱离运单表排查） */
    private String shipmentNo;

    /** 动作：create/accept/assign/pickup/pod/pod_audit */
    private String action;

    /** 变更前状态（创建时为空） */
    private String fromStatus;

    /** 变更后状态 */
    private String toStatus;

    /** 操作说明（中文，含关键业务数据快照） */
    private String content;

    /** 操作人（管理端取登录名，承运商端取承运商账号） */
    private String operator;
}
