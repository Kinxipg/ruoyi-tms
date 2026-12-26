package com.ruoyi.tms.service.impl;

import java.io.InputStream;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.core.io.ClassPathResource;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.client.HttpStatusCodeException;
import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.context.request.ServletRequestAttributes;
import com.ruoyi.common.core.domain.entity.SysRole;
import com.ruoyi.common.core.domain.model.LoginUser;
import com.ruoyi.tms.service.SchemaRollbackGuard;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestTemplate;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.SecurityUtils;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.common.utils.uuid.IdUtils;
import com.ruoyi.tms.exception.TmsRateLimitException;
import com.ruoyi.tms.mapper.TmsAssistantLookupMapper;
import com.ruoyi.tms.service.ITmsAssistantService;

/**
 * AI 填报助手薄网关实现
 *
 * 职责边界（红线）：只做鉴权后的限流、幂等、参数长度校验、请求透传、异常降级与脱敏日志。
 * 识别与校验逻辑全部在 Python 侧车，本类不含任何大模型调用或字段判定逻辑。
 *
 * @author ruoyi
 */
@Service
public class TmsAssistantServiceImpl implements ITmsAssistantService
{
    private static final Logger log = LoggerFactory.getLogger(TmsAssistantServiceImpl.class);

    /** 侧车接口前缀 */
    private static final String API_FILL = "/api/v1/assistant/fill";
    private static final String API_BATCH = "/api/v1/assistant/batch";
    private static final String API_SCHEMAS = "/api/v1/assistant/schemas";
    private static final String API_SCHEMA_REFRESH = "/internal/schema/refresh";
    private static final String API_CHAT = "/api/v1/assistant/chat";
    private static final String API_CHAT_RESUME = "/api/v1/assistant/chat/%s/resume";
    private static final String API_CHAT_SESSION = "/api/v1/assistant/chat/%s";
    private static final String API_OCR = "/api/v1/assistant/ocr";
    private static final String API_ATTACHMENT = "/api/v1/assistant/attachment";
    private static final String API_METRICS = "/api/v1/assistant/metrics/summary";
    private static final String API_AGENT_INVOKE = "/api/v1/assistant/agent/invoke";
    private static final String API_AGENT_TOOLS = "/api/v1/assistant/agent/tools";

    /** 业务数据源 -> 需要的列表权限点（保证数据源检索与手工打开下拉/列表权限完全一致） */
    private static final Map<String, String> PROVIDER_PERMISSIONS = new LinkedHashMap<String, String>();
    static
    {
        PROVIDER_PERMISSIONS.put("carrier", "tms:carrier:list");
        PROVIDER_PERMISSIONS.put("vehicle", "tms:vehicle:list");
        PROVIDER_PERMISSIONS.put("driver", "tms:driver:list");
        PROVIDER_PERMISSIONS.put("order", "tms:order:list");
        PROVIDER_PERMISSIONS.put("shipment", "tms:shipment:list");
        PROVIDER_PERMISSIONS.put("user", "system:user:list");
    }

    private static final String KEY_RATE_LIMIT = "tms:assistant:rl:";
    private static final String KEY_IDEMPOTENT = "tms:assistant:idem:";

    /** FR13 数据源检索白名单：与 Python 侧车 lookup.PROVIDERS 一一对应，未知 provider 直接拒绝 */
    private static final Set<String> LOOKUP_PROVIDERS = new HashSet<String>(
            Arrays.asList("carrier", "vehicle", "driver", "order", "shipment", "dept", "post", "user", "dict",
                    "region:province", "region:city", "region:district"));

    @Autowired
    private StringRedisTemplate stringRedisTemplate;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private TmsAssistantLookupMapper assistantLookupMapper;

    @Value("${assistant.enabled:true}")
    private boolean enabled;

    @Value("${assistant.base-url:http://127.0.0.1:8000}")
    private String baseUrl;

    @Value("${assistant.internal-key:dev-internal-key}")
    private String internalKey;

    @Value("${assistant.timeout-ms:8000}")
    private int timeoutMs;

    @Value("${assistant.rate-limit-per-minute:10}")
    private int rateLimitPerMinute;

    @Value("${assistant.idempotent-ttl-seconds:300}")
    private int idempotentTtlSeconds;

    @Value("${assistant.max-text-length:500}")
    private int maxTextLength;

    @Value("${assistant.session-rate-limit-per-minute:20}")
    private int sessionRateLimitPerMinute;

    @Autowired
    private Environment environment;

    @Autowired
    private JdbcTemplate jdbcTemplate;

    @Autowired
    private SchemaRollbackGuard schemaRollbackGuard;

    private volatile List<Map<String, Object>> regionTreeCache;

    private RestTemplate restTemplate;

    private synchronized RestTemplate getRestTemplate()
    {
        if (restTemplate == null)
        {
            SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
            factory.setConnectTimeout(2000);
            factory.setReadTimeout(timeoutMs);
            restTemplate = new RestTemplate(factory);
        }
        return restTemplate;
    }

    @Override
    public Map<String, Object> fill(Map<String, Object> param)
    {
        return fill(param, SecurityUtils.getUsername());
    }

