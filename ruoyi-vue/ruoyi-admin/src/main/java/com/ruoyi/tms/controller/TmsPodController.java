package com.ruoyi.tms.controller;

import java.util.List;
import javax.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import com.ruoyi.common.annotation.Log;
import com.ruoyi.common.core.controller.BaseController;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.common.core.page.TableDataInfo;
import com.ruoyi.common.enums.BusinessType;
import com.ruoyi.common.utils.poi.ExcelUtil;
import com.ruoyi.tms.domain.TmsPodRecord;
import com.ruoyi.tms.service.ITmsPodService;

/**
 * 磅单审核（回单审核）
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/pod")
public class TmsPodController extends BaseController
{
    @Autowired
    private ITmsPodService podService;

    /** 查询回单列表 */
    @PreAuthorize("@ss.hasPermi('tms:pod:list')")
    @GetMapping("/list")
    public TableDataInfo list(TmsPodRecord tmsPodRecord)
    {
        startPage();
        List<TmsPodRecord> list = podService.selectPodList(tmsPodRecord);
        return getDataTable(list);
    }

    /** 导出回单列表 */
    @PreAuthorize("@ss.hasPermi('tms:pod:export')")
    @Log(title = "磅单审核", businessType = BusinessType.EXPORT)
    @PostMapping("/export")
    public void export(HttpServletResponse response, TmsPodRecord tmsPodRecord)
    {
        List<TmsPodRecord> list = podService.selectPodList(tmsPodRecord);
        ExcelUtil<TmsPodRecord> util = new ExcelUtil<TmsPodRecord>(TmsPodRecord.class);
        util.exportExcel(response, list, "回单数据");
    }

    /** 获取回单详细信息 */
    @PreAuthorize("@ss.hasPermi('tms:pod:query')")
    @GetMapping(value = "/{podId}")
    public AjaxResult getInfo(@PathVariable("podId") Long podId)
    {
        return success(podService.selectPodById(podId));
    }

    /** 审核回单（通过->运单已签收；驳回->必须填写审核意见） */
    @PreAuthorize("@ss.hasPermi('tms:pod:audit')")
    @Log(title = "磅单审核", businessType = BusinessType.UPDATE)
    @PostMapping("/audit")
    public AjaxResult audit(@RequestBody TmsPodRecord tmsPodRecord)
    {
        return toAjax(podService.auditPod(tmsPodRecord, getUsername()));
    }
}
