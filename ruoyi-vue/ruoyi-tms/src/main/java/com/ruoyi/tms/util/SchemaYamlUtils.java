package com.ruoyi.tms.util;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.yaml.snakeyaml.Yaml;
import org.yaml.snakeyaml.error.YAMLException;
import com.ruoyi.common.exception.ServiceException;

/**
 * 表单 Schema YAML 的入库前体检。
 *
 * 说明：真正的字段解析在 Python 侧车（app/services/registry.py），Java 这里只做
 * 「能在入库前发现」的硬校验，避免把坏 YAML 存进库导致线上表单解析失败：
 * 1) YAML 语法合法且顶层是对象；2) formKey 与记录一致；3) 有字段数组；
 * 4) 字段 prop 不重复；5) 字段 type 在允许集合内（侧车支持的类型）。
 *
 * @author ruoyi
 */
public final class SchemaYamlUtils
{
    /** 与侧车 ALLOWED_TYPES 对齐 */
    public static final Set<String> ALLOWED_TYPES = new HashSet<>();

    /** 单份 YAML 上限（MEDIUMTEXT 足够，但接口层先卡住异常大的输入） */
    public static final int MAX_LENGTH = 200000;

    static
    {
        ALLOWED_TYPES.add("text");
        ALLOWED_TYPES.add("phone");
        ALLOWED_TYPES.add("idcard");
        ALLOWED_TYPES.add("date");
        ALLOWED_TYPES.add("number");
        ALLOWED_TYPES.add("select");
        ALLOWED_TYPES.add("textarea");
        ALLOWED_TYPES.add("plate");
        ALLOWED_TYPES.add("datasource");
        ALLOWED_TYPES.add("dict");
        ALLOWED_TYPES.add("array");
        ALLOWED_TYPES.add("attachment");
    }

    private SchemaYamlUtils()
    {
    }

    /** 校验结果：表单名称 + 字段数 */
    public static final class Result
    {
        private final String title;
        private final int fieldCount;

        public Result(String title, int fieldCount)
        {
            this.title = title;
            this.fieldCount = fieldCount;
        }

        public String getTitle()
        {
            return title;
        }

        public int getFieldCount()
        {
            return fieldCount;
        }
    }

    /**
     * 校验 YAML 正文，通过则返回表单名称与字段数；不通过抛 ServiceException（可直接展示给用户）。
     */
    @SuppressWarnings("unchecked")
    public static Result validate(String expectedFormKey, String yamlText)
    {
        if (yamlText == null || yamlText.trim().isEmpty())
        {
            throw new ServiceException("表单定义不能为空");
        }
        if (yamlText.length() > MAX_LENGTH)
        {
            throw new ServiceException("表单定义过长（最多 " + MAX_LENGTH + " 字符）");
        }

        Object loaded;
        try
        {
            loaded = new Yaml().load(yamlText);
        }
        catch (YAMLException e)
        {
            throw new ServiceException("表单定义 YAML 语法错误：" + e.getMessage());
        }
        if (!(loaded instanceof Map))
        {
            throw new ServiceException("表单定义格式错误：顶层必须是键值对象");
        }
        Map<String, Object> root = (Map<String, Object>) loaded;

        Object formKey = root.get("formKey") == null ? root.get("form_key") : root.get("formKey");
        if (formKey == null || String.valueOf(formKey).trim().isEmpty())
        {
            throw new ServiceException("表单定义缺少 formKey");
        }
        if (expectedFormKey != null && !expectedFormKey.equals(String.valueOf(formKey).trim()))
        {
            throw new ServiceException("formKey 不一致：路径为 " + expectedFormKey + "，正文为 " + formKey);
        }

        Object fieldsObj = root.get("fields");
        if (!(fieldsObj instanceof List) || ((List<Object>) fieldsObj).isEmpty())
        {
            throw new ServiceException("表单定义缺少 fields 数组");
        }
        List<Object> fields = (List<Object>) fieldsObj;
        Set<String> props = new HashSet<>();
        List<String> dup = new ArrayList<>();
        for (Object item : fields)
        {
            if (!(item instanceof Map))
            {
                throw new ServiceException("fields 中每个元素都必须是键值对象");
            }
            Map<String, Object> field = (Map<String, Object>) item;
            Object prop = field.get("prop");
            if (prop == null || String.valueOf(prop).trim().isEmpty())
            {
                throw new ServiceException("fields 中存在缺少 prop 的字段定义");
            }
            String propName = String.valueOf(prop).trim();
            if (!props.add(propName))
            {
                dup.add(propName);
                continue;
            }
            Object type = field.get("type");
            if (type != null && !ALLOWED_TYPES.contains(String.valueOf(type).trim().toLowerCase()))
            {
                throw new ServiceException("字段 " + propName + " 的 type 不支持：" + type
                        + "（可用：" + String.join("/", ALLOWED_TYPES) + "）");
            }
            String fieldType = type == null ? "text" : String.valueOf(type).trim().toLowerCase();
            validateFieldRules(propName, fieldType, field, false);
        }
        if (!dup.isEmpty())
        {
            throw new ServiceException("字段 prop 重复：" + String.join("、", dup));
        }

        String title = root.get("title") == null ? String.valueOf(formKey).trim() : String.valueOf(root.get("title")).trim();
        return new Result(title, fields.size());
    }

