package com.ruoyi.tms.service;

import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.tms.domain.TmsFormSchema;
import com.ruoyi.tms.mapper.TmsFormSchemaMapper;
import com.ruoyi.tms.util.SchemaYamlUtils;

/**
 * Schema 发布质量闸门：5 分钟滚动错误率统计 + 自动/手动回滚 + 回滚审计。
 *
 * - 网关把每次填报/对话结果按 (formKey, schemaVersion, 分钟桶) 记入 Redis（15 分钟自动过期）；
 * - 当前 online 版本 5 分钟样本数 >= minSamples 且错误率 > maxErrorRate（默认 10%）时自动回滚到上一已发布版本；
 * - 自动回滚加 30 秒防重锁，回滚与手动回滚都会写 tms_schema_rollback_log 并通知侧车刷新缓存。
 */
@Component
public class SchemaRollbackGuard
{
    private static final Logger log = LoggerFactory.getLogger(SchemaRollbackGuard.class);
    private static final String WIN_PREFIX = "tms:schema:win:";
    private static final String CHECK_LOCK = "tms:schema:rb:lock:";

    @Autowired
    private TmsFormSchemaMapper formSchemaMapper;

    @Autowired
    private StringRedisTemplate stringRedisTemplate;

    @Autowired
    private JdbcTemplate jdbcTemplate;

    @Autowired
    private ObjectProvider<ITmsAssistantService> assistantServiceProvider;

    @Value("${assistant.schema-rollback-min-samples:20}")
    private int minSamples;

    @Value("${assistant.schema-rollback-error-rate:0.10}")
    private double maxErrorRate;

    public void recordOutcome(String formKey, Object versionObj, boolean error)
    {
        if (!SchemaYamlUtils.isValidFormKey(formKey) || versionObj == null)
        {
            return;
        }
        int version;
        try
        {
            version = Integer.parseInt(String.valueOf(versionObj));
        }
        catch (Exception e)
        {
            return;
        }
        if (version <= 0)
        {
            return;
        }
        try
        {
            long minute = System.currentTimeMillis() / 60000L;
            String key = windowKey(formKey, version, minute);
            stringRedisTemplate.opsForHash().increment(key, "total", 1L);
            if (error)
            {
                stringRedisTemplate.opsForHash().increment(key, "err", 1L);
            }
            stringRedisTemplate.expire(key, 15, TimeUnit.MINUTES);
            checkAutoRollback(formKey, version);
        }
        catch (Exception e)
        {
            // Redis 故障不阻断填报主链路
            log.warn("Schema 错误率统计跳过: {}", e.getClass().getSimpleName());
        }
    }

    private String windowKey(String formKey, int version, long minute)
    {
        return WIN_PREFIX + formKey + ":" + version + ":" + minute;
    }

    public void checkAutoRollback(String formKey, int onlineVersion)
    {
        String lock = CHECK_LOCK + formKey;
        try
        {
            Boolean first = stringRedisTemplate.opsForValue().setIfAbsent(lock, "1", 30, TimeUnit.SECONDS);
            if (!Boolean.TRUE.equals(first))
            {
                return;
            }
            long nowMin = System.currentTimeMillis() / 60000L;
            long total = 0L;
            long err = 0L;
            for (long m = nowMin - 4; m <= nowMin; m++)
            {
                Map<Object, Object> entries = stringRedisTemplate.opsForHash().entries(windowKey(formKey, onlineVersion, m));
                total += parseLong(entries.get("total"));
                err += parseLong(entries.get("err"));
            }
            if (total >= Math.max(1, minSamples) && err > 0)
            {
                double rate = (double) err / (double) total;
                if (rate > maxErrorRate)
                {
                    log.warn("Schema 5 分钟滚动错误率超阈值，触发自动回滚: formKey={}, version={}, samples={}, err={}, rate={}",
                            formKey, onlineVersion, total, err, rate);
                    doRollback(formKey, null, "5分钟滚动错误率 " + String.format("%.2f%%", rate * 100.0)
                            + " 超过阈值（样本 " + total + "）", "auto", rate, (int) total, "auto-guard");
                }
            }
        }
        catch (ServiceException e)
        {
            throw e;
        }
        catch (Exception e)
        {
            log.warn("Schema 自动回滚检查异常: {}", e.getClass().getSimpleName());
        }
    }

