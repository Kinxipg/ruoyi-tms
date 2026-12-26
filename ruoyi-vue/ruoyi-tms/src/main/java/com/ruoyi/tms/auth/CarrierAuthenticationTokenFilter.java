package com.ruoyi.tms.auth;

import java.io.IOException;
import java.util.Collections;
import javax.servlet.FilterChain;
import javax.servlet.ServletException;
import javax.servlet.http.HttpServletRequest;
import javax.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.authentication.WebAuthenticationDetailsSource;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import com.ruoyi.tms.domain.app.CarrierLoginUser;

/**
 * 承运商端认证过滤器
 *
 * 只对 /tms/app/** 生效（登录接口本身除外），命中后向 SecurityContext 写入
 * principal = CarrierLoginUser、authority = ROLE_CARRIER 的已认证令牌。
 * 未携带/携带无效 token 时不写上下文，交由 Security 的 anyRequest().authenticated() 拦截返回 401。
 *
 * @author ruoyi
 */
@Component("carrierAuthenticationTokenFilter")
public class CarrierAuthenticationTokenFilter extends OncePerRequestFilter
{
    /** 承运商端接口前缀 */
    public static final String CARRIER_API_PREFIX = "/tms/app/";

    /** 免登录接口 */
    private static final String[] WHITE_LIST = { "/tms/app/login" };

    @Autowired
    private CarrierTokenService carrierTokenService;

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException
    {
        String uri = request.getRequestURI();
        String contextPath = request.getContextPath() == null ? "" : request.getContextPath();
        if (contextPath.length() > 0 && uri.startsWith(contextPath))
        {
            uri = uri.substring(contextPath.length());
        }

        if (uri.startsWith(CARRIER_API_PREFIX) && !isWhiteList(uri)
                && SecurityContextHolder.getContext().getAuthentication() == null)
        {
            CarrierLoginUser loginUser = carrierTokenService.getLoginUser(request);
            if (loginUser != null)
            {
                UsernamePasswordAuthenticationToken authentication = new UsernamePasswordAuthenticationToken(loginUser,
                        null, Collections.singletonList(new SimpleGrantedAuthority("ROLE_CARRIER")));
                authentication.setDetails(new WebAuthenticationDetailsSource().buildDetails(request));
                SecurityContextHolder.getContext().setAuthentication(authentication);
                // 供后续日志/切面取用
                request.setAttribute("tms.carrierId", loginUser.getCarrierId());
            }
        }
        chain.doFilter(request, response);
    }

    private boolean isWhiteList(String uri)
    {
        for (String white : WHITE_LIST)
        {
            if (uri.startsWith(white))
            {
                return true;
            }
        }
        return false;
    }
}
