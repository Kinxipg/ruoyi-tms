package com.ruoyi.tms.auth;

import java.util.Set;
import java.util.concurrent.TimeUnit;
import javax.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.data.redis.core.SetOperations;
import org.springframework.stereotype.Component;
import com.ruoyi.common.constant.Constants;
import com.ruoyi.common.core.redis.RedisCache;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.common.utils.uuid.IdUtils;
import com.ruoyi.tms.domain.app.CarrierLoginUser;

/**
 * 承运商端 Token 服务
 *
 * 与后台 SysUser 的 token 完全隔离：使用独立 Redis key 前缀、独立过期时间，
 * 后台 token 无法访问 /tms/app/**，承运商 token 也无法访问后台接口。
 *
 * 另维护一条反向索引 tms_carrier_tokens:{carrierId} -> {token...}，
 * 承运商被停用/删除/重置密码时据此一次性抹掉其全部会话（P1-07、P1-15）。
 *
 * @author ruoyi
 */
@Component
public class CarrierTokenService
{
    /** 承运商令牌 Redis 前缀 */
    public static final String CARRIER_TOKEN_KEY = "tms_carrier_token:";

    /** 承运商 -> 令牌集合 反向索引前缀 */
    public static final String CARRIER_TOKENS_KEY = "tms_carrier_tokens:";

    /** 绝对会话上限（小时）：超过后无论是否活跃一律重新登录（P1-09） */
    public static final int MAX_SESSION_HOURS = 12;

    /** 令牌有效期（分钟） */
    private static final long EXPIRE_MINUTES = 120L;

    /** 剩余有效期不足该分钟数时自动续期 */
    private static final long REFRESH_THRESHOLD_MINUTES = 20L;

    /** 反向索引集合的存活时间（小时） */
    private static final long TOKENS_INDEX_EXPIRE_HOURS = MAX_SESSION_HOURS;

    @Autowired
    private RedisCache redisCache;

    /**
     * 创建令牌并写入 Redis
     */
    public String createToken(CarrierLoginUser loginUser)
    {
        String token = IdUtils.fastUUID();
        loginUser.setToken(token);
        // 登录时刻只在此处落一次，续期时不再覆盖，作为绝对会话上限的基准
        loginUser.setLoginTime(new java.util.Date());
        loginUser.setExpireTime(System.currentTimeMillis() + EXPIRE_MINUTES * 60 * 1000);
        refreshToken(loginUser);
        // 写入反向索引，便于承运商停用/删除/改密时按 carrierId 批量失效
        addTokenToCarrierIndex(loginUser.getCarrierId(), token);
        return token;
    }

    /**
     * 刷新登录态（续期 + 覆盖写回）
     *
     * 只延长 expireTime（滑动续期），loginTime 保持首次登录时刻不变，
     * 否则绝对会话上限永远达不到（P1-09）。
     */
    public void refreshToken(CarrierLoginUser loginUser)
    {
        if (loginUser == null)
        {
            return;
        }
        if (loginUser.getLoginTime() == null)
        {
            // 兼容上线前已签发、未写入 loginTime 的历史令牌
            loginUser.setLoginTime(new java.util.Date());
        }
        loginUser.setExpireTime(System.currentTimeMillis() + EXPIRE_MINUTES * 60 * 1000);
        redisCache.setCacheObject(getTokenKey(loginUser.getToken()), loginUser, (int) EXPIRE_MINUTES, TimeUnit.MINUTES);
    }

    /**
     * 依据请求头还原登录态，并做自动续期
     */
    public CarrierLoginUser getLoginUser(HttpServletRequest request)
    {
        String token = getToken(request);
        if (StringUtils.isEmpty(token))
        {
            return null;
        }
        return getLoginUser(token);
    }

    public CarrierLoginUser getLoginUser(String token)
    {
        if (StringUtils.isEmpty(token))
        {
            return null;
        }
        CarrierLoginUser loginUser = redisCache.getCacheObject(getTokenKey(token));
        if (loginUser == null)
        {
            return null;
        }
        // 绝对会话上限：登录超过 12 小时即强制重新登录，滑动续期不能让会话无限延长
        if (isSessionOverAbsoluteLimit(loginUser))
        {
            delLoginUser(token);
            return null;
        }
        long remainMillis = loginUser.getExpireTime() == null ? 0L : loginUser.getExpireTime() - System.currentTimeMillis();
        if (remainMillis < REFRESH_THRESHOLD_MINUTES * 60 * 1000)
        {
            refreshToken(loginUser);
        }
        return loginUser;
    }

