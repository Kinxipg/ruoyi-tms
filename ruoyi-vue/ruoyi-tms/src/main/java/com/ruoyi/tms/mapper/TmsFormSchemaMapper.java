package com.ruoyi.tms.mapper;

import java.util.Date;
import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.ruoyi.tms.domain.TmsFormSchema;

/**
 * 表单 Schema 版本 数据层
 *
 * @author ruoyi
 */
public interface TmsFormSchemaMapper
{
    /** 列表（不返回 yaml_content，避免列表接口传输整份 YAML） */
    List<TmsFormSchema> selectFormSchemaList(TmsFormSchema query);

    /** 详情（含 yaml_content） */
    TmsFormSchema selectFormSchemaById(Long schemaId);

    /** 某表单的全部版本（版本号倒序） */
    List<TmsFormSchema> selectVersionsByFormKey(@Param("formKey") String formKey);

    /** 当前最大版本号（无版本返回 null） */
    Integer selectMaxVersion(@Param("formKey") String formKey);

    int insertFormSchema(TmsFormSchema schema);

    /** 仅允许更新草稿（where 带 status='draft'），返回 0 表示已不是草稿 */
    int updateDraft(TmsFormSchema schema);

    /** 把同表单的其他 online/gray 版本降级为 offline（发布新版本时调用） */
    int offlineOthers(@Param("formKey") String formKey, @Param("keepSchemaId") Long keepSchemaId);

    /** 状态流转 */
    int updateStatus(@Param("schemaId") Long schemaId, @Param("status") String status,
            @Param("grayRatio") Integer grayRatio, @Param("onlineTime") Date onlineTime,
            @Param("updateBy") String updateBy);

    /** 软删除（online/gray 状态禁止删除，由服务层校验） */
    int deleteFormSchemaById(@Param("schemaId") Long schemaId, @Param("updateBy") String updateBy);

    /** 该表单是否已有上线/灰度版本 */
    int countLiveByFormKey(@Param("formKey") String formKey);
}