    @Override
    @SuppressWarnings("unchecked")
    public Map<String, Object> fill(Map<String, Object> param, String userKey)
    {
        long start = System.currentTimeMillis();
        String userName = StringUtils.isEmpty(userKey) ? "anonymous" : userKey;

        String text = param == null ? null : StringUtils.trim((String) param.get("text"));
        if (StringUtils.isEmpty(text))
        {
            throw new ServiceException("请输入要填报的内容");
        }
        if (text.length() > maxTextLength)
        {
            throw new ServiceException("输入内容不能超过 " + maxTextLength + " 个字符");
        }

        // 频率限制：每用户每分钟 N 次
        checkRateLimit(userName);

        // 幂等：同一 requestId 在 TTL 内直接返回首次结果（以纯 JSON 字符串存储，避免序列化类型标记污染响应）
        String requestId = (String) param.get("requestId");
        String idemKey = StringUtils.isNotEmpty(requestId) ? KEY_IDEMPOTENT + userName + ":" + requestId : null;
        if (idemKey != null)
        {
            String cached = stringRedisTemplate.opsForValue().get(idemKey);
            if (StringUtils.isNotEmpty(cached))
            {
                try
                {
                    log.info("AI 填报命中幂等缓存, user={}, requestId={}", userName, requestId);
                    return objectMapper.readValue(cached, Map.class);
                }
                catch (Exception e)
                {
                    log.warn("AI 填报幂等缓存解析失败, user={}, requestId={}", userName, requestId);
                }
            }
        }

        String traceId = StringUtils.isNotEmpty((String) param.get("traceId")) ? (String) param.get("traceId")
                : IdUtils.fastSimpleUUID();

        Map<String, Object> result;
        if (!isEnabled())
        {
            result = degraded(param, "智能识别服务未开启，请手工录入", start);
        }
        else
        {
            try
            {
                Map<String, Object> body = new LinkedHashMap<>(param);
                body.put("text", text);
                body.remove("traceId");
                // 阶段二 v2 P0：formKey 优先于旧字段 formType（侧车也会按同样优先级兜底）
                if (StringUtils.isEmpty((String) body.get("formKey")) && StringUtils.isNotEmpty((String) body.get("formType")))
                {
                    body.put("formKey", body.get("formType"));
                }
                Integer schemaVersion = toInt(body.get("schemaVersion"));

                HttpHeaders headers = new HttpHeaders();
                headers.setContentType(MediaType.APPLICATION_JSON);
                headers.set("X-Assistant-Key", internalKey);
                headers.set("X-User", userName);
                headers.set("X-Trace-Id", traceId);
                applyUserContextHeaders(headers, userName, traceId);
                if (schemaVersion != null && schemaVersion > 0)
                {
                    // 版本 pin 同时走请求体与请求头：体给侧车逻辑用，头便于链路排查
                    headers.set("X-Schema-Version", String.valueOf(schemaVersion));
                }

                String url = baseUrl + API_FILL;
                String resp = getRestTemplate().postForObject(url, new HttpEntity<>(objectMapper.writeValueAsString(body), headers),
                        String.class);
                result = parseSidecarResponse(resp, param, start);
            }
            catch (Exception e)
            {
                // 降级红线：侧车不可用/超时/返回非法，都必须让表单原功能完好可用
                log.warn("AI 填报侧车调用失败, user={}, traceId={}, cost={}ms, err={}", userName, traceId,
                        System.currentTimeMillis() - start, e.getClass().getSimpleName());
                result = degraded(param, "智能识别服务暂不可用，请手工录入", start);
            }
        }

        String effectiveFormKey = StringUtils.isNotEmpty((String) param.get("formKey")) ? (String) param.get("formKey")
                : (result.get("formKey") == null ? null : String.valueOf(result.get("formKey")));
        recordAuditSafely(userName, effectiveFormKey, null, result, System.currentTimeMillis() - start, traceId);
        recordSchemaOutcomeSafely(effectiveFormKey, result.get("schemaVersion"),
                Boolean.TRUE.equals(result.get("degraded")));

        if (idemKey != null && Boolean.FALSE.equals(result.get("degraded")))
        {
            try
            {
                stringRedisTemplate.opsForValue().set(idemKey, objectMapper.writeValueAsString(result),
                        idempotentTtlSeconds, TimeUnit.SECONDS);
            }
            catch (Exception e)
            {
                log.warn("AI 填报幂等缓存写入失败, user={}, requestId={}", userName, requestId);
            }
        }

        // 脱敏日志：只记录字段名与结论，不记录任何字段值或用户原文
        log.info("AI 填报完成, user={}, traceId={}, form={}, schemaVersion={}, engine={}, fields={}, skipped={}, rejected={}, degraded={}, cost={}ms",
                userName, traceId, result.get("formKey"), result.get("schemaVersion"), result.get("engine"),
                fieldNames(result.get("fields")),
                sizeOf(result.get("skipped")), sizeOf(result.get("rejected")), result.get("degraded"),
                System.currentTimeMillis() - start);
        return result;
    }

    @Override
    public Map<String, Object> batch(Map<String, Object> param, String userKey)
    {
        String userName = StringUtils.isEmpty(userKey) ? "anonymous" : userKey;
        String text = param == null ? null : StringUtils.trim((String) param.get("text"));
        if (StringUtils.isEmpty(text))
        {
            throw new ServiceException("请输入要填报的内容");
        }
        if (text.length() > maxTextLength)
        {
            throw new ServiceException("输入内容不能超过 " + maxTextLength + " 个字符");
        }
        checkRateLimit(userName);

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("text", text);
        putIfNotEmpty(body, "formKey", param.get("formKey"));
        putIfNotEmpty(body, "formType", param.get("formType"));
        if (param.get("currentValues") != null)
        {
            body.put("currentValues", param.get("currentValues"));
        }
        if (param.get("schemaVersion") != null)
        {
            body.put("schemaVersion", param.get("schemaVersion"));
        }
        return chatRequest(API_BATCH, body, userName, "批量填报暂不可用，请手工录入");
    }

    @Override
    public Object schemas()
    {
        return proxyGet(API_SCHEMAS);
    }

    @Override
    public Object schema(String formKey)
    {
        return schema(formKey, 0);
    }

    @Override
    public Object schema(String formKey, int version)
    {
        return schema(formKey, version, null);
    }

    @Override
    public Object schema(String formKey, int version, String userKey)
    {
        if (StringUtils.isEmpty(formKey) || !formKey.matches("[a-zA-Z0-9_-]{1,32}"))
        {
            throw new ServiceException("表单标识不合法");
        }
        String path = version > 0 ? (API_SCHEMAS + "/" + formKey + "?version=" + version) : (API_SCHEMAS + "/" + formKey);
        return proxyGet(path, userKey);
    }

    @Override
    public Object refreshSchemas()
    {
        if (!isEnabled())
        {
            throw new ServiceException("智能识别服务未开启");
        }
        try
        {
            HttpHeaders headers = new HttpHeaders();
            headers.set("X-Assistant-Key", internalKey);
            HttpEntity<String> entity = new HttpEntity<>(headers);
            String resp = getRestTemplate().exchange(baseUrl + API_SCHEMA_REFRESH, HttpMethod.POST, entity, String.class).getBody();
            log.info("已通知侧车刷新表单 Schema 缓存");
            return resp;
        }
        catch (Exception e)
        {
            throw new ServiceException("侧车 Schema 刷新失败：" + e.getClass().getSimpleName());
        }
    }

