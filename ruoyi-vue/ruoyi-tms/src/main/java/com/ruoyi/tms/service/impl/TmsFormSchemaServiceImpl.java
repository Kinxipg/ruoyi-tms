package com.ruoyi.tms.service.impl;

import java.util.Date;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.tms.domain.TmsFormSchema;
import com.ruoyi.tms.mapper.TmsFormSchemaMapper;
import com.ruoyi.tms.service.ITmsAssistantService;
import com.ruoyi.tms.service.ITmsFormSchemaService;
import com.ruoyi.tms.util.SchemaYamlUtils;

/**
 * 表单 Schema 版本 服务实现
 *
 * 红线：本类只负责「版本管理与状态流转」，不做任何字段抽取/校验；字段语义由 Python 侧车解释。
 *
 * @author ruoyi
 */
@Service
public class TmsFormSchemaServiceImpl implements ITmsFormSchemaService
{
    private static final Logger log = LoggerFactory.getLogger(TmsFormSchemaServiceImpl.class);

    /** 参与线上解析的状态（这两个状态禁止直接删除） */
    private static final String STATUS_ONLINE = "online";
    private static final String STATUS_GRAY = "gray";
    private static final String STATUS_DRAFT = "draft";
    private static final String STATUS_OFFLINE = "offline";

    @Autowired
    private TmsFormSchemaMapper formSchemaMapper;

    @Autowired
    private ITmsAssistantService assistantService;

    @Autowired
    private com.ruoyi.tms.service.SchemaRollbackGuard schemaRollbackGuard;

    @Override
    public List<TmsFormSchema> selectFormSchemaList(TmsFormSchema query)
    {
        return formSchemaMapper.selectFormSchemaList(query == null ? new TmsFormSchema() : query);
    }

    @Override
    public TmsFormSchema selectFormSchemaById(Long schemaId)
    {
        TmsFormSchema schema = formSchemaMapper.selectFormSchemaById(schemaId);
        if (schema == null)
        {
            throw new ServiceException("表单版本不存在或已删除");
        }
        schema.setFieldCount(SchemaYamlUtils.countFields(schema.getYamlContent()));
        return schema;
    }

    @Override
    public List<TmsFormSchema> selectVersions(String formKey)
    {
        if (!SchemaYamlUtils.isValidFormKey(formKey))
        {
            throw new ServiceException("表单标识不合法（字母开头，允许字母/数字/下划线/中划线，最长 32）");
        }
        return formSchemaMapper.selectVersionsByFormKey(formKey);
    }

    @Override
    public int createDraft(TmsFormSchema schema, String operator)
    {
        if (schema == null)
        {
            throw new ServiceException("参数不能为空");
        }
        String formKey = StringUtils.trim(schema.getFormKey());
        if (!SchemaYamlUtils.isValidFormKey(formKey))
        {
            throw new ServiceException("表单标识不合法（字母开头，允许字母/数字/下划线/中划线，最长 32）");
        }
        SchemaYamlUtils.Result result = SchemaYamlUtils.validate(formKey, schema.getYamlContent());

        Integer maxVersion = formSchemaMapper.selectMaxVersion(formKey);
        schema.setFormKey(formKey);
        schema.setFormTitle(StringUtils.isEmpty(schema.getFormTitle()) ? result.getTitle() : schema.getFormTitle());
        schema.setVersion(maxVersion == null ? 1 : maxVersion + 1);
        schema.setStatus(STATUS_DRAFT);
        schema.setGrayRatio(0);
        schema.setCreateBy(operator);
        int rows = formSchemaMapper.insertFormSchema(schema);
        log.info("新建表单 Schema 草稿, formKey={}, version={}, fields={}, operator={}",
                formKey, schema.getVersion(), result.getFieldCount(), operator);
        return rows;
    }

