package com.ruoyi.tms.domain;

import java.util.Date;
import com.fasterxml.jackson.annotation.JsonFormat;
import com.ruoyi.common.annotation.Excel;
import com.ruoyi.common.core.domain.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 表单 Schema 版本对象 tms_form_schema
 *
 * 阶段二 v2 P0：把「表单字段定义」从 Python 代码搬到数据库，
 * 新增表单 = 管理端新增版本 + 发布，不需要改代码、不需要重启侧车。
 *
 * 状态机：draft(草稿) → gray(灰度)/online(线上) → offline(下线)
 *
 * @author ruoyi
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class TmsFormSchema extends BaseEntity
{
    private static final long serialVersionUID = 1L;

    /** 主键 */
    private Long schemaId;

    /** 表单标识（driver/vehicle/order/supplier…） */
    @Excel(name = "表单标识")
    private String formKey;

    /** 表单名称 */
    @Excel(name = "表单名称")
    private String formTitle;

    /** 版本号（同一 formKey 内自增） */
    @Excel(name = "版本号")
    private Integer version;

    /** 状态：draft/gray/online/offline */
    @Excel(name = "状态", readConverterExp = "draft=草稿,gray=灰度,online=线上,offline=下线")
    private String status;

    /** 灰度比例 0~100（status=gray 时生效） */
    @Excel(name = "灰度比例")
    private Integer grayRatio;

    /** YAML 正文（列表查询不返回，详情才返回） */
    private String yamlContent;

    /** 发布时间 */
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss")
    @Excel(name = "发布时间", width = 20, dateFormat = "yyyy-MM-dd HH:mm:ss")
    private Date onlineTime;

    /** 字段数量（由 YAML 统计，仅用于列表展示，不入库） */
    private Integer fieldCount;

    /** 删除标志（0 存在 2 删除）——与 mapper 的 del_flag 列对应 */
    private String delFlag;
}
