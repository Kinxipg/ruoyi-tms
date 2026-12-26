package com.ruoyi.framework.config;

import java.util.ArrayList;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import javax.annotation.PostConstruct;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

/**
 * 默认密钥/口令体检（安全加固 SEC-07 / SEC-08，对应审计 P0-02）
 *
 * <p>仓库里 JWT 密钥、数据库口令、助手内部密钥、Druid 控制台口令都带"能用就行"的默认值，
 * 演示环境方便，但一旦整包拷到生产就是四个后门。这里在启动时把"仍在用默认值"这件事
 * 变成一条看得见的日志，而不是躺在文档第 N 页的提醒。</p>
 *
 * <p>行为：默认只打印 WARN 汇总（不阻断本机演示）；设置 {@code TMS_SECURITY_STRICT=true}
 * （或 {@code --tms.security.strict=true}）后改为拒绝启动并给出可复制的修复命令。</p>
 *
 * <p>用 {@code @PostConstruct} 而不是 ApplicationRunner：前者在容器刷新阶段执行，
 * Tomcat 端口还没绑定，严格模式失败时不会出现"先起来再关掉"的空窗期。</p>
 *
 * @author ruoyi
 */
@Component
public class InsecureDefaultsChecker
{
    private static final Logger log = LoggerFactory.getLogger(InsecureDefaultsChecker.class);

    /** 仓库默认值——改动仓库默认值时请同步这里 */
    private static final String DEFAULT_JWT_SECRET = "7f3c1d9a5b8e42f6c0a1d4e8b2f5c9a37e6d0b4f8a2c5e9d1b7f3a6c0e8d4b2f";
    private static final String DEFAULT_DB_PASSWORD = "123456";
    private static final String DEFAULT_ASSISTANT_KEY = "dev-internal-key";
    private static final String DEFAULT_DRUID_PASSWORD = "Tms@Druid#2026";

    private final Environment env;

    public InsecureDefaultsChecker(Environment env)
    {
        this.env = env;
    }

    @PostConstruct
    public void check()
    {
        List<String> findings = new ArrayList<>();

        check(findings, "JWT 签名密钥", firstNonEmpty(
                env.getProperty("token.secret")), DEFAULT_JWT_SECRET, "TMS_JWT_SECRET");
        check(findings, "数据库口令", firstNonEmpty(
                env.getProperty("spring.datasource.druid.master.password"),
                env.getProperty("spring.datasource.password")), DEFAULT_DB_PASSWORD, "TMS_DB_PASSWORD");
        check(findings, "AI 助手内部密钥", firstNonEmpty(
                env.getProperty("assistant.internal-key")), DEFAULT_ASSISTANT_KEY, "ASSISTANT_INTERNAL_KEY");
        check(findings, "Druid 控制台口令", firstNonEmpty(
                env.getProperty("spring.datasource.druid.statViewServlet.login-password"),
                env.getProperty("spring.datasource.druid.statviewservlet.login-password")),
                DEFAULT_DRUID_PASSWORD, "DRUID_PASSWORD");

        if (findings.isEmpty())
        {
            return;
        }

        boolean strict = Boolean.parseBoolean(String.valueOf(env.getProperty("tms.security.strict", "false")));
        StringBuilder sb = new StringBuilder();
        sb.append("检测到 ").append(findings.size()).append(" 项仍在使用仓库默认凭据：\n");
        for (String f : findings)
        {
            sb.append("  - ").append(f).append('\n');
        }
        sb.append("  本机演示可以忽略；对外部署前必须用环境变量注入（启动命令前 export，或 docker -e）。\n");
        sb.append("  只想确认能否通过体检：TMS_SECURITY_STRICT=true 再启动一次。");

        if (strict)
        {
            // 抛异常会让 Spring Boot 启动失败并回滚上下文——严格模式下这是预期行为
            throw new IllegalStateException("[安全体检] " + sb);
        }
        log.warn("[安全体检] {}", sb);
    }

    private void check(List<String> findings, String label, String actual, String expectedDefault, String envName)
    {
        if (actual == null || actual.trim().isEmpty())
        {
            findings.add(label + "：未配置（将落到框架默认）→ 应设置 " + envName);
            return;
        }
        if (expectedDefault.equals(actual.trim()))
        {
            findings.add(label + "：仍为仓库默认值 → 应设置 " + envName);
        }
    }

    private String firstNonEmpty(String... values)
    {
        for (String v : values)
        {
            if (v != null && !v.trim().isEmpty())
            {
                return v;
            }
        }
        return null;
    }
}
