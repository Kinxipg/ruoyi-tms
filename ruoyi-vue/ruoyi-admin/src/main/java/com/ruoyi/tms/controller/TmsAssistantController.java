package com.ruoyi.tms.controller;

import java.io.IOException;
import java.util.Map;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import javax.servlet.http.HttpServletRequest;
import org.springframework.web.multipart.MultipartFile;
import com.ruoyi.common.core.domain.model.LoginUser;
import com.ruoyi.framework.web.service.TokenService;
import com.ruoyi.common.annotation.Anonymous;
import com.ruoyi.common.core.controller.BaseController;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.common.utils.SecurityUtils;
import com.ruoyi.tms.service.ITmsAssistantService;

/**
 * AI 填报助手（管理端薄网关）
 *
 * 说明：本接口仅做鉴权、限流、幂等与透传，识别与字段校验在 Python 侧车 assistant-service 内完成，
 * Java 侧不含任何大模型逻辑。
 *
 * 注意：此处刻意不加 @Log，避免把用户输入原文写入 sys_oper_log（日志脱敏红线）。
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/assistant")
public class TmsAssistantController extends BaseController
{
    @Autowired
    private ITmsAssistantService assistantService;

    @Autowired
    private TokenService tokenService;

    @Value("${assistant.internal-key:dev-internal-key}")
    private String internalKey;

    /**
     * 智能识别并生成回填建议
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill')")
    @PostMapping("/fill")
    public AjaxResult fill(@RequestBody Map<String, Object> param)
    {
        return AjaxResult.success(assistantService.fill(param));
    }

    /**
     * 跨表单批量填报（v2 增强）：多行文本 → 多条回填建议（不提交）
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill')")
    @PostMapping("/batch")
    public AjaxResult batch(@RequestBody Map<String, Object> param)
    {
        return AjaxResult.success(assistantService.batch(param, SecurityUtils.getUsername()));
    }

    /**
     * 可用表单 Schema 列表
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill')")
    @GetMapping("/schemas")
    public AjaxResult schemas()
    {
        return AjaxResult.success(assistantService.schemas());
    }

    /**
     * 单个表单 Schema
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill')")
    @GetMapping("/schemas/{formKey}")
    public AjaxResult schema(@PathVariable("formKey") String formKey,
            @RequestParam(value = "version", required = false, defaultValue = "0") Integer version)
    {
        return AjaxResult.success(assistantService.schema(formKey, version == null ? 0 : version,
                SecurityUtils.getUsername()));
    }

    /**
     * 多轮填报：起一轮会话，返回"还缺什么"的追问或本轮回填结论（不提交）
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill')")
    @PostMapping("/chat")
    public AjaxResult chat(@RequestBody Map<String, Object> param)
    {
        return AjaxResult.success(assistantService.chat(param, SecurityUtils.getUsername()));
    }

    /**
     * 多轮填报：回答追问（会话由侧车按 sessionId 恢复，前端不必保存中间状态）
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill')")
    @PostMapping("/chat/{sessionId}/resume")
    public AjaxResult resume(@PathVariable("sessionId") String sessionId, @RequestBody Map<String, Object> param)
    {
        return AjaxResult.success(assistantService.resume(sessionId, param, SecurityUtils.getUsername()));
    }

    /**
     * 多轮会话快照（FR17）：刷新页面后按 sessionId 续接
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill')")
    @GetMapping("/chat/{sessionId}")
    public AjaxResult chatSnapshot(@PathVariable("sessionId") String sessionId)
    {
        return AjaxResult.success(assistantService.chatSnapshot(sessionId, SecurityUtils.getUsername()));
    }

    /**
     * 结束会话（FR17）：用户确认回填完成 / 显式关闭
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill')")
    @DeleteMapping("/chat/{sessionId}")
    public AjaxResult endChat(@PathVariable("sessionId") String sessionId)
    {
        return AjaxResult.success(assistantService.endChat(sessionId, SecurityUtils.getUsername()));
    }

    /**
     * 拍照识别：证件照片 → 字段候选 → 同一套代码校验
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill')")
    @PostMapping("/ocr")
    public AjaxResult ocr(@RequestParam("file") MultipartFile file,
            @RequestParam(value = "formKey", required = false, defaultValue = "driver") String formKey,
            @RequestParam(value = "sessionId", required = false, defaultValue = "") String sessionId,
            @RequestParam(value = "field", required = false) String field)
    {
        try
        {
            return AjaxResult.success(assistantService.ocr(file.getBytes(), file.getOriginalFilename(),
                    file.getContentType(), formKey, sessionId, SecurityUtils.getUsername(), field));
        }
        catch (IOException e)
        {
            return AjaxResult.error("读取上传图片失败，请重新拍摄");
        }
    }

    /**
     * 附件回填（FR14）：通用上传通道拿到 URL 后，落到表单的附件字段（不提交表单）
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill')")
    @PostMapping("/attachment")
    public AjaxResult attachment(@RequestBody Map<String, Object> param)
    {
        return AjaxResult.success(assistantService.attachment(param, SecurityUtils.getUsername()));
    }

    /**
     * 数据源字段检索（FR13）：下拉/澄清候选，走白名单只读查询
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill') or @ss.hasPermi('tms:order:list') or @ss.hasPermi('tms:schema:list')")
    @GetMapping("/datasource")
    public AjaxResult datasource(@RequestParam("provider") String provider,
            @RequestParam(value = "keyword", required = false, defaultValue = "") String keyword,
            @RequestParam(value = "limit", required = false, defaultValue = "8") Integer limit,
            @RequestParam(value = "parentValue", required = false) String parentValue,
            @RequestParam(value = "scope", required = false) String scope)
    {
        return AjaxResult.success(assistantService.datasource(provider, keyword, limit, parentValue, scope,
                SecurityUtils.getLoginUser()));
    }

    /**
     * 侧车（Python）数据源检索入口：X-Assistant-Key 服务间认证 + 用户 token 权限双重校验。
     * 红线 10：即使持有 internalKey，也必须带真实用户 token，业务数据源按该用户 list 权限过滤，
     * 绝不因拿到内部密钥就放开全表（防越权代查）。
     */
    @Anonymous
    @GetMapping("/internal/lookup")
    public AjaxResult internalLookup(@RequestParam("provider") String provider,
            @RequestParam(value = "keyword", required = false, defaultValue = "") String keyword,
            @RequestParam(value = "limit", required = false, defaultValue = "8") Integer limit,
            @RequestParam(value = "parentValue", required = false) String parentValue,
            @RequestParam(value = "scope", required = false) String scope,
            @RequestHeader(value = "X-Assistant-Key", required = false) String assistantKey,
            HttpServletRequest request)
    {
        if (assistantKey == null || !assistantKey.equals(internalKey))
        {
            return AjaxResult.error(403, "无权访问");
        }
        LoginUser loginUser = tokenService.getLoginUser(request);
        if (loginUser == null)
        {
            return AjaxResult.error(401, "用户登录状态已失效，无法检索业务数据源");
        }
        return AjaxResult.success(assistantService.datasource(provider, keyword, limit, parentValue, scope, loginUser));
    }

    /** 阶段二智能 Agent：工具循环调用（只读白名单工具，多候选交用户点选，永不代提交） */
    @PreAuthorize("@ss.hasPermi('tms:agent:use') or @ss.hasPermi('tms:assistant:fill')")
    @PostMapping("/agent/invoke")
    public AjaxResult agentInvoke(@RequestBody Map<String, Object> param)
    {
        return AjaxResult.success(assistantService.agentInvoke(param, SecurityUtils.getUsername()));
    }

    /** 阶段二智能 Agent：按当前用户角色返回可用工具列表 */
    @PreAuthorize("@ss.hasPermi('tms:agent:use') or @ss.hasPermi('tms:assistant:fill')")
    @GetMapping("/agent/tools")
    public AjaxResult agentTools()
    {
        return AjaxResult.success(assistantService.agentTools(SecurityUtils.getUsername()));
    }

    /**
     * 观测汇总（看板页数据源）：调用量 / token / 延迟 P95 / 工具失败分布
     */
    @PreAuthorize("@ss.hasPermi('tms:assistant:fill')")
    @GetMapping("/metrics")
    public AjaxResult metrics(@RequestParam(value = "days", required = false, defaultValue = "7") Integer days)
    {
        return AjaxResult.success(assistantService.metrics(days == null ? 7 : days));
    }
}
