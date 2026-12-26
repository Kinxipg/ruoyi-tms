package com.ruoyi.tms.mapper;

import java.util.List;
import java.util.Map;
import org.apache.ibatis.annotations.Param;

/**
 * 动态表单业务记录数据层（通用 Schema 驱动运行时存储）
 */
public interface TmsDynamicFormRecordMapper
{
    List<Map<String, Object>> selectRecordList(@Param("formKey") String formKey,
            @Param("keyword") String keyword, @Param("status") String status);

    Map<String, Object> selectRecordById(@Param("recordId") Long recordId);

    int insertRecord(Map<String, Object> record);

    int updateRecord(@Param("recordId") Long recordId, @Param("recordJson") String recordJson,
            @Param("schemaVersion") Integer schemaVersion, @Param("status") String status,
            @Param("updateBy") String updateBy);

    int deleteRecord(@Param("recordId") Long recordId, @Param("updateBy") String updateBy);
}