    @Override
    public int updateDraft(TmsFormSchema schema, String operator)
    {
        if (schema == null || schema.getSchemaId() == null)
        {
            throw new ServiceException("缺少版本ID");
        }
        TmsFormSchema exist = formSchemaMapper.selectFormSchemaById(schema.getSchemaId());
        if (exist == null)
        {
            throw new ServiceException("表单版本不存在或已删除");
        }
        if (!STATUS_DRAFT.equals(exist.getStatus()))
        {
            // 已发布版本只读：要改内容请「基于此版本复制新草稿」，保证线上版本可追溯
            throw new ServiceException("只有草稿可以修改，已" + label(exist.getStatus()) + "的版本是只读快照");
        }
        if (StringUtils.isNotEmpty(schema.getYamlContent()))
        {
            SchemaYamlUtils.Result result = SchemaYamlUtils.validate(exist.getFormKey(), schema.getYamlContent());
            if (StringUtils.isEmpty(schema.getFormTitle()))
            {
                schema.setFormTitle(result.getTitle());
            }
        }
        schema.setUpdateBy(operator);
        int rows = formSchemaMapper.updateDraft(schema);
        if (rows == 0)
        {
            throw new ServiceException("保存失败：该版本已不是草稿，请刷新后重试");
        }
        log.info("修改表单 Schema 草稿, schemaId={}, operator={}", schema.getSchemaId(), operator);
        return rows;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int publish(Long schemaId, String operator)
    {
        TmsFormSchema exist = formSchemaMapper.selectFormSchemaById(schemaId);
        if (exist == null)
        {
            throw new ServiceException("表单版本不存在或已删除");
        }
        if (STATUS_ONLINE.equals(exist.getStatus()))
        {
            throw new ServiceException("该版本已经是线上版本");
        }
        // 发布是最后一道闸：入库时校验过一次，这里再校验一次，防止库内被手工改坏
        SchemaYamlUtils.validate(exist.getFormKey(), exist.getYamlContent());

        formSchemaMapper.offlineOthers(exist.getFormKey(), schemaId);
        int rows = formSchemaMapper.updateStatus(schemaId, STATUS_ONLINE, 0, new Date(), operator);
        log.info("发布表单 Schema, formKey={}, version={}, operator={}",
                exist.getFormKey(), exist.getVersion(), operator);
        notifyAssistantRefreshAfterCommit();
        return rows;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int gray(Long schemaId, Integer grayRatio, String operator)
    {
        TmsFormSchema exist = formSchemaMapper.selectFormSchemaById(schemaId);
        if (exist == null)
        {
            throw new ServiceException("表单版本不存在或已删除");
        }
        if (grayRatio == null || grayRatio <= 0 || grayRatio > 100)
        {
            throw new ServiceException("灰度比例必须为 1~100 的整数");
        }
        SchemaYamlUtils.validate(exist.getFormKey(), exist.getYamlContent());

        // 灰度不动同表单的 online 版本：未命中灰度的用户继续用线上版本
        int rows = formSchemaMapper.updateStatus(schemaId, STATUS_GRAY, grayRatio, new Date(), operator);
        log.info("灰度发布表单 Schema, formKey={}, version={}, ratio={}%, operator={}",
                exist.getFormKey(), exist.getVersion(), grayRatio, operator);
        notifyAssistantRefreshAfterCommit();
        return rows;
    }

    @Override
    public int offline(Long schemaId, String operator)
    {
        TmsFormSchema exist = formSchemaMapper.selectFormSchemaById(schemaId);
        if (exist == null)
        {
            throw new ServiceException("表单版本不存在或已删除");
        }
        if (STATUS_OFFLINE.equals(exist.getStatus()))
        {
            throw new ServiceException("该版本已经是下线状态");
        }
        int rows = formSchemaMapper.updateStatus(schemaId, STATUS_OFFLINE, 0, null, operator);
        log.info("下线表单 Schema, formKey={}, version={}, operator={}",
                exist.getFormKey(), exist.getVersion(), operator);
        notifyAssistantRefreshAfterCommit();
        return rows;
    }

    @Override
    public int delete(Long schemaId, String operator)
    {
        TmsFormSchema exist = formSchemaMapper.selectFormSchemaById(schemaId);
        if (exist == null)
        {
            throw new ServiceException("表单版本不存在或已删除");
        }
        if (STATUS_ONLINE.equals(exist.getStatus()) || STATUS_GRAY.equals(exist.getStatus()))
        {
            throw new ServiceException("线上/灰度版本不能删除，请先下线");
        }
        int rows = formSchemaMapper.deleteFormSchemaById(schemaId, operator);
        log.info("删除表单 Schema, formKey={}, version={}, operator={}",
                exist.getFormKey(), exist.getVersion(), operator);
        return rows;
    }

    /**
     * 事务提交后再通知侧车预热缓存。
     *
     * 时序原因：发布/灰度/下线都在事务内改状态，若在事务内通知，侧车那一瞬间读到的是「未提交的旧数据」，
     * 会把旧快照写进自己的缓存指纹，等于白刷一次；必须等提交后置回调再通知，侧车立刻就能看到新版本。
     */
    private void notifyAssistantRefreshAfterCommit()
    {
        if (TransactionSynchronizationManager.isSynchronizationActive())
        {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization()
            {
                @Override
                public void afterCommit()
                {
                    notifyAssistantRefresh();
                }
            });
            return;
        }
        notifyAssistantRefresh();
    }

    @Override
    public boolean notifyAssistantRefresh()
    {
        try
        {
            assistantService.refreshSchemas();
            return true;
        }
        catch (Exception e)
        {
            // 侧车不可用不影响发布结果：注册表默认 30s 轮询会自动生效，无需重启
            log.warn("通知侧车刷新 Schema 失败（将由其轮询自动生效）, err={}", e.getClass().getSimpleName());
            return false;
        }
    }

    @Override
    public int rollback(String formKey, Long targetSchemaId, String reason, String operator)
    {
        return schemaRollbackGuard.manualRollback(formKey, targetSchemaId, reason, operator);
    }

    public List<java.util.Map<String, Object>> rollbackLogs(String formKey)
    {
        return schemaRollbackGuard.rollbackLogs(formKey);
    }

    private String label(String status)
    {
        if (STATUS_ONLINE.equals(status))
        {
            return "发布";
        }
        if (STATUS_GRAY.equals(status))
        {
            return "灰度";
        }
        if (STATUS_OFFLINE.equals(status))
        {
            return "下线";
        }
        return "提交";
    }
}
