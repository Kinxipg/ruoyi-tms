package com.ruoyi.tms.exception;

/**
 * 识别频率超限异常。
 *
 * 与普通业务异常区分开，便于 Web 层把它映射成 HTTP 429（Too Many Requests），
 * 而不是统一落到 500 业务异常。异常信息可直接展示给用户，不含任何敏感数据。
 *
 * @author ruoyi
 */
public class TmsRateLimitException extends RuntimeException
{
    private static final long serialVersionUID = 1L;

    /** 建议的重试等待秒数 */
    private final int retryAfterSeconds;

    public TmsRateLimitException(String message, int retryAfterSeconds)
    {
        super(message);
        this.retryAfterSeconds = retryAfterSeconds;
    }

    public int getRetryAfterSeconds()
    {
        return retryAfterSeconds;
    }
}
