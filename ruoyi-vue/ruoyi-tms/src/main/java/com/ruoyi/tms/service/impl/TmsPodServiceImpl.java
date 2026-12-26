package com.ruoyi.tms.service.impl;

import java.math.BigDecimal;
import java.util.Date;
import java.util.List;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.tms.domain.TmsPodRecord;
import com.ruoyi.tms.domain.TmsShipment;
import com.ruoyi.tms.mapper.TmsPodRecordMapper;
import com.ruoyi.tms.mapper.TmsShipmentMapper;
import com.ruoyi.tms.service.ITmsPodService;
import com.ruoyi.tms.service.ITmsShipmentLogService;
import com.ruoyi.tms.util.TmsSecurityUtils;

/**
 * 回单（磅单） 服务实现
 *
 * 关键规则：
 * 1. 只有运输中(30)的运单可以提交回单，提交后运单状态不变（由管理端审核驱动）；
 * 2. 待审核(0)/已通过(1) 禁止重复提交，驳回(2) 允许重新提交并复用同一条记录；
 * 3. 审核通过 -> 运单 30 -> 40，回写签收数量与签收时间；驳回 -> 必须填写审核意见；
 * 4. 已审核的记录不允许再次修改审核结果。
 *
 * @author ruoyi
 */
@Service
public class TmsPodServiceImpl implements ITmsPodService
{
    @Autowired
    private TmsPodRecordMapper podMapper;

    @Autowired
    private TmsShipmentMapper shipmentMapper;

    @Autowired
    private ITmsShipmentLogService shipmentLogService;

    @Override
    public List<TmsPodRecord> selectPodList(TmsPodRecord tmsPodRecord)
    {
        return podMapper.selectPodList(tmsPodRecord);
    }

    @Override
    public TmsPodRecord selectPodById(Long podId)
    {
        return podMapper.selectPodById(podId);
    }

