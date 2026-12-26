package com.ruoyi.framework.web.filter;

import java.io.IOException;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;
import javax.servlet.FilterChain;
import javax.servlet.ServletException;
import javax.servlet.http.HttpServletRequest;
import javax.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import com.ruoyi.common.constant.Constants;
import com.ruoyi.common.utils.StringUtils;

/**
 * 上传目录（/profile/**）的访问收敛过滤器。
 *
 * <p>背景：若依默认把 {@code /profile/**} 映射成本地文件系统目录且**完全匿名可读**，
 * 于是"回单照片、磅单照片"这类业务附件只要知道地址就能被任何人下载。
 * 但这些图片是前端 {@code <img src="...">} 直接引用的，没法带 Authorization 头，
 * 因此不能简单加登录校验（加了就整站图片全裂）。</p>
 *
 * <p>折中做法（既保图片能显示、又收掉明显风险）：</p>
 * <ol>
 *   <li>只允许 <b>GET/HEAD</b>；</li>
 *   <li>只允许 {@code upload/} 与 {@code avatar/} 两个子目录（其它路径一律 404）；</li>
 *   <li>只允许<b>白名单扩展名</b>（图片与 pdf）——即使有人把 html/zip 传进上传目录，
 *       也无法通过该 URL 当网页执行或下载；</li>
 *   <li>路径里出现 {@code ..} 直接拒绝；</li>
 *   <li>所有响应补 {@code X-Content-Type-Options: nosniff}，防止浏览器按内容猜类型。</li>
 * </ol>
 *
 * <p>注意：{@code /common/download/resource} 走的是"读磁盘后写响应"，不受本过滤器影响，
 * 因此导出 Excel 等需要登录的下载完全正常。</p>
 *
 * <p>如需彻底关闭（例如排查问题），配置 {@code profile.strict-access: false}。</p>
 *
 * @author ruoyi-tms
 */
@Component
public class ProfileResourceFilter extends OncePerRequestFilter
{
    private static final Logger log = LoggerFactory.getLogger(ProfileResourceFilter.class);

    /** 允许对外直出的子目录（相对 /profile/） */
    private static final Set<String> ALLOWED_DIRS = new HashSet<>(Arrays.asList("upload/", "avatar/"));

    /** 允许对外直出的扩展名：只有图片与 pdf，杜绝 html/zip 等可执行或可下载内容经此路径外泄 */
    private static final Set<String> ALLOWED_EXT = new HashSet<>(Arrays.asList(
            "bmp", "gif", "jpg", "jpeg", "png", "webp", "pdf"));

    @Value("${profile.strict-access:true}")
    private boolean strictAccess;

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException
    {
        String uri = request.getRequestURI();
        if (!strictAccess || uri == null || !uri.startsWith(Constants.RESOURCE_PREFIX + "/"))
        {
            chain.doFilter(request, response);
            return;
        }

        String method = request.getMethod();
        if (!"GET".equalsIgnoreCase(method) && !"HEAD".equalsIgnoreCase(method))
        {
            response.setStatus(HttpServletResponse.SC_METHOD_NOT_ALLOWED);
            return;
        }

        String path = uri.substring(Constants.RESOURCE_PREFIX.length() + 1);
        // 去掉查询串可能带来的干扰（getRequestURI 不含查询串，这里防御性处理）
        int q = path.indexOf('?');
        if (q >= 0)
        {
            path = path.substring(0, q);
        }

        if (path.contains("..") || path.contains("\\"))
        {
            reject(response, uri, "路径非法");
            return;
        }

        boolean allowedDir = false;
        for (String dir : ALLOWED_DIRS)
        {
            if (path.startsWith(dir))
            {
                allowedDir = true;
                break;
            }
        }
        if (!allowedDir)
        {
            reject(response, uri, "非上传目录");
            return;
        }

        String ext = StringUtils.substringAfterLast(path, ".");
        if (StringUtils.isEmpty(ext) || !ALLOWED_EXT.contains(ext.toLowerCase()))
        {
            reject(response, uri, "扩展名不允许");
            return;
        }

        response.setHeader("X-Content-Type-Options", "nosniff");
        response.setHeader("Content-Disposition", "inline");
        chain.doFilter(request, response);
    }

    private void reject(HttpServletResponse response, String uri, String reason) throws IOException
    {
        // 统一回 404：不告诉探测者"这个文件存在但被拦了"
        log.debug("拒绝访问上传目录资源: {} ({})", uri, reason);
        response.sendError(HttpServletResponse.SC_NOT_FOUND);
    }
}
