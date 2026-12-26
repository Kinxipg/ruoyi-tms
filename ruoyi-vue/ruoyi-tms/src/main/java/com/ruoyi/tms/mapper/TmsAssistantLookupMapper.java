package com.ruoyi.tms.mapper;

import java.util.List;
import java.util.Map;
import org.apache.ibatis.annotations.Param;

/**
 * AI 填报助手：数据源字段检索白名单查询（FR13 数据源 / FR16 字典）。
 *
 * 与 Python 侧车 lookup.PROVIDERS 的白名单一一对应：SQL 全部写在 TmsAssistantLookupMapper.xml，
 * 表名/列名均为代码常量，keyword 走 #{} 参数绑定（调用方已转义 LIKE 通配符）。
 * 侧车不直连数据库，一律经本接口取数（红线 10：只走 Java 网关白名单端点）。
 */
public interface TmsAssistantLookupMapper
{
    List<Map<String, Object>> lookup(@Param("provider") String provider, @Param("keyword") String keyword,
            @Param("limit") int limit, @Param("parentValue") Object parentValue, @Param("scope") String scope);
}
