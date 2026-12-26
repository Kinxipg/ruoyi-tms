package com.ruoyi.tms.controller;

import java.util.Map;
import javax.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.tms.domain.app.CarrierLoginUser;
import com.ruoyi.tms.service.ITmsAssistantService;

/**
 * AI 填报助手（承运商移动端入口）
 *
 * 与管理端 /tms/assistant 共用同一套薄网关：识别、校验仍在 Python 侧车完成，
 * 本类只负责把承运商登录态映射成限流/幂等主体（carrier:{carrierId}）。
 *
 * 走 /tms/app/ 前缀，由 CarrierAuthenticationTokenFilter 校验令牌，不走 sys 菜单权限。
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/app/assistant")
public class TmsAppAssistantController extends TmsAppBaseController
{
    @Autowired
    private ITmsAssistantService assistantService;

    /**
     * 智能识别并生成回填建议
     */
    @PostMapping("/fill")
    public AjaxResult fill(HttpServletRequest request, @RequestBody Map<String, Object> param)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        return AjaxResult.success(assistantService.fill(param, "carrier:" + loginUser.getCarrierId()));
    }

    /**
     * 可用表单 Schema 列表
     */
    @GetMapping("/schemas")
    public AjaxResult schemas(HttpServletRequest request)
    {
        requireLogin(request);
        return AjaxResult.success(assistantService.schemas());
    }

    /**
     * 单个表单 Schema
     */
    @GetMapping("/schemas/{formKey}")
    public AjaxResult schema(HttpServletRequest request, @PathVariable("formKey") String formKey)
    {
        requireLogin(request);
        return AjaxResult.success(assistantService.schema(formKey));
    }
}
