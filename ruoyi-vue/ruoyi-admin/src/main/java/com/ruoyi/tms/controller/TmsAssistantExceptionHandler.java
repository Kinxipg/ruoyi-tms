package com.ruoyi.tms.controller;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.tms.exception.TmsRateLimitException;

/**
 * AI 填报助手的异常映射。
 *
 * 只作用于管理端与承运商端的两个助手入口，不影响全局异常处理：
 * 频率超限返回 HTTP 429 + 业务码 429，前端按错误提示展示；
 * 其余异常仍由 {@code GlobalExceptionHandler} 统一处理。
 *
 * @author ruoyi
 */
@RestControllerAdvice(assignableTypes = { TmsAssistantController.class, TmsAppAssistantController.class })
public class TmsAssistantExceptionHandler
{
    @ExceptionHandler(TmsRateLimitException.class)
    public ResponseEntity<AjaxResult> handleRateLimit(TmsRateLimitException e)
    {
        return ResponseEntity.status(HttpStatus.TOO_MANY_REQUESTS)
                .header("Retry-After", String.valueOf(e.getRetryAfterSeconds()))
                .body(AjaxResult.error(HttpStatus.TOO_MANY_REQUESTS.value(), e.getMessage()));
    }
}
