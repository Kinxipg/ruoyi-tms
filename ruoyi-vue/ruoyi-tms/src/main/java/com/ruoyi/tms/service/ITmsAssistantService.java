package com.ruoyi.tms.service;

import java.util.Map;

/**
 * AI 填报助手（薄网关：仅做鉴权、限流、幂等、透传与降级，不含任何大模型逻辑）
 *
 * @author ruoyi
 */
public interface ITmsAssistantService
{
    /**
     * 智能识别并生成回填建议（管理端：自动取当前登录用户作为限流/幂等主体）
     *
     * @param param 前端入参
     * @return 侧车返回的 data 结构（含 fields/skipped/rejected/lowConfidence/missing/degraded 等）
     */
    public Map<String, Object> fill(Map<String, Object> param);

    /**
     * 智能识别并生成回填建议（指定限流/幂等主体，供承运商端复用同一套网关能力）
     *
     * @param param 前端入参
     * @param userKey 限流与幂等的主体标识，例如 admin / carrier:100
     * @return 侧车返回的 data 结构
     */
    public Map<String, Object> fill(Map<String, Object> param, String userKey);

    /**
     * 跨表单批量填报（v2 增强）：多行文本 → 多条 FillData（逐条仍走同一套识别/校验）
     *
     * @param param 含 text / formKey / currentValues / schemaVersion
     * @param userKey 限流与观测的主体标识
     * @return 侧车返回的 data（total / records / crossForm / message）
     */
    public Map<String, Object> batch(Map<String, Object> param, String userKey);

    /**
     * 可用表单 Schema 列表
     */
    public Object schemas();

    /**
     * 单个表单 Schema
     */
    public Object schema(String formKey);

    /**
     * 单个表单 Schema（可指定版本，0 表示按 online/灰度解析）
     *
     * @param formKey 表单标识
     * @param version 版本 pin，0 表示按 online/灰度解析
     */
    public Object schema(String formKey, int version);

    /**
     * 单个表单 Schema（带用户标识：按该用户的灰度桶解析，便于管理端看到"我实际会拿到哪版"）
     *
     * @param formKey 表单标识
     * @param version 版本 pin，0 表示按 online/灰度解析
     * @param userKey 灰度分流用的用户标识，可为空
     */
    public Object schema(String formKey, int version, String userKey);

    /**
     * 强制侧车刷新 Schema 缓存（管理端发布/下线后预热用；不调用也会被侧车轮询自动感知）
     */
    public Object refreshSchemas();

    /**
     * 多轮会话（M1）：起一轮对话，返回本轮结论或"还缺什么"的追问
     *
     * @param param 含 text / formKey / sessionId / currentValues / schemaVersion
     * @param userKey 限流与观测的主体标识
     * @return 侧车 ChatReply（不包装 data 信封）
     */
    public Map<String, Object> chat(Map<String, Object> param, String userKey);

    /**
     * 多轮会话续话（M1）：回答上一轮的追问，会话状态由侧车按 sessionId 恢复
     *
     * @param sessionId 会话标识
     * @param param 含 answer（fields / text / form 三种形态之一）
     * @param userKey 限流与观测的主体标识
     */
    public Map<String, Object> resume(String sessionId, Map<String, Object> param, String userKey);

    /**
     * 多轮会话快照（FR17）：刷新页面后按 sessionId 续接，返回待答问题与已确定回填数据
     */
    public Map<String, Object> chatSnapshot(String sessionId, String userKey);

    /**
     * 多轮会话结束（FR17）：显式关闭会话，侧车物理删除检查点
     */
    public Map<String, Object> endChat(String sessionId, String userKey);

    /**
     * 拍照识别（M5）：证件照片 → 字段候选 → 同一套代码校验
     *
     * @param content 图片字节
     * @param filename 原始文件名（用于判断 jpg/png）
     * @param contentType 上传声明的类型
     * @param formKey 目标表单
     * @param userKey 限流与观测的主体标识
     */
    public Map<String, Object> ocr(byte[] content, String filename, String contentType, String formKey,
            String sessionId, String userKey);

    /**
     * 附件回填（FR14）：把通用上传通道返回的 URL 落到表单的附件字段
     *
     * @param param 含 formKey / url / field（field 可省略，默认第一个附件字段）
     * @param userKey 操作人（用于日志，不落原文）
     */
    public Map<String, Object> attachment(Map<String, Object> param, String userKey);

    /**
     * 数据源字段检索（FR13）：按白名单 provider 查候选（value/label/extra）。
     * 只接受白名单里的表（carrier/vehicle/driver/order/shipment/dept/post/user/dict），
     * 关键词一律参数绑定；查不到返回空列表，由调用方走「请先新增或手工选择」。
     *
     * @param provider 数据源标识
     * @param keyword 用户说的名字线索
     * @param limit 最多返回几条，空则 8，上限 20
     * @param parentValue 级联父值（例如按承运商过滤车辆）
     * @param scope 字典类型（dict 专用）
     */
    public Map<String, Object> datasource(String provider, String keyword, Integer limit, String parentValue, String scope);

    /**
     * 观测汇总（M4）：调用量、token、延迟 P95 等，供看板页使用
     *
     * @param days 统计窗口天数，0 或负数按 7 天
     */
    public Object metrics(int days);

    /** 拍照识别（带目标附件字段 field，支持附件 extractTo 场景） */
    public Map<String, Object> ocr(byte[] content, String filename, String contentType, String formKey,
            String sessionId, String userKey, String field);

    /** 数据源字段检索（按指定登录用户权限做业务表级鉴权） */
    public Map<String, Object> datasource(String provider, String keyword, Integer limit, String parentValue,
            String scope, com.ruoyi.common.core.domain.model.LoginUser loginUser);

    /** 阶段二 Agent 工具循环转发（只读工具白名单由侧车按角色执行） */
    public Map<String, Object> agentInvoke(Map<String, Object> param, String userKey);

    /** 阶段二 Agent 当前可用工具列表 */
    public Object agentTools(String userKey);
}
