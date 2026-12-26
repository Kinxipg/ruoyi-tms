package com.ruoyi.tms.controller;

import javax.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.tms.auth.CarrierTokenService;
import com.ruoyi.tms.domain.app.CarrierLoginUser;

/**
 * 承运商端 App 控制器父类
 *
 * 统一 /tms/app/** 的鉴权边界：任何业务方法都必须先取登录态，
 * 取不到（无令牌、令牌过期、令牌被反向失效、超过绝对会话上限）一律抛
 * ServiceException(401)，由全局异常处理器返回 code=401，避免逐个方法
 * 漏写判空导致的 NPE 500（P1-13）。
 *
 * 注意：这里刻意不继承 BaseController —— 各 App 控制器自己保留了私有
 * toAjax(int)，若父类提供同名 public 方法会撞上可见性冲突。
 *
 * @author ruoyi
 */
public abstract class TmsAppBaseController
{
    @Autowired
    protected CarrierTokenService carrierTokenService;

    /**
     * 取当前登录承运商，未登录/已失效时抛 401
     *
     * @param request 当前请求
     * @return 承运商登录态（非 null）
     */
    protected CarrierLoginUser requireLogin(HttpServletRequest request)
    {
        CarrierLoginUser loginUser = carrierTokenService.getLoginUser(request);
        if (loginUser == null)
        {
            throw new ServiceException("登录状态已过期，请重新登录", 401);
        }
        return loginUser;
    }
}