    /** 只统计字段数（列表展示用，解析失败返回 0，不抛异常） */
    @SuppressWarnings("unchecked")
    public static int countFields(String yamlText)
    {
        if (yamlText == null || yamlText.trim().isEmpty())
        {
            return 0;
        }
        try
        {
            Object loaded = new Yaml().load(yamlText);
            if (loaded instanceof Map)
            {
                Object fields = ((Map<String, Object>) loaded).get("fields");
                return fields instanceof List ? ((List<Object>) fields).size() : 0;
            }
        }
        catch (Exception ignored)
        {
            // 统计用途，忽略
        }
        return 0;
    }


    /**
     * 扩展类型（datasource/dict/array/attachment）硬校验：与侧车 registry.py 保持一致，
     * 在入库/发布前拦住缺 provider、缺 dictType、缺 items 或嵌套 array 的坏草稿。
     */
    @SuppressWarnings("unchecked")
    private static void validateFieldRules(String propName, String fieldType, Map<String, Object> field, boolean isItem)
    {
        if ("datasource".equals(fieldType))
        {
            Object provider = field.get("provider");
            if (provider == null || String.valueOf(provider).trim().isEmpty())
            {
                throw new ServiceException("数据源字段 " + propName + " 必须声明 provider");
            }
        }
        if ("dict".equals(fieldType))
        {
            Object dictType = field.get("dictType") != null ? field.get("dictType")
                    : (field.get("dict_type") != null ? field.get("dict_type") : field.get("dict"));
            if (dictType == null || !String.valueOf(dictType).trim().matches("[a-zA-Z0-9_]{1,64}"))
            {
                throw new ServiceException("字典字段 " + propName + " 必须声明合法的 dictType");
            }
        }
        if ("attachment".equals(fieldType))
        {
            Object extractTo = field.get("extractTo") != null ? field.get("extractTo") : field.get("extract_to");
            if (extractTo != null && String.valueOf(extractTo).trim().isEmpty())
            {
                throw new ServiceException("附件字段 " + propName + " 的 extractTo 不能为空字符串");
            }
        }
        if ("array".equals(fieldType))
        {
            if (isItem)
            {
                throw new ServiceException("明细字段 " + propName + " 不允许再嵌套 array");
            }
            Object itemsObj = field.get("items");
            if (!(itemsObj instanceof List) || ((List<Object>) itemsObj).isEmpty())
            {
                throw new ServiceException("明细字段 " + propName + " 必须声明非空 items 子字段");
            }
            Set<String> subProps = new HashSet<>();
            for (Object subObj : (List<Object>) itemsObj)
            {
                if (!(subObj instanceof Map))
                {
                    throw new ServiceException("字段 " + propName + " 的 items 元素必须是对象");
                }
                Map<String, Object> sub = (Map<String, Object>) subObj;
                Object subProp = sub.get("prop");
                if (subProp == null || String.valueOf(subProp).trim().isEmpty())
                {
                    throw new ServiceException("字段 " + propName + " 的明细子字段缺少 prop");
                }
                String sp = String.valueOf(subProp).trim();
                if (!subProps.add(sp))
                {
                    throw new ServiceException("字段 " + propName + " 的明细子字段 prop 重复：" + sp);
                }
                String subType = sub.get("type") == null ? "text" : String.valueOf(sub.get("type")).trim().toLowerCase();
                if (!ALLOWED_TYPES.contains(subType))
                {
                    throw new ServiceException("明细子字段 " + sp + " 的 type 不支持：" + subType);
                }
                validateFieldRules(sp, subType, sub, true);
            }
        }
    }

    /** formKey 命名规范（与侧车路由、URL 路径一致） */
    public static boolean isValidFormKey(String formKey)
    {
        return formKey != null && formKey.matches("[a-zA-Z][a-zA-Z0-9_-]{0,31}");
    }