    @Override
    public Map<String, Object> chat(Map<String, Object> param, String userKey)
    {
        String userName = StringUtils.isEmpty(userKey) ? "anonymous" : userKey;
        String text = param == null ? null : StringUtils.trim((String) param.get("text"));
        if (StringUtils.isEmpty(text))
        {
            throw new ServiceException("请输入要填报的内容");
        }
        if (text.length() > maxTextLength)
        {
            throw new ServiceException("输入内容不能超过 " + maxTextLength + " 个字符");
        }
        checkRateLimit(userName);
        checkSessionRateLimit(userName, param == null ? null : strObj(param.get("sessionId")));

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("text", text);
        putIfNotEmpty(body, "formKey", param.get("formKey"));
        putIfNotEmpty(body, "sessionId", param.get("sessionId"));
        if (param.get("currentValues") != null)
        {
            body.put("currentValues", param.get("currentValues"));
        }
        if (param.get("schemaVersion") != null)
        {
            body.put("schemaVersion", param.get("schemaVersion"));
        }
        return chatRequest(API_CHAT, body, userName, "多轮填报暂不可用，请手工录入");
    }

    @Override
    public Map<String, Object> resume(String sessionId, Map<String, Object> param, String userKey)
    {
        if (StringUtils.isEmpty(sessionId) || !sessionId.matches("[A-Za-z0-9_-]{1,64}"))
        {
            throw new ServiceException("会话标识不合法");
        }
        String userName = StringUtils.isEmpty(userKey) ? "anonymous" : userKey;
        checkRateLimit(userName);
        checkSessionRateLimit(userName, sessionId);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("answer", param == null ? new LinkedHashMap<String, Object>() : param.get("answer"));
        return chatRequest(String.format(API_CHAT_RESUME, sessionId), body, userName, "会话已失效，请重新发起填报");
    }

    @Override
    public Map<String, Object> chatSnapshot(String sessionId, String userKey)
    {
        String sid = normalizeSessionId(sessionId);
        return sessionRequest(sid, HttpMethod.GET, "会话不存在或已超时，请重新发起", userKey);
    }

    @Override
    public Map<String, Object> endChat(String sessionId, String userKey)
    {
        String sid = normalizeSessionId(sessionId);
        return sessionRequest(sid, HttpMethod.DELETE, "会话不存在或已超时，请重新发起", userKey);
    }

    @Override
    @SuppressWarnings("unchecked")
    public Map<String, Object> ocr(byte[] content, String filename, String contentType, String formKey,
            String sessionId, String userKey)
    {
        return ocr(content, filename, contentType, formKey, sessionId, userKey, null);
    }

