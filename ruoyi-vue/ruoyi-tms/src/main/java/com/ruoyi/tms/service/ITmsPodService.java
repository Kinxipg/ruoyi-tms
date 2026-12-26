package com.ruoyi.tms.service;

import java.util.List;
import com.ruoyi.tms.domain.TmsPodRecord;

/**
 * 回单（磅单） 服务层
 *
 * @author ruoyi
 */
public interface ITmsPodService
{
    /** 回单列表（管理端） */
    List<TmsPodRecord> selectPodList(TmsPodRecord tmsPodRecord);

    /** 回单详情 */
    TmsPodRecord selectPodById(Long podId);

    /** 按运单查询最新回单 */
    TmsPodRecord selectPodByShipmentId(Long shipmentId);

    /** 承运商提交回单（待审核/已通过禁止重复提交，驳回可重新提交并复用记录） */
    int submitPod(Long carrierId, TmsPodRecord pod, String operator, boolean byUrl);

    /** 管理端审核回单（通过则运单 30 -> 40 并回写签收数量与时间；驳回必须填写意见） */
    int auditPod(TmsPodRecord pod, String operator);
}