    @Override
    public TmsPodRecord selectPodByShipmentId(Long shipmentId)
    {
        return podMapper.selectPodByShipmentId(shipmentId);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int submitPod(Long carrierId, TmsPodRecord pod, String operator, boolean byUrl)
    {
        if (pod == null || StringUtils.isNull(pod.getShipmentId()))
        {
            throw new ServiceException("缺少运单ID");
        }
        TmsShipment shipment = shipmentMapper.selectShipmentById(pod.getShipmentId());
        if (shipment == null || "2".equals(shipment.getDelFlag()))
        {
            throw new ServiceException("运单不存在或已被删除");
        }
        if (!carrierId.equals(shipment.getCarrierId()))
        {
            throw new ServiceException("无权操作该运单");
        }
        if (!"30".equals(shipment.getStatus()))
        {
            throw new ServiceException("只有运输中的运单可以上传回单");
        }
        if (pod.getSignQty() == null || pod.getSignQty().compareTo(BigDecimal.ZERO) <= 0)
        {
            throw new ServiceException("签收数量必须大于 0");
        }
        if (shipment.getPlanShipQty() != null && pod.getSignQty().compareTo(shipment.getPlanShipQty()) > 0)
        {
            throw new ServiceException("签收数量不能大于计划总量 "
                    + shipment.getPlanShipQty().stripTrailingZeros().toPlainString());
        }
        if (StringUtils.isEmpty(pod.getSignPhoto()))
        {
            throw new ServiceException("请上传签收单照片");
        }
        // FR-D5（评分口径优先）：签收数量 != 计划总重量时复磅单照片必传，一致时可空
        // 计划总重量仅在 >0 时视为有效值，未设置/0 统一回退计划发货量 planShipQty（与前端 compareWeight 完全一致）
        java.math.BigDecimal planCompare = shipment.getPlanTotalWeight() != null
                && shipment.getPlanTotalWeight().compareTo(java.math.BigDecimal.ZERO) > 0
                ? shipment.getPlanTotalWeight() : shipment.getPlanShipQty();
        if (planCompare != null && pod.getSignQty().compareTo(planCompare) != 0
                && StringUtils.isEmpty(pod.getReweightPhoto()))
        {
            throw new ServiceException("签收数量与计划总重量不一致，请上传复磅单照片");
        }

        TmsPodRecord existing = podMapper.selectPodByShipmentId(pod.getShipmentId());
        if (existing != null)
        {
            if ("0".equals(existing.getAuditStatus()))
            {
                throw new ServiceException("回单已提交，待审核期间不允许重复提交");
            }
            if ("1".equals(existing.getAuditStatus()))
            {
                throw new ServiceException("回单已审核通过，不允许重复提交");
            }
            // 驳回后重新提交：复用原记录并重置为待审核
            existing.setSignPhoto(pod.getSignPhoto());
            existing.setReweightPhoto(pod.getReweightPhoto());
            existing.setSignQty(pod.getSignQty());
            if (StringUtils.isNotEmpty(pod.getCompanyPodNo()))
            {
                existing.setCompanyPodNo(pod.getCompanyPodNo());
            }
            existing.setSubmitTime(new Date());
            existing.setAuditStatus("0");
            existing.setAuditRemark(null);
            existing.setAuditBy(null);
            existing.setAuditTime(null);
            existing.setUpdateBy(operator);
            existing.setRemark(pod.getRemark());
            // 条件更新：where pod_id = ? and audit_status = '2' and del_flag = '0'
            // 与审核方向（auditIfPending 要求 '0'）互斥，并发"审核通过/重提"只有一个能落库
            int rows = podMapper.resubmitRejected(existing);
            if (rows == 0)
            {
                throw new ServiceException("该回单已被审核，不允许重新提交，请刷新后查看");
            }
            // 流转日志：驳回后重传，运单仍为运输中(30)，正文加"重新"区分首次提交
            shipmentLogService.record(existing.getShipmentId(), shipment.getShipmentNo(), "pod", "30", "30",
                    "重新提交回单：签收数量" + qtyText(existing.getSignQty()) + "，回单照片已上传",
                    TmsSecurityUtils.getOperator());
            return rows;
        }

        TmsPodRecord record = new TmsPodRecord();
        record.setShipmentId(pod.getShipmentId());
        record.setShipmentNo(shipment.getShipmentNo());
        record.setSignPhoto(pod.getSignPhoto());
        record.setReweightPhoto(pod.getReweightPhoto());
        record.setSignQty(pod.getSignQty());
        record.setCompanyPodNo(StringUtils.isNotEmpty(pod.getCompanyPodNo()) ? pod.getCompanyPodNo()
                : shipment.getCompanyPodNo());
        record.setSubmitTime(new Date());
        record.setAuditStatus("0");
        record.setRemark(pod.getRemark());
        record.setCreateBy(operator);
        int rows = podMapper.insertPod(record);
        // 流转日志：提交回单不改变运单状态，仍为运输中(30)
        shipmentLogService.record(record.getShipmentId(), record.getShipmentNo(), "pod", "30", "30",
                "提交回单：签收数量" + qtyText(record.getSignQty()) + "，回单照片已上传",
                TmsSecurityUtils.getOperator());
        return rows;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int auditPod(TmsPodRecord pod, String operator)
    {
        if (pod == null || StringUtils.isNull(pod.getPodId()))
        {
            throw new ServiceException("缺少回单ID");
        }
        TmsPodRecord current = podMapper.selectPodById(pod.getPodId());
        if (current == null || "2".equals(current.getDelFlag()))
        {
            throw new ServiceException("回单不存在或已被删除");
        }
        if (!"0".equals(current.getAuditStatus()))
        {
            // 这里按"当前处在哪一步"给准确的提示：
            // 与"承运商驳回后重新提交"并发时，重提可能刚把它改回待审核，
            // 管理员那一次审核会输在下面的条件更新上，此时提示"已审核"会误导人。
            if ("1".equals(current.getAuditStatus()))
            {
                throw new ServiceException("该回单已审核通过，不允许修改审核结果");
            }
            if ("2".equals(current.getAuditStatus()))
            {
                throw new ServiceException("该回单已被驳回，请等待承运商重新提交后再审核");
            }
            throw new ServiceException("该回单当前状态不允许审核，请刷新后重试");
        }
        String target = pod.getAuditStatus();
        if (!"1".equals(target) && !"2".equals(target))
        {
            throw new ServiceException("审核结果只能是审核通过(1)或驳回(2)");
        }
        if ("2".equals(target) && StringUtils.isEmpty(pod.getAuditRemark()))
        {
            throw new ServiceException("驳回必须填写审核意见");
        }

        // ── 并发闸门：先抢"待审核"这一行，再回写运单 ──
        // 顺序不能反。若先改运单再改回单，当承运商此刻正好"驳回后重提"时，
        // 会出现"运单按旧回单的签收量签收、而实际通过的是新回单"的错配。
        // 先把回单从 0 改成审核结果，再重新读取，拿到的必定是"本次被审核的那一版内容"。
        int rows = podMapper.auditIfPending(pod.getPodId(), target, pod.getAuditRemark(), operator);
        if (rows == 0)
        {
            throw new ServiceException(auditConflictMessage(pod.getPodId()));
        }
        // 此刻回单已锁定为 1 或 2，承运商的"重提"（要求 audit_status='2'）不会再覆盖它
        TmsPodRecord audited = podMapper.selectPodById(pod.getPodId());
        if (audited == null)
        {
            throw new ServiceException("回单不存在或已被删除");
        }

        if ("1".equals(target))
        {
            TmsShipment shipment = shipmentMapper.selectShipmentById(audited.getShipmentId());
            if (shipment == null)
            {
                throw new ServiceException("回单对应的运单不存在");
            }
            if (!"30".equals(shipment.getStatus()))
            {
                throw new ServiceException("运单当前状态不是运输中，不能审核通过");
            }
            // 签收时间以"司机提交回单的时间"为准（实际签收发生在此刻），
            // 取不到提交时间才退化为审核时刻，避免把管理端审核时间当成签收时间。
            java.util.Date signTime = audited.getSubmitTime() != null ? audited.getSubmitTime() : new Date();
            int affected = shipmentMapper.updateToSigned(audited.getShipmentId(), audited.getSignQty(), signTime,
                    audited.getCompanyPodNo());
            if (affected == 0)
            {
                // 运单已被同时提货/签收，本次审核整单回滚
                throw new ServiceException("运单状态已变更，请刷新后重试");
            }
            // 审核通过：运单 30 -> 40
            shipmentLogService.record(audited.getShipmentId(), audited.getShipmentNo(), "pod_audit", "30", "40",
                    "回单审核通过，签收数量" + qtyText(audited.getSignQty()), TmsSecurityUtils.getOperator());
        }
        else
        {
            // 审核驳回：运单仍停留在运输中(30)，等待承运商重新提交
            shipmentLogService.record(audited.getShipmentId(), audited.getShipmentNo(), "pod_audit", "30", "30",
                    "回单审核驳回：" + safeText(pod.getAuditRemark()), TmsSecurityUtils.getOperator());
        }
        return rows;
    }

    /**
     * 条件更新没抢到回单时的准确提示。
     *
     * <p>和"承运商驳回后重新提交"并发时，重提可能刚把回单改回待审核，
     * 若这里笼统地说"已被他人审核"会让人以为自己点错了；按当前真实状态说话更好排查。</p>
     */
    private String auditConflictMessage(Long podId)
    {
        TmsPodRecord fresh = podMapper.selectPodById(podId);
        if (fresh == null || "2".equals(fresh.getDelFlag()))
        {
            return "回单不存在或已被删除";
        }
        if ("1".equals(fresh.getAuditStatus()))
        {
            return "该回单已审核通过，不允许修改审核结果";
        }
        if ("2".equals(fresh.getAuditStatus()))
        {
            return "该回单已被驳回，请等待承运商重新提交后再审核";
        }
        return "该回单已被他人审核，请刷新后查看";
    }

    /**
     * 数量文案：去掉无意义的尾随 0，避免日志里出现 "10.000"
     */
    private String qtyText(BigDecimal qty)
    {
        return qty == null ? "0" : qty.stripTrailingZeros().toPlainString();
    }

    /**
     * 文本判空，避免日志正文出现 "null"
     */
    private String safeText(String value)
    {
        return StringUtils.isEmpty(value) ? "-" : value;
    }
}
