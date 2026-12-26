package com.ruoyi.tms.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.ruoyi.tms.domain.TmsPodRecord;

/**
 * 磅单记录 数据层
 *
 * @author ruoyi
 */
public interface TmsPodRecordMapper
{
    TmsPodRecord selectPodById(Long podId);

    TmsPodRecord selectPodByShipmentId(Long shipmentId);

    List<TmsPodRecord> selectPodList(TmsPodRecord tmsPodRecord);

    int insertPod(TmsPodRecord pod);

    /**
     * 驳回后重新提交：带 audit_status = '2' 前置条件更新，返回 0 表示已被他人审核
     */
    int resubmitRejected(TmsPodRecord pod);

    /**
     * 回单审核：带 audit_status = '0' 前置条件更新，返回 0 表示已被他人审核
     */
    int auditIfPending(@Param("podId") Long podId, @Param("auditStatus") String auditStatus,
            @Param("auditRemark") String auditRemark, @Param("auditBy") String auditBy);

    int deletePodByIds(Long[] podIds);
}
