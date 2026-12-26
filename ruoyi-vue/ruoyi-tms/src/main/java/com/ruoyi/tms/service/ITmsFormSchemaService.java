package com.ruoyi.tms.service;

import java.util.List;
import com.ruoyi.tms.domain.TmsFormSchema;

/**
 * 表单 Schema 版本 服务层（阶段二 v2 P0）
 *
 * 生命周期：新建草稿 → 发布（online）/ 灰度（gray）→ 下线（offline）。
 * 发布是「版本快照 + 状态流转」：同一 formKey 同时最多一个 online 版本，
 * 新版本上线时旧版本自动降级为 offline，历史版本始终保留可追溯。
 *
 * @author ruoyi
 */
public interface ITmsFormSchemaService
{
    /** 版本列表 */
    List<TmsFormSchema> selectFormSchemaList(TmsFormSchema query);

    /** 版本详情（含 YAML 正文） */
    TmsFormSchema selectFormSchemaById(Long schemaId);

    /** 某表单的全部版本 */
    List<TmsFormSchema> selectVersions(String formKey);

    /** 新建草稿（版本号自增，状态 draft） */
    int createDraft(TmsFormSchema schema, String operator);

    /** 修改草稿（仅 draft 可改，已发布版本只读） */
    int updateDraft(TmsFormSchema schema, String operator);

    /** 发布：置为 online，并把同表单其他 online/gray 版本下线 */
    int publish(Long schemaId, String operator);

    /** 灰度发布：置为 gray 并设置比例（0~100），同表单 online 版本暂时保留 */
    int gray(Long schemaId, Integer grayRatio, String operator);

    /** 下线 */
    int offline(Long schemaId, String operator);

    /** 删除（online/gray 状态禁止删除） */
    int delete(Long schemaId, String operator);

    /** 通知侧车刷新 Schema 缓存（发布/下线后调用，失败只告警不影响事务） */
    boolean notifyAssistantRefresh();

    /** 手动回滚到上一已发布版本或指定历史线上版本，返回回滚后的线上版本号 */
    public int rollback(String formKey, Long targetSchemaId, String reason, String operator);
}
