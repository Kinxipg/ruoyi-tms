package com.ruoyi.tms.util;

import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import com.ruoyi.common.core.domain.model.LoginUser;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.tms.domain.app.CarrierLoginUser;

/**
 * 承运商端登录用户上下文工具
 *
 * 承运商使用独立的 Token 体系（Redis tms_carrier_token:*），与后台 SysUser 完全隔离，
 * 因此这里只从 SecurityContext 中取 CarrierLoginUser，绝不回落到 SecurityUtils.getUserId()。
 *
 * @author ruoyi
 */
public class TmsSecurityUtils
{
    /**
     * 获取当前登录的承运商，未登录直接抛出业务异常
     */
    public static CarrierLoginUser getLoginUser()
    {
        Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication != null && authentication.getPrincipal() instanceof CarrierLoginUser)
        {
            return (CarrierLoginUser) authentication.getPrincipal();
        }
        throw new ServiceException("登录状态已过期，请重新登录");
    }

    /**
     * 获取当前登录承运商ID。
     *
     * 数据隔离红线：承运商端所有业务接口的 carrierId 只能来自这里，绝不接受客户端参数。
     */
    public static Long getCarrierId()
    {
        return getLoginUser().getCarrierId();
    }

    /**
     * 获取当前登录承运商名称
     */
    public static String getCarrierName()
    {
        return getLoginUser().getCarrierName();
    }

    /**
     * 当前操作人：后台取用户名，承运商端取登录账号，无登录态时返回 system
     */
    public static String getOperator()
    {
        Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication == null || !authentication.isAuthenticated())
        {
            return "system";
        }
        Object principal = authentication.getPrincipal();
        if (principal instanceof CarrierLoginUser)
        {
            return ((CarrierLoginUser) principal).getLoginName();
        }
        if (principal instanceof LoginUser)
        {
            String username = ((LoginUser) principal).getUsername();
            return username == null ? "system" : username;
        }
        return "system";
    }

    /**
     * 当前请求是否已携带承运商登录态
     */
    public static boolean isCarrierLogin()
    {
        Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
        return authentication != null && authentication.getPrincipal() instanceof CarrierLoginUser;
    }
}