    public List<Map<String, Object>> rollbackLogs(String formKey)
    {
        if (StringUtils.isEmpty(formKey))
        {
            return jdbcTemplate.queryForList(
                    "SELECT id, form_key AS formKey, from_version AS fromVersion, to_version AS toVersion, reason, "
                            + "trigger_type AS triggerType, error_rate AS errorRate, sample_count AS sampleCount, "
                            + "operator, create_time AS createTime FROM tms_schema_rollback_log ORDER BY id DESC LIMIT 50");
        }
        return jdbcTemplate.queryForList(
                "SELECT id, form_key AS formKey, from_version AS fromVersion, to_version AS toVersion, reason, "
                        + "trigger_type AS triggerType, error_rate AS errorRate, sample_count AS sampleCount, "
                        + "operator, create_time AS createTime FROM tms_schema_rollback_log WHERE form_key = ? "
                        + "ORDER BY id DESC LIMIT 50", formKey);
    }

    @Transactional(rollbackFor = Exception.class)
    public int manualRollback(String formKey, Long targetSchemaId, String reason, String operator)
    {
        return doRollback(formKey, targetSchemaId, reason, "manual", null, null, operator);
    }

    private int doRollback(String formKey, Long targetSchemaId, String reason, String triggerType,
            Double errorRate, Integer sampleCount, String operator)
    {
        if (!SchemaYamlUtils.isValidFormKey(formKey))
        {
            throw new ServiceException("表单标识不合法");
        }
        TmsFormSchema currentOnline = findOnline(formKey);
        if (currentOnline == null)
        {
            throw new ServiceException("当前表单没有线上版本，无法回滚");
        }
        TmsFormSchema target = null;
        if (targetSchemaId != null)
        {
            target = formSchemaMapper.selectFormSchemaById(targetSchemaId);
            if (target == null || !formKey.equals(target.getFormKey()))
            {
                throw new ServiceException("目标回滚版本不存在");
            }
            if (target.getOnlineTime() == null)
            {
                throw new ServiceException("目标版本从未发布上线，不能作为回滚目标");
            }
        }
        else
        {
            List<TmsFormSchema> versions = formSchemaMapper.selectVersionsByFormKey(formKey);
            for (TmsFormSchema item : versions)
            {
                if (item.getVersion() != null && item.getVersion() < currentOnline.getVersion()
                        && item.getOnlineTime() != null)
                {
                    target = item;
                    break;
                }
            }
        }
        if (target == null)
        {
            throw new ServiceException("没有可回滚的历史线上版本");
        }
        if (target.getSchemaId().equals(currentOnline.getSchemaId()))
        {
            throw new ServiceException("目标版本已是当前线上版本");
        }
        TmsFormSchema fullTarget = formSchemaMapper.selectFormSchemaById(target.getSchemaId());
        SchemaYamlUtils.validate(formKey, fullTarget.getYamlContent());

        formSchemaMapper.offlineOthers(formKey, target.getSchemaId());
        formSchemaMapper.updateStatus(target.getSchemaId(), "online", 0, new Date(), operator);
        jdbcTemplate.update(
                "INSERT INTO tms_schema_rollback_log (form_key, from_version, to_version, reason, trigger_type, "
                        + "error_rate, sample_count, operator, create_time) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NOW())",
                formKey, currentOnline.getVersion(), target.getVersion(), reason == null ? "" : reason,
                triggerType, errorRate, sampleCount, operator == null ? "system" : operator);

        final String fk = formKey;
        Runnable refresh = new Runnable()
        {
            @Override
            public void run()
            {
                try
                {
                    ITmsAssistantService svc = assistantServiceProvider.getIfAvailable();
                    if (svc != null)
                    {
                        svc.refreshSchemas();
                    }
                }
                catch (Exception e)
                {
                    log.warn("回滚后刷新侧车 Schema 失败（轮询会兜底）: {}", e.getClass().getSimpleName());
                }
            }
        };
        if (TransactionSynchronizationManager.isSynchronizationActive())
        {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization()
            {
                @Override
                public void afterCommit()
                {
                    refresh.run();
                }
            });
        }
        else
        {
            refresh.run();
        }
        log.info("Schema 回滚完成: formKey={}, fromV={}, toV={}, trigger={}, operator={}",
                fk, currentOnline.getVersion(), target.getVersion(), triggerType, operator);
        return target.getVersion();
    }

    private TmsFormSchema findOnline(String formKey)
    {
        TmsFormSchema query = new TmsFormSchema();
        query.setFormKey(formKey);
        query.setStatus("online");
        List<TmsFormSchema> list = formSchemaMapper.selectFormSchemaList(query);
        if (list == null)
        {
            return null;
        }
        for (TmsFormSchema item : list)
        {
            if ("online".equals(item.getStatus()))
            {
                return item;
            }
        }
        return list.isEmpty() ? null : list.get(0);
    }

    private static long parseLong(Object v)
    {
        try
        {
            return v == null ? 0L : Long.parseLong(String.valueOf(v));
        }
        catch (Exception e)
        {
            return 0L;
        }
    }
}