    @Override
    @SuppressWarnings("unchecked")
    public Map<String, Object> ocr(byte[] content, String filename, String contentType, String formKey,
            String sessionId, String userKey, String field)
    {
        if (content == null || content.length == 0)
        {
            throw new ServiceException("请选择要识别的证件照片");
        }
        if (content.length > 5 * 1024 * 1024)
        {
            throw new ServiceException("图片过大（最多 5MB）");
        }
        String name = StringUtils.isEmpty(filename) ? "upload.jpg" : filename;
        String lower = name.toLowerCase();
        if (!(lower.endsWith(".jpg") || lower.endsWith(".jpeg") || lower.endsWith(".png")
                || lower.endsWith(".webp")))
        {
            throw new ServiceException("只支持 jpg / png / webp 图片");
        }
        String userName = StringUtils.isEmpty(userKey) ? "anonymous" : userKey;
        String key = StringUtils.isEmpty(formKey) ? "driver" : formKey;
        if (!key.matches("[a-zA-Z0-9_-]{1,32}"))
        {
            throw new ServiceException("表单标识不合法");
        }
        checkRateLimit(userName);

        long start = System.currentTimeMillis();
        String traceId = IdUtils.fastSimpleUUID();
        try
        {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.MULTIPART_FORM_DATA);
            applyUserContextHeaders(headers, userName, traceId);
            final String partName = name;
            ByteArrayResource resource = new ByteArrayResource(content)
            {
                @Override
                public String getFilename()
                {
                    return partName;
                }
            };
            LinkedMultiValueMap<String, Object> parts = new LinkedMultiValueMap<>();
            parts.add("file", resource);
            String sid = sessionId == null ? "" : sessionId.trim();
            if (StringUtils.isNotEmpty(sid) && !sid.matches("s-[0-9a-f]{6,32}"))
            {
                throw new ServiceException("会话标识不合法");
            }
            String url = baseUrl + API_OCR + "?formKey=" + key
                    + (StringUtils.isEmpty(sid) ? "" : "&sessionId=" + sid);
            if (StringUtils.isNotEmpty(field) && field.trim().matches("[a-zA-Z0-9_]{1,64}"))
            {
                url += "&field=" + URLEncoder.encode(field.trim(), StandardCharsets.UTF_8.name());
            }
            String resp = getRestTemplate().postForObject(url, new HttpEntity<>(parts, headers), String.class);
            Map<String, Object> map = objectMapper.readValue(resp, Map.class);
            Object data = map.get("data");
            Map<String, Object> result = data instanceof Map ? (Map<String, Object>) data : map;
            // 脱敏日志：只记字段名与数量，不记任何证件号
            log.info("拍照识别完成, user={}, traceId={}, form={}, fields={}, cost={}ms", userName, traceId, key,
                    fieldNames(result.get("fields")), System.currentTimeMillis() - start);
            recordAuditSafely(userName, key, sid, result, System.currentTimeMillis() - start, traceId);
            return result;
        }
        catch (HttpStatusCodeException e)
        {
            throw new ServiceException(extractSidecarDetail(e, "拍照识别失败，请重新拍摄"), e.getStatusCode().value());
        }
        catch (Exception e)
        {
            log.warn("拍照识别侧车调用失败, user={}, traceId={}, form={}, cost={}ms, err={}", userName, traceId, key,
                    System.currentTimeMillis() - start, e.getClass().getSimpleName());
            throw new ServiceException("拍照识别暂不可用，请手工录入");
        }
    }

    @Override
    public Map<String, Object> attachment(Map<String, Object> param, String userKey)
    {
        String userName = StringUtils.isEmpty(userKey) ? "anonymous" : userKey;
        checkRateLimit(userName);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("formKey", param == null ? null : param.get("formKey"));
        body.put("url", param == null ? null : param.get("url"));
        putIfNotEmpty(body, "field", param == null ? null : param.get("field"));
        return chatRequest(API_ATTACHMENT, body, userName, "附件回填暂不可用，请手工上传");
    }

    @Override
    public Object metrics(int days)
    {
        int window = days <= 0 ? 7 : Math.min(days, 90);
        return proxyGet(API_METRICS + "?days=" + window);
    }

    @Override
    public Map<String, Object> datasource(String provider, String keyword, Integer limit, String parentValue,
            String scope)
    {
        return datasource(provider, keyword, limit, parentValue, scope, currentLoginUser());
    }

    @Override
    public Map<String, Object> datasource(String provider, String keyword, Integer limit, String parentValue,
            String scope, LoginUser loginUser)
    {
        String p = provider == null ? "" : provider.trim();
        if (!LOOKUP_PROVIDERS.contains(p))
        {
            throw new ServiceException("未知的数据源：" + p);
        }
        if ("dict".equals(p))
        {
            if (StringUtils.isEmpty(scope) || !scope.trim().matches("[a-zA-Z0-9_]{1,64}"))
            {
                throw new ServiceException("字典类型 dictType 不合法");
            }
            scope = scope.trim();
        }
        if (p.startsWith("region:"))
        {
            return regionSearch(p, keyword, limit, parentValue);
        }
        String requiredPerm = PROVIDER_PERMISSIONS.get(p);
        if (requiredPerm != null && !hasPermi(loginUser, requiredPerm))
        {
            throw new ServiceException("当前账号无该数据源查看权限（需 " + requiredPerm + "），请手工选择", 403);
        }
        int size = limit == null ? 8 : Math.max(1, Math.min(limit.intValue(), 20));
        String kw = keyword == null ? "" : keyword.trim();
        List<Map<String, Object>> rows = assistantLookupMapper.lookup(p, escapeLookupLike(kw), size, parentValue, scope);
        List<Map<String, Object>> options = new ArrayList<Map<String, Object>>();
        if (rows != null)
        {
            for (Map<String, Object> row : rows)
            {
                Object value = lookupValue(row, "value");
                Object rawLabel = lookupValue(row, "label");
                String label = rawLabel == null ? "" : String.valueOf(rawLabel).trim();
                if (label.isEmpty())
                {
                    continue;
                }
                List<String> suffix = new ArrayList<String>();
                for (String extraKey : new String[] {"extra1", "extra2"})
                {
                    Object extraValue = lookupValue(row, extraKey);
                    if (extraValue == null)
                    {
                        continue;
                    }
                    String text = String.valueOf(extraValue).trim();
                    if (text.isEmpty() || "0".equals(text))
                    {
                        continue;
                    }
                    if ("driver".equals(p) && "extra1".equals(extraKey))
                    {
                        text = maskPhone(text);
                    }
                    suffix.add(text);
                }
                Map<String, Object> option = new LinkedHashMap<String, Object>();
                option.put("value", value);
                option.put("label", suffix.isEmpty() ? label : label + "（" + String.join(" · ", suffix) + "）");
                Map<String, Object> extraMap = new LinkedHashMap<String, Object>();
                Object ex1 = lookupValue(row, "extra1");
                Object ex2 = lookupValue(row, "extra2");
                if (ex1 != null) extraMap.put("code", ex1);
                if (ex2 != null) extraMap.put("contact", ex2);
                if (!suffix.isEmpty()) extraMap.put("detail", suffix);
                if (!extraMap.isEmpty())
                {
                    option.put("extra", extraMap);
                }
                options.add(option);
            }
        }
        Map<String, Object> result = new LinkedHashMap<String, Object>();
        result.put("provider", p);
        result.put("options", options);
        return result;
    }

    /** LIKE 通配符转义：用户输入的 % _ \ 当普通字符，避免把整表拖出来 */
    private static String escapeLookupLike(String keyword)
    {
        String text = keyword == null ? "" : keyword;
        text = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_");
        return text;
    }

    private static String maskPhone(String text)
    {
        if (text.length() < 7)
        {
            return text;
        }
        return text.substring(0, 3) + "****" + text.substring(text.length() - 4);
    }

    @SuppressWarnings("unchecked")
    private static Object lookupValue(Map<String, Object> row, String key)
    {
        if (row == null)
        {
            return null;
        }
        Object direct = row.get(key);
        if (direct != null)
        {
            return direct;
        }
        for (Map.Entry<String, Object> entry : ((Map<String, Object>) row).entrySet())
        {
            if (entry.getKey() != null && entry.getKey().equalsIgnoreCase(key))
            {
                return entry.getValue();
            }
        }
        return null;
    }

    /**
     * 多轮会话转发：/chat 与 /resume 的出参是 ChatReply（无 data 信封），这里做一次兼容解包
     */
    @SuppressWarnings("unchecked")
    private Map<String, Object> chatRequest(String path, Map<String, Object> body, String userName, String failMessage)
    {
        long start = System.currentTimeMillis();
        String traceId = IdUtils.fastSimpleUUID();
        try
        {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);
            headers.set("X-Assistant-Key", internalKey);
            headers.set("X-User", userName);
            headers.set("X-Trace-Id", traceId);
            applyUserContextHeaders(headers, userName, traceId);
            String resp = getRestTemplate().postForObject(baseUrl + path,
                    new HttpEntity<>(objectMapper.writeValueAsString(body), headers), String.class);
            Map<String, Object> map = objectMapper.readValue(resp, Map.class);
            Object data = map.get("data");
            Map<String, Object> result = data instanceof Map ? (Map<String, Object>) data : map;
            log.info("多轮填报完成, user={}, traceId={}, path={}, status={}, cost={}ms", userName, traceId, path,
                    result.get("status"), System.currentTimeMillis() - start);
            Object fkObj = body.get("formKey") != null ? body.get("formKey") : result.get("formKey");
            recordAuditSafely(userName, fkObj == null ? null : String.valueOf(fkObj),
                    strObj(body.get("sessionId")), result, System.currentTimeMillis() - start, traceId);
            boolean isDegraded = Boolean.TRUE.equals(result.get("degraded"));
            Object ver = result.get("schemaVersion") != null ? result.get("schemaVersion") : body.get("schemaVersion");
            recordSchemaOutcomeSafely(fkObj == null ? null : String.valueOf(fkObj), ver, isDegraded);
            return result;
        }
        catch (HttpStatusCodeException e)
        {
            int status = e.getStatusCode().value();
            log.warn("多轮填报侧车返回错误, user={}, path={}, status={}, cost={}ms", userName, path, status,
                    System.currentTimeMillis() - start);
            if (status >= 500)
            {
                Object fk = body.get("formKey");
                recordSchemaOutcomeSafely(fk == null ? null : String.valueOf(fk), body.get("schemaVersion"), true);
            }
            // 保留侧车 404「会话已过期，已开启新会话，请重新描述」/ 409「会话过长，请新开会话」等真实文案与 code
            throw new ServiceException(extractSidecarDetail(e, failMessage), status);
        }
        catch (Exception e)
        {
            log.warn("多轮填报侧车调用失败, user={}, traceId={}, path={}, cost={}ms, err={}", userName, traceId, path,
                    System.currentTimeMillis() - start, e.getClass().getSimpleName());
            throw new ServiceException(failMessage);
        }
    }

    private String normalizeSessionId(String sessionId)
    {
        if (StringUtils.isEmpty(sessionId) || !sessionId.matches("s-[0-9a-f]{6,32}"))
        {
            throw new ServiceException("会话标识不合法");
        }
        return sessionId;
    }

    /**
     * 会话快照 / 结束：GET、DELETE 都返回 {code,msg,data} 信封，直接取 data。
     */
    @SuppressWarnings("unchecked")
    private Map<String, Object> sessionRequest(String sessionId, HttpMethod method, String failMessage, String userName)
    {
        try
        {
            HttpHeaders headers = new HttpHeaders();
            headers.set("X-Assistant-Key", internalKey);
            applyUserContextHeaders(headers, userName, IdUtils.fastSimpleUUID());
            String resp = getRestTemplate().exchange(baseUrl + String.format(API_CHAT_SESSION, sessionId),
                    method, new HttpEntity<>(headers), String.class).getBody();
            Map<String, Object> map = objectMapper.readValue(resp, Map.class);
            Object data = map.get("data");
            if (data instanceof Map)
            {
                return (Map<String, Object>) data;
            }
            throw new ServiceException(failMessage);
        }
        catch (ServiceException e)
        {
            throw e;
        }
        catch (HttpStatusCodeException e)
        {
            throw new ServiceException(extractSidecarDetail(e, failMessage), e.getStatusCode().value());
        }
        catch (Exception e)
        {
            log.warn("会话接口侧车调用失败, path={}, err={}",
                    String.format(API_CHAT_SESSION, sessionId), e.getClass().getSimpleName());
            throw new ServiceException(failMessage);
        }
    }

    private void putIfNotEmpty(Map<String, Object> body, String key, Object value)
    {
        if (value instanceof String ? StringUtils.isNotEmpty((String) value) : value != null)
        {
            body.put(key, value);
        }
    }

    @SuppressWarnings("unchecked")
    private Object proxyGet(String path)
    {
        return proxyGet(path, null);
    }

    /**
     * 只读代理：Schema 不属于敏感数据，失败直接抛业务异常交由前端提示
     *
     * @param userKey 灰度分流用的用户标识；为空时侧车按线上版本解析
     */
    @SuppressWarnings("unchecked")
    private Object proxyGet(String path, String userKey)
    {
        if (!isEnabled())
        {
            throw new ServiceException("智能识别服务未开启");
        }
        try
        {
            HttpHeaders headers = new HttpHeaders();
            applyUserContextHeaders(headers, StringUtils.isEmpty(userKey) ? "" : userKey, IdUtils.fastSimpleUUID());
            if (StringUtils.isNotEmpty(userKey))
            {
                headers.set("X-User", userKey);
            }
            String resp = getRestTemplate().exchange(baseUrl + path, HttpMethod.GET, new HttpEntity<>(headers), String.class)
                    .getBody();
            Map<String, Object> map = objectMapper.readValue(resp, Map.class);
            Object data = map.get("data");
            return data == null ? map : data;
        }
        catch (Exception e)
        {
            log.warn("AI 填报 Schema 代理失败, path={}, err={}", path, e.getClass().getSimpleName());
            throw new ServiceException("智能识别服务暂不可用，请手工录入");
        }
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> parseSidecarResponse(String resp, Map<String, Object> param, long start)
    {
        if (StringUtils.isEmpty(resp))
        {
            return degraded(param, "智能识别服务返回为空，请手工录入", start);
        }
        try
        {
            Map<String, Object> map = objectMapper.readValue(resp, Map.class);
            Object code = map.get("code");
            Object data = map.get("data");
            if (data instanceof Map && (code == null || Integer.valueOf(200).equals(code) || "200".equals(String.valueOf(code))))
            {
                Map<String, Object> result = new LinkedHashMap<>((Map<String, Object>) data);
                result.put("degraded", Boolean.TRUE.equals(result.get("degraded")));
                if (StringUtils.isEmpty((String) result.get("formKey")) && param.get("formKey") != null)
                {
                    result.put("formKey", param.get("formKey"));
                }
                // schema 版本对账：侧车没给就回填请求里的 pin，前端与排障都用得到
                if (result.get("schemaVersion") == null && param.get("schemaVersion") != null)
                {
                    result.put("schemaVersion", param.get("schemaVersion"));
                }
                return result;
            }
            String msg = map.get("msg") == null ? "智能识别服务返回异常，请手工录入" : String.valueOf(map.get("msg"));
            return degraded(param, msg, start);
        }
        catch (Exception e)
        {
            log.warn("AI 填报侧车返回解析失败, err={}", e.getClass().getSimpleName());
            return degraded(param, "智能识别服务返回格式异常，请手工录入", start);
        }
    }

    /**
     * 降级返回：结构完整（空结果 + degraded 标记），前端只需提示并保留手工录入
     */
    private Map<String, Object> degraded(Map<String, Object> param, String message, long start)
    {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("formKey", param == null ? null : param.get("formKey"));
        data.put("formType", param == null ? null : param.get("formType"));
        Integer schemaVersion = param == null ? null : toInt(param.get("schemaVersion"));
        data.put("schemaVersion", schemaVersion == null ? Integer.valueOf(0) : schemaVersion);
        data.put("schemaSource", "gateway-degraded");
        data.put("fields", new LinkedHashMap<String, Object>());
        data.put("skipped", new ArrayList<Object>());
        data.put("rejected", new ArrayList<Object>());
        data.put("lowConfidence", new ArrayList<Object>());
        data.put("ambiguousFields", new ArrayList<Object>());
        data.put("missing", new ArrayList<Object>());
        data.put("confidence", new LinkedHashMap<String, Object>());
        data.put("ambiguous", false);
        data.put("candidates", new ArrayList<Object>());
        data.put("engine", "gateway-degraded");
        data.put("elapsedMs", (int) (System.currentTimeMillis() - start));
        data.put("degraded", true);
        data.put("message", "识别失败，请手工录入");
        data.put("detailMessage", message);
        return data;
    }

    /**
     * 固定窗口限流：以首次请求为起点计 60 秒，窗口内超过阈值直接 429。
     * 不用「自然分钟」切桶，避免整分钟边界让演示中的第 11 次请求"恰好放行"。
     */
    private void checkRateLimit(String userName)
    {
        if (rateLimitPerMinute <= 0)
        {
            return;
        }
        String key = KEY_RATE_LIMIT + userName;
        // P1-10：SET NX EX 原子"占坑 + 设 TTL"，不再依赖 increment 之后再 expire（进程中断会把 key 留成永久黑名单）。
        Boolean first = stringRedisTemplate.opsForValue().setIfAbsent(key, "1", 60, TimeUnit.SECONDS);
        Long count;
        if (Boolean.TRUE.equals(first))
        {
            count = 1L;
        }
        else
        {
            count = stringRedisTemplate.opsForValue().increment(key);
            // 兜底：历史遗留的无 TTL key（或 TTL 意外丢失）补一次过期时间，避免用户被永久限流
            Long ttl = stringRedisTemplate.getExpire(key, TimeUnit.SECONDS);
            if (ttl == null || ttl < 0)
            {
                stringRedisTemplate.expire(key, 60, TimeUnit.SECONDS);
            }
        }
        if (count != null && count > rateLimitPerMinute)
        {
            Long ttl = stringRedisTemplate.getExpire(key, TimeUnit.SECONDS);
            int retryAfter = ttl == null || ttl <= 0 ? 60 : ttl.intValue();
            throw new TmsRateLimitException("识别过于频繁，请稍后再试（每分钟最多 " + rateLimitPerMinute + " 次）", retryAfter);
        }
    }

    private String fieldNames(Object fields)
    {
        if (fields instanceof Map)
        {
            Map<?, ?> map = (Map<?, ?>) fields;
            List<String> names = new ArrayList<>();
            for (Object key : map.keySet())
            {
                names.add(String.valueOf(key));
            }
            return names.toString();
        }
        return "[]";
    }

    private Integer toInt(Object value)
    {
        if (value == null)
        {
            return null;
        }
        if (value instanceof Number)
        {
            return ((Number) value).intValue();
        }
        try
        {
            return Integer.valueOf(String.valueOf(value).trim());
        }
        catch (NumberFormatException e)
        {
            return null;
        }
    }


    @Override
    public Map<String, Object> agentInvoke(Map<String, Object> param, String userKey)
    {
        if (!isEnabled())
        {
            throw new ServiceException("智能识别服务未开启", 503);
        }
        String userName = StringUtils.isEmpty(userKey) ? "anonymous" : userKey;
        checkRateLimit(userName);
        Map<String, Object> body = new LinkedHashMap<>();
        if (param != null)
        {
            body.putAll(param);
        }
        try
        {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);
            applyUserContextHeaders(headers, userName, IdUtils.fastSimpleUUID());
            String resp = getRestTemplate().postForObject(baseUrl + API_AGENT_INVOKE,
                    new HttpEntity<>(objectMapper.writeValueAsString(body), headers), String.class);
            Map<String, Object> map = objectMapper.readValue(resp, Map.class);
            Object data = map.get("data");
            if (!(data instanceof Map))
            {
                throw new ServiceException("智能助手执行返回异常");
            }
            return (Map<String, Object>) data;
        }
        catch (HttpStatusCodeException e)
        {
            throw new ServiceException(extractSidecarDetail(e, "智能助手暂不可用"), e.getStatusCode().value());
        }
        catch (ServiceException e)
        {
            throw e;
        }
        catch (Exception e)
        {
            log.warn("Agent invoke 转发失败, user={}, err={}", userName, e.getClass().getSimpleName());
            throw new ServiceException("智能助手服务暂不可用，请稍后重试或使用表单填报助手", 503);
        }
    }

    @Override
    public Object agentTools(String userKey)
    {
        if (!isEnabled())
        {
            throw new ServiceException("智能识别服务未开启", 503);
        }
        HttpHeaders headers = new HttpHeaders();
        applyUserContextHeaders(headers, userKey, IdUtils.fastSimpleUUID());
        try
        {
            String resp = getRestTemplate().exchange(baseUrl + API_AGENT_TOOLS, HttpMethod.GET,
                    new HttpEntity<>(headers), String.class).getBody();
            Map<String, Object> map = objectMapper.readValue(resp, Map.class);
            Object data = map.get("data");
            return data == null ? map : data;
        }
        catch (Exception e)
        {
            throw new ServiceException("获取智能助手工具列表失败", 503);
        }
    }

    /** 开关兼容：tms.assistant.enabled / tms_assistant.enabled / assistant.enabled 任一显式配置优先 */
    private boolean isEnabled()
    {
        Boolean v = environment.getProperty("tms.assistant.enabled", Boolean.class);
        if (v == null) v = environment.getProperty("tms_assistant.enabled", Boolean.class);
        if (v == null) v = environment.getProperty("assistant.enabled", Boolean.class);
        return v == null ? enabled : v;
    }

    private void applyUserContextHeaders(HttpHeaders headers, String userName, String traceId)
    {
        headers.set("X-Assistant-Key", internalKey);
        if (StringUtils.isNotEmpty(userName)) headers.set("X-User", userName);
        if (StringUtils.isNotEmpty(traceId))
        {
            headers.set("X-Trace-Id", traceId);
            headers.set("traceparent", buildTraceparent(traceId));
        }
        String token = currentAuthorizationHeader();
        if (StringUtils.isNotEmpty(token))
        {
            headers.set("X-User-Token", token);
        }
        String roles = currentRoleKeysCsv();
        if (StringUtils.isNotEmpty(roles))
        {
            headers.set("X-User-Roles", roles);
        }
    }

    private String currentAuthorizationHeader()
    {
        try
        {
            if (RequestContextHolder.getRequestAttributes() instanceof ServletRequestAttributes)
            {
                String auth = ((ServletRequestAttributes) RequestContextHolder.getRequestAttributes())
                        .getRequest().getHeader("Authorization");
                return sanitizeHeader(auth);
            }
        }
        catch (Exception ignored) { }
        return "";
    }

    private static String sanitizeHeader(String value)
    {
        if (value == null) return "";
        String clean = value.replace("\r", "").replace("\n", "").replace("\u0000", "").trim();
        return clean.length() > 4096 ? clean.substring(0, 4096) : clean;
    }

    private String currentRoleKeysCsv()
    {
        try
        {
            LoginUser loginUser = currentLoginUser();
            if (loginUser == null || loginUser.getUser() == null || loginUser.getUser().getRoles() == null)
            {
                return "";
            }
            List<String> keys = new ArrayList<>();
            for (SysRole role : loginUser.getUser().getRoles())
            {
                if (role != null && StringUtils.isNotEmpty(role.getRoleKey()) && !keys.contains(role.getRoleKey()))
                {
                    keys.add(role.getRoleKey());
                }
            }
            if (loginUser.getUser().isAdmin() && !keys.contains("admin")) keys.add("admin");
            return String.join(",", keys);
        }
        catch (Exception e)
        {
            return "";
        }
    }

    private LoginUser currentLoginUser()
    {
        try
        {
            Authentication auth = SecurityContextHolder.getContext().getAuthentication();
            if (auth != null && auth.getPrincipal() instanceof LoginUser)
            {
                return (LoginUser) auth.getPrincipal();
            }
        }
        catch (Exception ignored) { }
        return null;
    }

    private static String buildTraceparent(String traceId)
    {
        String hex = traceId == null ? "" : traceId.replace("-", "").toLowerCase().replaceAll("[^0-9a-f]", "");
        if (hex.length() != 32)
        {
            hex = com.ruoyi.common.utils.uuid.UUID.fastUUID().toString(true);
        }
        return "00-" + hex + "-" + IdUtils.fastSimpleUUID().substring(0, 16) + "-01";
    }

    private static boolean hasPermi(LoginUser user, String perm)
    {
        if (user == null || user.getUser() == null) return false;
        if (user.getUser().isAdmin() || (user.getUser().getUserId() != null && user.getUser().getUserId() == 1L))
        {
            return true;
        }
        Set<String> perms = user.getPermissions();
        if (perms == null || perms.isEmpty()) return false;
        if (perms.contains("*:*:*") || perms.contains(perm)) return true;
        String[] want = perm.split(":");
        for (String owned : perms)
        {
            String[] parts = owned.split(":");
            if (parts.length != want.length) continue;
            boolean ok = true;
            for (int i = 0; i < parts.length; i++)
            {
                if (!"*".equals(parts[i]) && !parts[i].equals(want[i])) { ok = false; break; }
            }
            if (ok) return true;
        }
        return false;
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> regionSearch(String provider, String keyword, Integer limit, String parentValue)
    {
        int level = "region:province".equals(provider) ? 0 : ("region:city".equals(provider) ? 1 : 2);
        int size = limit == null ? 8 : Math.max(1, Math.min(limit.intValue(), 50));
        String kw = keyword == null ? "" : keyword.trim();
        String parent = parentValue == null ? "" : parentValue.trim();
        List<Map<String, Object>> tree = loadRegionTree();
        List<Map<String, Object>> options = new ArrayList<>();
        for (Map<String, Object> prov : tree)
        {
            String pName = String.valueOf(prov.get("name"));
            if (level == 0)
            {
                if (regionMatch(pName, kw) && options.size() < size)
                {
                    options.add(regionOption(pName, strObj(prov.get("code")), "province", null, null));
                }
                continue;
            }
            if (level == 1 && !parent.isEmpty() && !regionParentOk(pName, strObj(prov.get("code")), parent))
            {
                continue;
            }
            List<Map<String, Object>> cities = (List<Map<String, Object>>) prov.get("children");
            if (cities == null) continue;
            for (Map<String, Object> city : cities)
            {
                String cName = String.valueOf(city.get("name"));
                if (level == 1)
                {
                    if (regionMatch(cName, kw) && options.size() < size)
                    {
                        options.add(regionOption(cName, strObj(city.get("code")), "city", pName, null));
                    }
                    continue;
                }
                if (!parent.isEmpty() && !regionParentOk(cName, strObj(city.get("code")), parent))
                {
                    continue;
                }
                List<Map<String, Object>> districts = (List<Map<String, Object>>) city.get("children");
                if (districts == null) continue;
                for (Map<String, Object> d : districts)
                {
                    String dName = String.valueOf(d.get("name"));
                    if (regionMatch(dName, kw) && options.size() < size)
                    {
                        options.add(regionOption(dName, strObj(d.get("code")), "district", pName, cName));
                    }
                    if (options.size() >= size) break;
                }
                if (options.size() >= size) break;
            }
            if (options.size() >= size) break;
        }
        Map<String, Object> result = new LinkedHashMap<String, Object>();
        result.put("provider", provider);
        result.put("options", options);
        return result;
    }

    private static Map<String, Object> regionOption(String name, String code, String level, String prov, String city)
    {
        Map<String, Object> option = new LinkedHashMap<String, Object>();
        option.put("value", name);
        option.put("label", name);
        Map<String, Object> extra = new LinkedHashMap<String, Object>();
        extra.put("code", code == null ? "" : code);
        extra.put("level", level);
        if (prov != null) extra.put("province", prov);
        if (city != null) extra.put("city", city);
        option.put("extra", extra);
        return option;
    }

    private static boolean regionMatch(String name, String kw)
    {
        if (kw == null || kw.isEmpty()) return true;
        if (name.equals(kw) || name.contains(kw)) return true;
        String strip = name.replaceAll("(省|市|区|县)$", "");
        String stripKw = kw.replaceAll("(省|市|区|县)$", "");
        return !stripKw.isEmpty() && (strip.equals(stripKw) || strip.startsWith(stripKw));
    }

    private static boolean regionParentOk(String name, String code, String parent)
    {
        return name.equals(parent) || (code != null && code.equals(parent)) || regionMatch(name, parent);
    }

    @SuppressWarnings("unchecked")
    private List<Map<String, Object>> loadRegionTree()
    {
        if (regionTreeCache != null) return regionTreeCache;
        synchronized (this)
        {
            if (regionTreeCache != null) return regionTreeCache;
            try (InputStream in = new ClassPathResource("region/pca.json").getInputStream())
            {
                regionTreeCache = objectMapper.readValue(in, new TypeReference<List<Map<String, Object>>>() { });
            }
            catch (Exception e)
            {
                throw new ServiceException("行政区划数据加载失败，请稍后重试");
            }
        }
        return regionTreeCache;
    }

    private void checkSessionRateLimit(String userName, String sessionId)
    {
        if (StringUtils.isEmpty(sessionId) || sessionRateLimitPerMinute <= 0) return;
        String sid = sessionId.trim();
        if (!sid.matches("s-[0-9a-f]{6,32}")) return;
        String key = "tms:assistant:rls:" + userName + ":" + sid;
        try
        {
            Boolean first = stringRedisTemplate.opsForValue().setIfAbsent(key, "1", 60, TimeUnit.SECONDS);
            long count = Boolean.TRUE.equals(first) ? 1L : stringRedisTemplate.opsForValue().increment(key).longValue();
            if (count > sessionRateLimitPerMinute)
            {
                throw new TmsRateLimitException("当前会话请求过于频繁，请稍后再试", 30);
            }
        }
        catch (TmsRateLimitException e)
        {
            throw e;
        }
        catch (Exception ignored)
        {
            // Redis 抖动不阻断已有用户级限流保护的请求
        }
    }

    private void recordAuditSafely(String userName, String formKey, String sessionId, Map<String, Object> result,
            long latencyMs, String traceId)
    {
        try
        {
            String fk = StringUtils.isEmpty(formKey) ? "" : formKey.replaceAll("[^a-zA-Z0-9_-]", "");
            if (fk.isEmpty()) return;
            Object fieldsObj = result.get("fields");
            List<String> names = new ArrayList<>();
            if (fieldsObj instanceof Map)
            {
                for (Object k : ((Map<?, ?>) fieldsObj).keySet())
                {
                    String kn = String.valueOf(k).replaceAll("[^a-zA-Z0-9_]", "");
                    if (kn.length() <= 32) names.add(kn);
                }
            }
            long tokens = result.get("tokenCount") instanceof Number ? ((Number) result.get("tokenCount")).longValue() : 0L;
            boolean degraded = Boolean.TRUE.equals(result.get("degraded"));
            String conclusion = degraded ? "degraded" : ("done".equals(String.valueOf(result.get("status"))) ? "done"
                    : (result.get("status") != null ? String.valueOf(result.get("status")) : "partial"));
            int schemaVersion = result.get("schemaVersion") instanceof Number ? ((Number) result.get("schemaVersion")).intValue() : 0;
            String model = strObj(result.get("engine"));
            if (model == null) model = "";
            if (model.length() > 64) model = model.substring(0, 64);
            if (conclusion.length() > 32) conclusion = conclusion.substring(0, 32);
            String namesJoined = String.join(",", names);
            if (namesJoined.length() > 1000) namesJoined = namesJoined.substring(0, 1000);
            String safeTrace = traceId == null ? "" : traceId.substring(0, Math.min(traceId.length(), 64));
            String safeSid = sessionId == null ? "" : sessionId.substring(0, Math.min(sessionId.length(), 64));
            String safeUser = userName == null ? "" : userName.substring(0, Math.min(userName.length(), 64));
            jdbcTemplate.update(
                    "INSERT INTO tms_assistant_audit_session (trace_id, session_id, user_name, form_key, "
                            + "field_names, conclusion, latency_ms, token_count, model_name, degraded, schema_version, create_time) "
                            + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NOW())",
                    safeTrace, safeSid, safeUser, fk.length() > 32 ? fk.substring(0, 32) : fk, namesJoined,
                    conclusion, (int) latencyMs, tokens, model, degraded ? "1" : "0", schemaVersion);
        }
        catch (Exception e)
        {
            log.warn("填报审计落表跳过: {}", e.getClass().getSimpleName());
        }
    }

    private void recordSchemaOutcomeSafely(String formKey, Object version, boolean error)
    {
        try
        {
            if (formKey != null && version != null)
            {
                schemaRollbackGuard.recordOutcome(formKey, version, error);
            }
        }
        catch (Exception ignored) { }
    }

    @SuppressWarnings("unchecked")
    private String extractSidecarDetail(HttpStatusCodeException e, String fallback)
    {
        try
        {
            String body = e.getResponseBodyAsString(StandardCharsets.UTF_8);
            if (StringUtils.isNotEmpty(body))
            {
                Map<String, Object> map = objectMapper.readValue(body, Map.class);
                Object detail = map.get("detail") != null ? map.get("detail") : map.get("msg");
                if (detail != null && StringUtils.isNotEmpty(String.valueOf(detail)))
                {
                    return String.valueOf(detail);
                }
            }
        }
        catch (Exception ignored) { }
        return fallback;
    }

    private static String strObj(Object o)
    {
        return o == null ? null : String.valueOf(o);
    }

    private int sizeOf(Object list)
    {
        return list instanceof List ? ((List<?>) list).size() : 0;
    }
}