    /** 安全解析 YAML 为 Map（供运行时 Schema JSON 输出与校验使用）。 */
    @SuppressWarnings("unchecked")
    public static Map<String, Object> parseMap(String yamlText)
    {
        if (yamlText == null || yamlText.trim().isEmpty())
        {
            throw new ServiceException("表单定义不能为空");
        }
        try
        {
            Object loaded = new Yaml().load(yamlText);
            if (!(loaded instanceof Map))
            {
                throw new ServiceException("表单定义格式错误");
            }
            return (Map<String, Object>) loaded;
        }
        catch (YAMLException e)
        {
            throw new ServiceException("表单定义解析失败");
        }
    }

    /** 将 YAML 转为前端 DynamicForm 直接可用的运行时 JSON（键统一 camelCase）。 */
    @SuppressWarnings("unchecked")
    public static Map<String, Object> parseRuntimeSchema(String yamlText, Integer version)
    {
        Map<String, Object> root = parseMap(yamlText);
        Map<String, Object> out = new java.util.LinkedHashMap<String, Object>();
        Object formKey = root.get("formKey") != null ? root.get("formKey") : root.get("form_key");
        out.put("formKey", formKey);
        out.put("formTitle", root.get("title") != null ? root.get("title") : root.get("formTitle"));
        Object rp = root.get("routePath") != null ? root.get("routePath") : root.get("route_path");
        out.put("routePath", rp);
        out.put("version", version != null ? version : (root.get("version") instanceof Number ? ((Number) root.get("version")).intValue() : 1));
        Object fieldsObj = root.get("fields");
        List<Map<String, Object>> fields = new ArrayList<>();
        if (fieldsObj instanceof List)
        {
            for (Object item : (List<Object>) fieldsObj)
            {
                if (item instanceof Map)
                {
                    fields.add(normalizeField((Map<String, Object>) item));
                }
            }
        }
        out.put("fields", fields);
        return out;
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> normalizeField(Map<String, Object> src)
    {
        Map<String, Object> f = new java.util.LinkedHashMap<String, Object>();
        for (Map.Entry<String, Object> e : src.entrySet())
        {
            f.put(e.getKey(), e.getValue());
        }
        Object dt = src.get("dictType") != null ? src.get("dictType")
                : (src.get("dict_type") != null ? src.get("dict_type") : src.get("dict"));
        if (dt != null) f.put("dictType", dt);
        Object et = src.get("extractTo") != null ? src.get("extractTo") : src.get("extract_to");
        if (et != null) f.put("extractTo", et);
        f.put("fillable", !Boolean.FALSE.equals(src.get("fillable")));
        f.put("required", Boolean.TRUE.equals(src.get("required")));
        Object items = src.get("items");
        if (items instanceof List)
        {
            List<Map<String, Object>> sub = new ArrayList<>();
            for (Object it : (List<Object>) items)
            {
                if (it instanceof Map) sub.add(normalizeField((Map<String, Object>) it));
            }
            f.put("items", sub);
        }
        return f;
    }

    /** 服务端兜底校验：必填（fillable=false 自动字段除外）、手机号格式、数组非空。 */
    @SuppressWarnings("unchecked")
    public static void validateRuntimeValues(Map<String, Object> values, Map<String, Object> runtimeSchema)
    {
        Object fo = runtimeSchema.get("fields");
        if (!(fo instanceof List)) return;
        for (Object o : (List<Object>) fo)
        {
            if (!(o instanceof Map)) continue;
            Map<String, Object> f = (Map<String, Object>) o;
            if (!Boolean.TRUE.equals(f.get("fillable"))) continue;
            String prop = String.valueOf(f.get("prop"));
            String label = f.get("label") == null ? prop : String.valueOf(f.get("label"));
            Object v = values.get(prop);
            boolean blank = v == null || (v instanceof String && ((String) v).trim().isEmpty())
                    || (v instanceof List && ((List<?>) v).isEmpty());
            if (Boolean.TRUE.equals(f.get("required")) && blank)
            {
                throw new ServiceException("必填字段【" + label + "】不能为空");
            }
            if (!blank && "phone".equals(String.valueOf(f.get("type"))) && !String.valueOf(v).matches("^1[3-9]\\d{9}$"))
            {
                throw new ServiceException("字段【" + label + "】手机号格式不正确");
            }
            if (v instanceof Map)
            {
                throw new ServiceException("字段【" + label + "】格式不正确");
            }
        }
    }
}

