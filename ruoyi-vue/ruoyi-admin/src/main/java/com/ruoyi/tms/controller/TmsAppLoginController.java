package com.ruoyi.tms.controller;

import java.util.Date;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import javax.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import com.ruoyi.common.constant.UserConstants;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.common.utils.SecurityUtils;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.common.utils.ip.IpUtils;
import com.ruoyi.tms.auth.CarrierTokenService;
import com.ruoyi.tms.domain.TmsCarrier;
import com.ruoyi.tms.domain.app.CarrierLoginUser;
import com.ruoyi.tms.domain.dto.CarrierLoginBody;
import com.ruoyi.tms.mapper.TmsCarrierMapper;

/**
 * 承运商端登录
 *
 * 说明：承运商账号与后台 sys_user 完全隔离，使用独立的 tms_carrier.login_name / password，
 * 登录成功后签发独立的 UUID Token（Redis 存储），由 CarrierAuthenticationTokenFilter 校验。
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/app")
public class TmsAppLoginController
{
    /** 登录失败计数键前缀（按账号）：tms_login_fail:&lt;account&gt; */
    private static final String KEY_LOGIN_FAIL = "tms_login_fail:";

    /** 登录尝试限流键前缀（按 IP）：tms_login_ip:&lt;ip&gt; */
    private static final String KEY_LOGIN_IP = "tms_login_ip:";

    /** 连续失败次数上限，达到即锁定 */
    private static final int MAX_FAIL_COUNT = 5;

    /** 锁定时间（秒）：连续 5 次失败后锁定 10 分钟 */
    private static final long LOCK_SECONDS = 600L;

    /** 同一 IP 在一个窗口内允许的登录尝试次数 */
    private static final int MAX_IP_ATTEMPTS = 20;

    /** IP 限流窗口（秒） */
    private static final long IP_WINDOW_SECONDS = 60L;

    /** 统一的登录失败文案：不区分"账号不存在"与"密码错误"，避免账号枚举 */
    private static final String MSG_LOGIN_FAIL = "账号或密码错误";

    @Autowired
    private TmsCarrierMapper carrierMapper;

    @Autowired
    private CarrierTokenService carrierTokenService;

    /**
     * 登录失败计数与 IP 限流使用 StringRedisTemplate 而非 RedisCache：
     * RedisCache 未提供 increment，且其 value 走 FastJson 序列化，与字符串自增不兼容，
     * 故此处所有计数键统一使用字符串序列化。
     */
    @Autowired
    private StringRedisTemplate stringRedisTemplate;

    /** 承运商登录（含 IP 限流与账号失败锁定） */
    @PostMapping("/login")
    public AjaxResult login(HttpServletRequest request, @RequestBody CarrierLoginBody loginBody)
    {
        // 1. IP 维度限流：同一 IP 每分钟最多 20 次登录尝试（先于任何账号查询，防止撞库消耗 DB）
        if (isIpOverLimit(request))
        {
            return AjaxResult.error("操作过于频繁，请稍后再试");
        }

        String account = loginBody == null ? null : loginBody.resolveAccount();
        String password = loginBody == null ? null : loginBody.getPassword();
        if (StringUtils.isEmpty(account) || StringUtils.isEmpty(password))
        {
            return AjaxResult.error("账号和密码不能为空");
        }

        // 2. 账号锁定态：达到 5 次连续失败后直接拒绝，文案不透露账号是否存在
        String failKey = KEY_LOGIN_FAIL + account;
        long lockRemainSeconds = getLockRemainSeconds(failKey);
        if (lockRemainSeconds > 0)
        {
            long minutes = (lockRemainSeconds + 59L) / 60L;
            return AjaxResult.error("账号或密码错误次数过多，请 " + minutes + " 分钟后再试");
        }

        // 3. 账号不存在 / 已删除 / 密码不匹配走同一分支：同样计数、同样文案
        TmsCarrier carrier = carrierMapper.selectCarrierByLoginName(account);
        if (carrier == null || "2".equals(carrier.getDelFlag()) || StringUtils.isEmpty(carrier.getPassword())
                || !SecurityUtils.matchesPassword(password, carrier.getPassword()))
        {
            recordLoginFail(failKey);
            return AjaxResult.error(MSG_LOGIN_FAIL);
        }

        // 4. 口令正确即清零失败计数（停用提示放在校验通过之后，同样不泄露账号存在性）
        stringRedisTemplate.delete(failKey);

        if (!UserConstants.NORMAL.equals(carrier.getStatus()))
        {
            return AjaxResult.error("账号已被停用，请联系管理员");
        }

        CarrierLoginUser loginUser = new CarrierLoginUser();
        loginUser.setCarrierId(carrier.getCarrierId());
        loginUser.setCarrierName(carrier.getCarrierName());
        loginUser.setLoginName(carrier.getLoginName());
        loginUser.setContactPerson(carrier.getContactPerson());
        loginUser.setAvatar(StringUtils.isNotEmpty(carrier.getAvatar()) ? carrier.getAvatar() : carrier.getLicenseFile());
        loginUser.setLoginTime(new Date());
        String token = carrierTokenService.createToken(loginUser);

        Map<String, Object> data = new HashMap<String, Object>();
        data.put("token", token);
        data.put("carrierId", carrier.getCarrierId());
        data.put("carrierName", carrier.getCarrierName());
        data.put("loginName", carrier.getLoginName());
        data.put("contactPerson", carrier.getContactPerson());
        data.put("contactPhone", carrier.getContactPhone());
        return AjaxResult.success(data);
    }

    /**
     * IP 维度限流：窗口内自增计数，首次进入窗口时设置过期时间。
     * 若 increment 与 expire 之间发生中断导致计数键没有 TTL，这里在超限时补写一次 TTL，
     * 避免该 IP 被永久限流（自愈，不额外引入 Lua 脚本）。
     *
     * @param request 当前请求
     * @return true 表示本 IP 已超限，应直接拒绝
     */
    private boolean isIpOverLimit(HttpServletRequest request)
    {
        String ip = IpUtils.getIpAddr(request);
        if (StringUtils.isEmpty(ip))
        {
            return false;
        }
        String ipKey = KEY_LOGIN_IP + ip;
        Long count = stringRedisTemplate.opsForValue().increment(ipKey);
        if (count == null)
        {
            // Redis 不可用时不影响登录主流程，交由后续 DB 校验
            return false;
        }
        if (count == 1L)
        {
            stringRedisTemplate.expire(ipKey, IP_WINDOW_SECONDS, TimeUnit.SECONDS);
        }
        if (count > MAX_IP_ATTEMPTS)
        {
            Long ttl = stringRedisTemplate.getExpire(ipKey, TimeUnit.SECONDS);
            if (ttl != null && ttl < 0L)
            {
                stringRedisTemplate.expire(ipKey, IP_WINDOW_SECONDS, TimeUnit.SECONDS);
            }
            return true;
        }
        return false;
    }

    /**
     * 取剩余锁定秒数
     *
     * @param failKey 失败计数键
     * @return >0 表示处于锁定态（剩余秒数）；<=0 表示未锁定
     */
    private long getLockRemainSeconds(String failKey)
    {
        String failStr = stringRedisTemplate.opsForValue().get(failKey);
        if (StringUtils.isEmpty(failStr))
        {
            return 0L;
        }
        int fails;
        try
        {
            fails = Integer.parseInt(failStr.trim());
        }
        catch (NumberFormatException e)
        {
            fails = 0;
        }
        if (fails < MAX_FAIL_COUNT)
        {
            return 0L;
        }
        Long ttl = stringRedisTemplate.getExpire(failKey, TimeUnit.SECONDS);
        if (ttl == null || ttl < 0L)
        {
            // 兜底：计数已达上限但键没有 TTL（历史遗留或中断），补一个锁定窗口，避免永久锁定
            stringRedisTemplate.expire(failKey, LOCK_SECONDS, TimeUnit.SECONDS);
            return LOCK_SECONDS;
        }
        return ttl;
    }

    /**
     * 记录一次登录失败。
     * 首次失败即设置窗口 TTL，避免计数键永久存在；达到 5 次时把 TTL 重置为 600 秒（锁定 10 分钟）。
     *
     * @param failKey 失败计数键
     */
    private void recordLoginFail(String failKey)
    {
        Long count = stringRedisTemplate.opsForValue().increment(failKey);
        if (count == null)
        {
            return;
        }
        if (count == 1L || count >= MAX_FAIL_COUNT)
        {
            stringRedisTemplate.expire(failKey, LOCK_SECONDS, TimeUnit.SECONDS);
        }
    }

    /** 获取当前登录承运商信息 */
    @GetMapping("/getInfo")
    public AjaxResult getInfo(HttpServletRequest request)
    {
        CarrierLoginUser loginUser = carrierTokenService.getLoginUser(request);
        if (loginUser == null)
        {
            return AjaxResult.error(401, "登录状态已过期，请重新登录");
        }
        TmsCarrier carrier = carrierMapper.selectCarrierById(loginUser.getCarrierId());
        if (carrier == null)
        {
            return AjaxResult.error(401, "承运商不存在");
        }
        carrier.setPassword(null);
        Map<String, Object> data = new HashMap<String, Object>();
        data.put("carrier", carrier);
        data.put("roles", new String[] { "carrier" });
        data.put("permissions", new String[] { "tms:app:shipment", "tms:app:driver", "tms:app:vehicle" });
        return AjaxResult.success(data);
    }

    /** 退出登录 */
    @PostMapping("/logout")
    public AjaxResult logout(HttpServletRequest request)
    {
        String token = CarrierTokenService.getToken(request);
        if (StringUtils.isNotEmpty(token))
        {
            carrierTokenService.delLoginUser(token);
        }
        return AjaxResult.success("退出成功");
    }
}
