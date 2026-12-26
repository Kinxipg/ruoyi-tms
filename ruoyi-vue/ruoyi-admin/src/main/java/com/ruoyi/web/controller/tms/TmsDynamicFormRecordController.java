package com.ruoyi.web.controller.tms;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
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
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ruoyi.common.core.controller.BaseController;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.common.core.page.TableDataInfo;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.SecurityUtils;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.tms.domain.TmsFormSchema;
import com.ruoyi.tms.mapper.TmsDynamicFormRecordMapper;
import com.ruoyi.tms.mapper.TmsFormSchemaMapper;
import com.ruoyi.tms.util.SchemaYamlUtils;

/**
 * 动态表单运行时记录接口：新增任意表单 Schema 并发布后，无需再写 Java CRUD 代码即可录入/查询/详情。
 */
@RestController
@RequestMapping("/tms/dynamic-form")
public class TmsDynamicFormRecordController extends BaseController
{
    @Autowired
    private TmsDynamicFormRecordMapper dynamicFormMapper;

    @Autowired
    private TmsFormSchemaMapper formSchemaMapper;

    @Autowired
    private ObjectMapper objectMapper;

    @PreAuthorize("@ss.hasPermi('tms:dynamic:query') or @ss.hasPermi('tms:schema:list')")
    @GetMapping("/list/{formKey}")
    public TableDataInfo list(@PathVariable("formKey") String formKey,
            @RequestParam(value = "keyword", required = false) String keyword,
            @RequestParam(value = "status", required = false) String status)
    {
        checkFormKey(formKey);
        startPage();
        List<Map<String, Object>> raw = dynamicFormMapper.selectRecordList(formKey, keyword, status);
        long total = new com.github.pagehelper.PageInfo<>(raw).getTotal();
        List<Map<String, Object>> rows = new ArrayList<>();
        if (raw != null)
        {
            for (Map<String, Object> row : raw)
            {
                rows.add(flattenRow(row));
            }
        }
        TableDataInfo info = getDataTable(rows);
        info.setTotal(total);
        return info;
    }

    @PreAuthorize("@ss.hasPermi('tms:dynamic:query') or @ss.hasPermi('tms:schema:list')")
    @GetMapping("/{recordId}")
    public AjaxResult getInfo(@PathVariable("recordId") Long recordId)
    {
        Map<String, Object> row = dynamicFormMapper.selectRecordById(recordId);
        if (row == null)
        {
            throw new ServiceException("记录不存在或已删除");
        }
        return AjaxResult.success(flattenRow(row));
    }

    @PreAuthorize("@ss.hasPermi('tms:dynamic:add')")
    @PostMapping
    public AjaxResult add(@RequestBody Map<String, Object> body)
    {
        String formKey = body == null ? null : String.valueOf(body.get("formKey"));
        checkFormKey(formKey);
        @SuppressWarnings("unchecked")
        Map<String, Object> values = body.get("values") instanceof Map
                ? (Map<String, Object>) body.get("values") : new LinkedHashMap<String, Object>();
        TmsFormSchema online = findOnline(formKey);
        if (online == null)
        {
            throw new ServiceException("该表单暂无已发布上线的 Schema 版本");
        }
        Map<String, Object> runtimeSchema = SchemaYamlUtils.parseRuntimeSchema(getYamlContent(online), online.getVersion());
        SchemaYamlUtils.validateRuntimeValues(values, runtimeSchema);
        String recordJson = writeJson(values);
        Map<String, Object> rec = new LinkedHashMap<>();
        rec.put("formKey", formKey);
        rec.put("schemaVersion", online.getVersion());
        rec.put("recordJson", recordJson);
        rec.put("status", body.get("status") == null ? "0" : String.valueOf(body.get("status")));
        rec.put("createBy", SecurityUtils.getUsername());
        dynamicFormMapper.insertRecord(rec);
        AjaxResult result = AjaxResult.success("新增成功");
        result.put("recordId", rec.get("recordId"));
        return result;
    }

