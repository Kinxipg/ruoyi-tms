package com.ruoyi.tms.service.impl;

import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.tms.domain.TmsShipmentLog;
import com.ruoyi.tms.mapper.TmsShipmentLogMapper;
import com.ruoyi.tms.service.ITmsShipmentLogService;

/**
 * 运单状态流转日志 服务实现
 *
 * 事务取舍（重要）：
 * 1. 本类 <b>刻意不加 @Transactional</b>：record() 由各业务方法（本身已带 @Transactional）调用，
 *    此时 MyBatis 复用同一个 SqlSession/连接，日志 insert 会自然加入调用方事务 ——
 *    主业务回滚时日志同步回滚，不会留下"运单没建成却有创建日志"的脏数据，这一点优于独立提交；
 * 2. 若改成 REQUIRES_NEW 独立事务，反而可能先于主事务提交，把未提交（甚至将回滚）的运单状态写进日志，
 *    因此不采用独立提交；
 * 3. record() 整体 try/catch：日志表缺失、字段超长等任何异常都被吞掉只记 warn，
 *    绝不因为"审计写不进去"让建单/接单/提货/审核主流程失败。牺牲的是极端情况下的日志完整性，
 *    换取业务可用性 —— 审计表异常不应该阻塞生产运输作业。
 *
 * @author ruoyi
 */
@Service
public class TmsShipmentLogServiceImpl implements ITmsShipmentLogService
{
    private static final Logger log = LoggerFactory.getLogger(TmsShipmentLogServiceImpl.class);

    /** tms_shipment_log.content 字段长度 */
    private static final int CONTENT_MAX_LENGTH = 500;

    @Autowired
    private TmsShipmentLogMapper shipmentLogMapper;

    @Override
    public void record(Long shipmentId, String shipmentNo, String action, String fromStatus, String toStatus,
            String content, String operator)
    {
        if (StringUtils.isNull(shipmentId) || StringUtils.isEmpty(action))
        {
            // 没有运单ID或动作类型的日志没有审计意义，直接跳过
            return;
        }
        try
        {
            TmsShipmentLog entity = new TmsShipmentLog();
            entity.setShipmentId(shipmentId);
            entity.setShipmentNo(shipmentNo);
            entity.setAction(action);
            entity.setFromStatus(fromStatus);
            entity.setToStatus(toStatus);
            entity.setContent(cut(content));
            entity.setOperator(StringUtils.isEmpty(operator) ? "system" : operator);
            shipmentLogMapper.insertLog(entity);
        }
        catch (Exception e)
        {
            // 红线：日志写入失败不得影响主业务事务
            log.warn("运单流转日志写入失败，已忽略。shipmentId={}, action={}", shipmentId, action, e);
        }
    }

    @Override
    public List<TmsShipmentLog> selectByShipmentId(Long shipmentId)
    {
        return shipmentLogMapper.selectByShipmentId(shipmentId);
    }

    @Override
    public List<TmsShipmentLog> selectLogList(TmsShipmentLog query)
    {
        return shipmentLogMapper.selectLogList(query == null ? new TmsShipmentLog() : query);
    }

    /**
     * 说明文案截断，避免超出 content 字段长度导致整条日志写不进去
     */
    private String cut(String content)
    {
        if (content == null || content.length() <= CONTENT_MAX_LENGTH)
        {
            return content;
        }
        return content.substring(0, CONTENT_MAX_LENGTH);
    }
}