    /**
     * 注销登录态（同时清理反向索引）
     */
    public void delLoginUser(String token)
    {
        if (StringUtils.isEmpty(token))
        {
            return;
        }
        String tokenKey = getTokenKey(token);
        // 先取一次登录态，才能在不额外查询的情况下拿到 carrierId 并清理反向索引
        CarrierLoginUser loginUser = redisCache.getCacheObject(tokenKey);
        redisCache.deleteObject(tokenKey);
        if (loginUser != null && loginUser.getCarrierId() != null)
        {
            removeTokenFromCarrierIndex(loginUser.getCarrierId(), token);
        }
    }

    /**
     * 按承运商批量失效：删除该承运商名下全部令牌及反向索引本身（P1-07）
     *
     * @param carrierId 承运商ID
     */
    public void invalidateByCarrierId(Long carrierId)
    {
        if (carrierId == null)
        {
            return;
        }
        String indexKey = getCarrierTokensKey(carrierId);
        Set<String> tokens = redisCache.getCacheSet(indexKey);
        if (tokens != null && !tokens.isEmpty())
        {
            for (String token : tokens)
            {
                if (StringUtils.isNotEmpty(token))
                {
                    redisCache.deleteObject(getTokenKey(token));
                }
            }
        }
        redisCache.deleteObject(indexKey);
    }

    /**
     * 是否已超过绝对会话上限
     */
    private boolean isSessionOverAbsoluteLimit(CarrierLoginUser loginUser)
    {
        if (loginUser.getLoginTime() == null)
        {
            return false;
        }
        long elapsedMillis = System.currentTimeMillis() - loginUser.getLoginTime().getTime();
        return elapsedMillis >= MAX_SESSION_HOURS * 60L * 60L * 1000L;
    }

    /**
     * 把令牌加入承运商反向索引，并设置与令牌同寿命的过期时间
     */
    private void addTokenToCarrierIndex(Long carrierId, String token)
    {
        if (carrierId == null || StringUtils.isEmpty(token))
        {
            return;
        }
        String indexKey = getCarrierTokensKey(carrierId);
        carrierTokenSetOps().add(indexKey, token);
        redisCache.expire(indexKey, TOKENS_INDEX_EXPIRE_HOURS, TimeUnit.HOURS);
    }

    /**
     * 把令牌从承运商反向索引中移除
     */
    private void removeTokenFromCarrierIndex(Long carrierId, String token)
    {
        if (carrierId == null || StringUtils.isEmpty(token))
        {
            return;
        }
        carrierTokenSetOps().remove(getCarrierTokensKey(carrierId), token);
    }

    /**
     * 反向索引使用 Redis Set（key 用 StringRedisSerializer，成员走 FastJson2，读出即 String）
     */
    @SuppressWarnings("unchecked")
    private SetOperations<String, String> carrierTokenSetOps()
    {
        return redisCache.redisTemplate.opsForSet();
    }

    /**
     * 从请求头解析 token：优先 Authorization: Bearer xxx，其次 Tms-Token
     *
     * 说明：不再支持 URL query 传参（?token=xxx），避免令牌进入访问日志、Referer 与浏览器历史（P1-08）。
     */
    public static String getToken(HttpServletRequest request)
    {
        String header = request.getHeader("Authorization");
        if (StringUtils.isNotEmpty(header) && header.startsWith(Constants.TOKEN_PREFIX))
        {
            return header.substring(Constants.TOKEN_PREFIX.length()).trim();
        }
        if (StringUtils.isNotEmpty(header) && !"undefined".equals(header) && !"null".equals(header))
        {
            return header.trim();
        }
        String token = request.getHeader("Tms-Token");
        return StringUtils.isEmpty(token) ? null : token.trim();
    }

    private String getTokenKey(String token)
    {
        return CARRIER_TOKEN_KEY + token;
    }

    private String getCarrierTokensKey(Long carrierId)
    {
        return CARRIER_TOKENS_KEY + carrierId;
    }
}