    @PreAuthorize("@ss.hasPermi('tms:dynamic:edit')")
    @PutMapping("/{recordId}")
    public AjaxResult edit(@PathVariable("recordId") Long recordId, @RequestBody Map<String, Object> body)
    {
        Map<String, Object> exist = dynamicFormMapper.selectRecordById(recordId);
        if (exist == null)
        {
            throw new ServiceException("记录不存在或已删除");
        }
        String formKey = String.valueOf(exist.get("formKey"));
        @SuppressWarnings("unchecked")
        Map<String, Object> values = body.get("values") instanceof Map
                ? (Map<String, Object>) body.get("values") : new LinkedHashMap<String, Object>();
        TmsFormSchema online = findOnline(formKey);
        int version = online != null ? online.getVersion() : ((Number) exist.get("schemaVersion")).intValue();
        if (online != null)
        {
            SchemaYamlUtils.validateRuntimeValues(values,
                    SchemaYamlUtils.parseRuntimeSchema(getYamlContent(online), version));
        }
        String status = body.get("status") == null ? String.valueOf(exist.get("status")) : String.valueOf(body.get("status"));
        dynamicFormMapper.updateRecord(recordId, writeJson(values), version, status, SecurityUtils.getUsername());
        return AjaxResult.success("修改成功");
    }

    @PreAuthorize("@ss.hasPermi('tms:dynamic:remove')")
    @DeleteMapping("/{recordIds}")
    public AjaxResult remove(@PathVariable("recordIds") Long[] recordIds)
    {
        if (recordIds != null)
        {
            for (Long id : recordIds)
            {
                dynamicFormMapper.deleteRecord(id, SecurityUtils.getUsername());
            }
        }
        return AjaxResult.success("删除成功");
    }

    private String getYamlContent(TmsFormSchema schema)
    {
        if (schema.getYamlContent() != null && !schema.getYamlContent().isEmpty())
        {
            return schema.getYamlContent();
        }
        TmsFormSchema full = formSchemaMapper.selectFormSchemaById(schema.getSchemaId());
        return full != null ? full.getYamlContent() : schema.getYamlContent();
    }

    private TmsFormSchema findOnline(String formKey)
    {
        TmsFormSchema query = new TmsFormSchema();
        query.setFormKey(formKey);
        query.setStatus("online");
        List<TmsFormSchema> list = formSchemaMapper.selectFormSchemaList(query);
        for (TmsFormSchema item : list)
        {
            if (formKey.equals(item.getFormKey()) && "online".equals(item.getStatus()))
            {
                return item;
            }
        }
        return null;
    }

    private void checkFormKey(String formKey)
    {
        if (!SchemaYamlUtils.isValidFormKey(formKey))
        {
            throw new ServiceException("表单标识不合法");
        }
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> flattenRow(Map<String, Object> row)
    {
        Map<String, Object> out = new LinkedHashMap<>();
        Object json = row.get("recordJson");
        if (json != null)
        {
            try
            {
                Map<String, Object> parsed = objectMapper.readValue(String.valueOf(json), new TypeReference<Map<String, Object>>() { });
                out.putAll(parsed);
            }
            catch (Exception ignored) { }
        }
        // 元数据键放最后，避免用户表单字段名覆盖记录主键
        out.put("recordId", row.get("recordId"));
        out.put("formKey", row.get("formKey"));
        out.put("schemaVersion", row.get("schemaVersion"));
        out.put("status", row.get("status"));
        out.put("createBy", row.get("createBy"));
        out.put("createTime", row.get("createTime"));
        out.put("updateBy", row.get("updateBy"));
        out.put("updateTime", row.get("updateTime"));
        return out;
    }

    private String writeJson(Map<String, Object> values)
    {
        try
        {
            String json = objectMapper.writeValueAsString(values == null ? new LinkedHashMap<>() : values);
            if (json.length() > 200000)
            {
                throw new ServiceException("表单内容过大");
            }
            return json;
        }
        catch (ServiceException e)
        {
            throw e;
        }
        catch (Exception e)
        {
            throw new ServiceException("表单内容序列化失败");
        }
    }
}
