package com.ruoyi.tms.controller;

import java.math.BigDecimal;
import java.text.ParseException;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.List;
import javax.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestMethod;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import com.ruoyi.common.config.RuoYiConfig;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.common.utils.file.FileUploadUtils;
import com.ruoyi.common.utils.file.MimeTypeUtils;
import com.github.pagehelper.PageHelper;
import com.github.pagehelper.PageInfo;
import com.ruoyi.tms.domain.TmsPodRecord;
import com.ruoyi.tms.domain.TmsShipment;
import com.ruoyi.tms.domain.app.CarrierLoginUser;
import com.ruoyi.tms.service.ITmsPodService;
import com.ruoyi.tms.service.ITmsShipmentService;

/**
 * 承运商端 - 运单
 *
 * 数据隔离：所有接口的 carrierId 一律由登录态解析，绝不接受前端传入。
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/app/shipment")
public class TmsAppShipmentController extends TmsAppBaseController
{
    /** 回单图片大小上限：8MB */
    private static final long MAX_IMAGE_SIZE = 8L * 1024 * 1024;

    /** 图片校验失败统一文案 */
    private static final String MSG_IMAGE_ONLY = "仅支持 jpg/jpeg/png/gif/bmp/webp 图片，且不超过 8MB";

    /** 回单图片地址不合法统一文案 */
    private static final String MSG_POD_URL_ILLEGAL = "回单图片地址不合法，请重新上传";

    /** 受控上传目录前缀：客户端回传的地址必须落在本系统上传目录下 */
    private static final String UPLOAD_PREFIX = "/profile/upload/";

    @Autowired
    private ITmsShipmentService shipmentService;

    @Autowired
    private ITmsPodService podService;

    /**
     * 我的运单列表（支持 status / shipmentNo 过滤 + 分页）
     *
     * 分页参数沿用若依约定 pageNum / pageSize，缺省 1 / 20；
     * 承运商端列表可能很长（一个承运商一年几千单），必须分页返回（A-06 / audit P2-04）。
     */
    @GetMapping("/list")
    public AjaxResult list(HttpServletRequest request, TmsShipment query,
            @RequestParam(value = "pageNum", required = false) Integer pageNum,
            @RequestParam(value = "pageSize", required = false) Integer pageSize)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        int num = (pageNum == null || pageNum < 1) ? 1 : pageNum;
        int size = (pageSize == null || pageSize < 1) ? 20 : Math.min(pageSize, 100);
        PageHelper.startPage(num, size);
        List<TmsShipment> list = shipmentService.selectCarrierShipmentList(loginUser.getCarrierId(), query);
        // 注意：selectCarrierShipmentList 内部会对每条运单再查一次配载明细，
        // 但 PageHelper 只拦截第一次查询，因此 total 仍是运单总数（正确）
        PageInfo<TmsShipment> info = new PageInfo<>(list);
        AjaxResult result = AjaxResult.success();
        result.put("rows", info.getList());
        result.put("total", info.getTotal());
        result.put("pageNum", info.getPageNum());
        result.put("pageSize", info.getPageSize());
        result.put("pages", info.getPages());
        result.put("hasNext", info.isHasNextPage());
        return result;
    }

    /** 运单详情 */
    @GetMapping("/{shipmentId}")
    public AjaxResult detail(HttpServletRequest request, @PathVariable("shipmentId") Long shipmentId)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        return AjaxResult.success(shipmentService.selectCarrierShipmentDetail(loginUser.getCarrierId(), shipmentId));
    }

    /** 接单（当前建单即待提货，接口保持幂等兼容） */
    @RequestMapping(value = "/accept", method = {RequestMethod.POST, RequestMethod.PUT})
    public AjaxResult accept(HttpServletRequest request, @RequestBody(required = false) java.util.Map<String, Object> body)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        Long shipmentId = body == null ? null : toLong(body.get("shipmentId"));
        if (shipmentId == null)
        {
            return AjaxResult.error("缺少运单ID");
        }
        return AjaxResult.success("接单成功",
                shipmentService.acceptShipment(loginUser.getCarrierId(), shipmentId, loginUser.getLoginName()));
    }

    /** 派车信息录入（司机 + 车辆，快照服务端生成） */
    @RequestMapping(value = "/assign", method = {RequestMethod.POST, RequestMethod.PUT})
    public AjaxResult assign(HttpServletRequest request, @RequestBody java.util.Map<String, Object> body)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        if (body == null)
        {
            return AjaxResult.error("参数不能为空");
        }
        Long shipmentId = toLong(body.get("shipmentId"));
        Long driverId = toLong(body.get("driverId"));
        Long vehicleId = toLong(body.get("vehicleId"));
        if (shipmentId == null)
        {
            return AjaxResult.error("缺少运单ID");
        }
        return AjaxResult.success("派车成功",
                shipmentService.assignShipment(loginUser.getCarrierId(), shipmentId, driverId, vehicleId,
                        loginUser.getLoginName()));
    }

    /** 提货确认（待提货 -> 运输中） */
    @RequestMapping(value = "/pickup", method = {RequestMethod.POST, RequestMethod.PUT})
    public AjaxResult pickup(HttpServletRequest request, @RequestBody java.util.Map<String, Object> body)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        if (body == null)
        {
            return AjaxResult.error("参数不能为空");
        }
        Long shipmentId = toLong(body.get("shipmentId"));
        if (shipmentId == null)
        {
            return AjaxResult.error("缺少运单ID");
        }
        Date shipTime = parseDateTime(body.get("shipTime"));
        String companyPodNo = body.get("companyPodNo") == null ? null : String.valueOf(body.get("companyPodNo"));
        String pickupPhoto = body.get("pickupPhoto") == null ? null : String.valueOf(body.get("pickupPhoto"));
        java.math.BigDecimal planShipQty = null;
        if (body.get("planShipQty") != null && StringUtils.isNotEmpty(String.valueOf(body.get("planShipQty"))))
        {
            try { planShipQty = new java.math.BigDecimal(String.valueOf(body.get("planShipQty"))); }
            catch (Exception e) { return AjaxResult.error("计划发货量格式不正确"); }
        }
        return AjaxResult.success("提货成功",
                shipmentService.pickupShipment(loginUser.getCarrierId(), shipmentId, shipTime, companyPodNo, pickupPhoto,
                        planShipQty, loginUser.getLoginName()));
    }

    /** 查询运单最新回单 */
    @GetMapping("/{shipmentId}/pod")
    public AjaxResult getPod(HttpServletRequest request, @PathVariable("shipmentId") Long shipmentId)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        // 借详情接口校验数据归属
        shipmentService.selectCarrierShipmentDetail(loginUser.getCarrierId(), shipmentId);
        return AjaxResult.success(podService.selectPodByShipmentId(shipmentId));
    }

    /** 运单流转时间轴（先按登录承运商校验归属，再返回） */
    @GetMapping("/{shipmentId}/timeline")
    public AjaxResult timeline(HttpServletRequest request, @PathVariable("shipmentId") Long shipmentId)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        // 与 getPod 相同的归属校验写法：借用详情接口内部的 carrierId 校验
        shipmentService.selectCarrierShipmentDetail(loginUser.getCarrierId(), shipmentId);
        return AjaxResult.success(shipmentService.selectTimeline(shipmentId));
    }

    /** 提交回单（文件直传） */
    @PostMapping("/pod")
    public AjaxResult submitPodWithFile(HttpServletRequest request,
            @RequestParam("shipmentId") Long shipmentId,
            @RequestParam("signQty") BigDecimal signQty,
            @RequestParam(value = "companyPodNo", required = false) String companyPodNo,
            @RequestParam(value = "remark", required = false) String remark,
            @RequestParam(value = "signPhotoFile", required = false) MultipartFile signPhotoFile,
            @RequestParam(value = "reweightPhotoFile", required = false) MultipartFile reweightPhotoFile,
            @RequestParam(value = "signPhoto", required = false) String signPhoto,
            @RequestParam(value = "reweightPhoto", required = false) String reweightPhoto) throws java.io.IOException
    {
        CarrierLoginUser loginUser = requireLogin(request);
        // 先校验归属与状态，再落盘：否则任何登录过的承运商都能靠这个接口往服务器写 8MB 文件，
        // 而归属校验要等到 service 层才做，文件已经写进磁盘、事务回滚也删不掉文件。
        shipmentService.selectCarrierShipmentDetail(loginUser.getCarrierId(), shipmentId);
        String signPhotoUrl = signPhoto;
        String reweightPhotoUrl = reweightPhoto;
        if (signPhotoFile != null && !signPhotoFile.isEmpty())
        {
            signPhotoUrl = uploadPodImage(signPhotoFile);
        }
        else if (StringUtils.isNotEmpty(signPhotoUrl))
        {
            // 直传接口兼容"先上传后回传地址"的旧用法，地址同样必须落在受控上传目录内（P1-14）
            checkPhotoUrl(signPhotoUrl);
        }
        if (reweightPhotoFile != null && !reweightPhotoFile.isEmpty())
        {
            reweightPhotoUrl = uploadPodImage(reweightPhotoFile);
        }
        else if (StringUtils.isNotEmpty(reweightPhotoUrl))
        {
            checkPhotoUrl(reweightPhotoUrl);
        }
        if (StringUtils.isEmpty(signPhotoUrl))
        {
            return AjaxResult.error("请上传签收单照片");
        }
        // 复磅单照片是否必传由 TmsPodServiceImpl 按「签收数量 != 计划总重量」统一判定
        TmsPodRecord pod = new TmsPodRecord();
        pod.setShipmentId(shipmentId);
        pod.setSignQty(signQty);
        pod.setCompanyPodNo(companyPodNo);
        pod.setRemark(remark);
        pod.setSignPhoto(signPhotoUrl);
        pod.setReweightPhoto(reweightPhotoUrl);
        podService.submitPod(loginUser.getCarrierId(), pod, loginUser.getLoginName(), false);
        return AjaxResult.success("回单提交成功，等待管理员审核");
    }

    /** 提交回单（先上传后按 URL 提交） */
    @PostMapping("/podByUrl")
    public AjaxResult submitPodByUrl(HttpServletRequest request, @RequestBody TmsPodRecord pod)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        if (pod == null)
        {
            return AjaxResult.error("参数不能为空");
        }
        // 回单影像必须是本站上传目录下的图片：拒绝外链、上级目录穿越与非图片后缀（P1-14）
        // 运单归属（carrierId）校验由 TmsPodServiceImpl.submitPod 内的 carrierId 比对负责，此处不重复查询。
        if (StringUtils.isNotEmpty(pod.getSignPhoto()))
        {
            checkPhotoUrl(pod.getSignPhoto());
        }
        if (StringUtils.isNotEmpty(pod.getReweightPhoto()))
        {
            checkPhotoUrl(pod.getReweightPhoto());
        }
        podService.submitPod(loginUser.getCarrierId(), pod, loginUser.getLoginName(), true);
        return AjaxResult.success("回单提交成功，等待管理员审核");
    }

    /**
     * 校验上传文件为合规图片后落盘，返回可访问 URL（P0-04）
     *
     * @param file 上传的图片
     * @return 形如 /profile/upload/yyyy/MM/dd/xxx.jpg 的地址
     * @throws java.io.IOException 落盘失败时抛出
     */
    private String uploadPodImage(MultipartFile file) throws java.io.IOException
    {
        if (file == null || file.isEmpty())
        {
            throw new ServiceException("上传文件不能为空");
        }
        if (file.getSize() > MAX_IMAGE_SIZE)
        {
            throw new ServiceException(MSG_IMAGE_ONLY);
        }
        try
        {
            FileUploadUtils.assertAllowed(file, MimeTypeUtils.IMAGE_EXTENSION);
            return FileUploadUtils.upload(RuoYiConfig.getUploadPath(), file, MimeTypeUtils.IMAGE_EXTENSION);
        }
        catch (java.io.IOException e)
        {
            throw e;
        }
        catch (Exception e)
        {
            throw new ServiceException(MSG_IMAGE_ONLY);
        }
    }

    /**
     * 校验客户端回传的回单图片地址：必须以受控上传目录开头、不含上级目录、后缀在图片白名单内。
     *
     * @param url 回单图片地址
     */
    private void checkPhotoUrl(String url)
    {
        if (StringUtils.isEmpty(url) || !url.startsWith(UPLOAD_PREFIX) || url.contains("..") || url.contains("://"))
        {
            throw new ServiceException(MSG_POD_URL_ILLEGAL);
        }
        String lowerUrl = url.toLowerCase(java.util.Locale.ROOT);
        int dotIndex = lowerUrl.lastIndexOf('.');
        String extension = dotIndex < 0 ? "" : lowerUrl.substring(dotIndex + 1);
        if (!FileUploadUtils.isAllowedExtension(extension, MimeTypeUtils.IMAGE_EXTENSION))
        {
            throw new ServiceException(MSG_POD_URL_ILLEGAL);
        }
    }

    private Long toLong(Object value)
    {
        if (value == null || StringUtils.isEmpty(String.valueOf(value)))
        {
            return null;
        }
        if (value instanceof Number)
        {
            return ((Number) value).longValue();
        }
        return Long.valueOf(String.valueOf(value));
    }

    private Date parseDateTime(Object value)
    {
        if (value == null || StringUtils.isEmpty(String.valueOf(value)))
        {
            return null;
        }
        String text = String.valueOf(value);
        String[] patterns = new String[] { "yyyy-MM-dd HH:mm:ss", "yyyy-MM-dd'T'HH:mm:ss", "yyyy-MM-dd" };
        for (String pattern : patterns)
        {
            try
            {
                SimpleDateFormat format = new SimpleDateFormat(pattern);
                format.setLenient(false);
                return format.parse(text);
            }
            catch (ParseException ignored)
            {
                // 尝试下一个格式
            }
        }
        throw new ServiceException("发货时间格式不正确，应为 yyyy-MM-dd HH:mm:ss");
    }
}
