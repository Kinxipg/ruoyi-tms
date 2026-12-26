package com.ruoyi.web.controller.tms;

import java.util.List;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import com.ruoyi.common.annotation.Log;
import com.ruoyi.common.core.controller.BaseController;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.common.core.page.TableDataInfo;
import com.ruoyi.common.enums.BusinessType;
import com.ruoyi.common.utils.SecurityUtils;
import com.ruoyi.tms.domain.TmsFormSchema;
import com.ruoyi.tms.service.ITmsFormSchemaService;
import com.ruoyi.tms.util.SchemaYamlUtils;

/**
 * 表单 Schema 版本管理（阶段二 v2 P0）
 *
 * 定位：新表单接入的「零代码」入口——新增一份 YAML 版本 → 发布/灰度 → 侧车自动生效，
 * 全程不改 Python 代码、不重启侧车。
 *
 * 权限点：tms:schema:list/query/add/edit/remove/publish
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/form-schema")
public class TmsFormSchemaController extends BaseController
{
    @Autowired
    private ITmsFormSchemaService formSchemaService;

    @Autowired
    private com.ruoyi.tms.service.SchemaRollbackGuard schemaRollbackGuard;

    /** 当前线上 Schema（运行时 JSON，供 DynamicForm 零代码渲染，只需 tms:schema:list） */
    @PreAuthorize("@ss.hasPermi('tms:schema:list')")
    @GetMapping("/online/{formKey}")
    public AjaxResult onlineRuntime(@PathVariable("formKey") String formKey)
    {
        TmsFormSchema query = new TmsFormSchema();
        query.setFormKey(formKey);
        query.setStatus("online");
        List<TmsFormSchema> list = formSchemaService.selectFormSchemaList(query);
        for (TmsFormSchema item : list)
        {
            if (formKey.equals(item.getFormKey()) && "online".equals(item.getStatus()))
            {
                return AjaxResult.success(SchemaYamlUtils.parseRuntimeSchema(getYaml(item), item.getVersion()));
            }
        }
        throw new com.ruoyi.common.exception.ServiceException("该表单暂无已发布上线的 Schema 版本");
    }

    /** 指定版本运行时 JSON（草稿/灰度预览 pin 用，不保存记录） */
    @PreAuthorize("@ss.hasPermi('tms:schema:query')")
    @GetMapping("/runtime-preview/{schemaId}")
    public AjaxResult previewRuntime(@PathVariable("schemaId") Long schemaId)
    {
        TmsFormSchema item = formSchemaService.selectFormSchemaById(schemaId);
        if (item == null)
        {
            throw new com.ruoyi.common.exception.ServiceException("Schema 版本不存在");
        }
        return AjaxResult.success(SchemaYamlUtils.parseRuntimeSchema(getYaml(item), item.getVersion()));
    }

    private String getYaml(TmsFormSchema item)
    {
        if (item.getYamlContent() != null && !item.getYamlContent().isEmpty())
        {
            return item.getYamlContent();
        }
        TmsFormSchema full = formSchemaService.selectFormSchemaById(item.getSchemaId());
        return full != null ? full.getYamlContent() : item.getYamlContent();
    }

    /** 版本列表 */
    @PreAuthorize("@ss.hasPermi('tms:schema:list')")
    @GetMapping("/list")
    public TableDataInfo list(TmsFormSchema query)
    {
        startPage();
        List<TmsFormSchema> list = formSchemaService.selectFormSchemaList(query);
        return getDataTable(list);
    }

    /** 某表单的全部版本（时间轴/版本对比用） */
    @PreAuthorize("@ss.hasPermi('tms:schema:query')")
    @GetMapping("/versions/{formKey}")
    public AjaxResult versions(@PathVariable("formKey") String formKey)
    {
        return AjaxResult.success(formSchemaService.selectVersions(formKey));
    }

    /** 版本详情（含 YAML 正文） */
    @PreAuthorize("@ss.hasPermi('tms:schema:query')")
    @GetMapping("/{schemaId}")
    public AjaxResult getInfo(@PathVariable("schemaId") Long schemaId)
    {
        return AjaxResult.success(formSchemaService.selectFormSchemaById(schemaId));
    }

    /** 新建草稿（版本号自增） */
    @PreAuthorize("@ss.hasPermi('tms:schema:add')")
    @Log(title = "表单Schema", businessType = BusinessType.INSERT)
    @PostMapping
    public AjaxResult add(@RequestBody TmsFormSchema schema)
    {
        return toAjax(formSchemaService.createDraft(schema, SecurityUtils.getUsername()));
    }

    /** 修改草稿（已发布版本只读） */
    @PreAuthorize("@ss.hasPermi('tms:schema:edit')")
    @Log(title = "表单Schema", businessType = BusinessType.UPDATE)
    @PutMapping
    public AjaxResult edit(@RequestBody TmsFormSchema schema)
    {
        return toAjax(formSchemaService.updateDraft(schema, SecurityUtils.getUsername()));
    }

    /** 发布为线上版本（同表单旧版本自动下线） */
    @PreAuthorize("@ss.hasPermi('tms:schema:publish')")
    @Log(title = "表单Schema", businessType = BusinessType.UPDATE)
    @PostMapping("/publish/{schemaId}")
    public AjaxResult publish(@PathVariable("schemaId") Long schemaId)
    {
        return toAjax(formSchemaService.publish(schemaId, SecurityUtils.getUsername()));
    }

    /** 灰度发布（按 userId 稳定分流到该版本） */
    @PreAuthorize("@ss.hasPermi('tms:schema:publish')")
    @Log(title = "表单Schema", businessType = BusinessType.UPDATE)
    @PostMapping("/gray/{schemaId}")
    public AjaxResult gray(@PathVariable("schemaId") Long schemaId,
            @RequestParam(value = "grayRatio", required = false, defaultValue = "10") Integer grayRatio)
    {
        return toAjax(formSchemaService.gray(schemaId, grayRatio, SecurityUtils.getUsername()));
    }

    /** 下线 */
    @PreAuthorize("@ss.hasPermi('tms:schema:publish')")
    @Log(title = "表单Schema", businessType = BusinessType.UPDATE)
    @PostMapping("/offline/{schemaId}")
    public AjaxResult offline(@PathVariable("schemaId") Long schemaId)
    {
        return toAjax(formSchemaService.offline(schemaId, SecurityUtils.getUsername()));
    }

    /** 删除（线上/灰度版本需先下线） */
    @PreAuthorize("@ss.hasPermi('tms:schema:remove')")
    @Log(title = "表单Schema", businessType = BusinessType.DELETE)
    @DeleteMapping("/{schemaId}")
    public AjaxResult remove(@PathVariable("schemaId") Long schemaId)
    {
        return toAjax(formSchemaService.delete(schemaId, SecurityUtils.getUsername()));
    }

    /** 手动回滚：targetSchemaId 不传则回滚到上一线上版本 */
    @PreAuthorize("@ss.hasPermi('tms:schema:rollback') or @ss.hasPermi('tms:schema:publish')")
    @Log(title = "表单Schema回滚", businessType = BusinessType.UPDATE)
    @PostMapping("/rollback/{formKey}")
    public AjaxResult rollback(@PathVariable("formKey") String formKey,
            @RequestParam(value = "targetSchemaId", required = false) Long targetSchemaId,
            @RequestParam(value = "reason", required = false, defaultValue = "人工回滚") String reason)
    {
        int toVersion = formSchemaService.rollback(formKey, targetSchemaId, reason, SecurityUtils.getUsername());
        AjaxResult result = AjaxResult.success("已回滚到版本 v" + toVersion);
        result.put("version", toVersion);
        return result;
    }

    /** 回滚审计记录 */
    @PreAuthorize("@ss.hasPermi('tms:schema:query')")
    @GetMapping("/rollback-logs")
    public AjaxResult rollbackLogs(@RequestParam(value = "formKey", required = false) String formKey)
    {
        return AjaxResult.success(schemaRollbackGuard.rollbackLogs(formKey));
    }
}
