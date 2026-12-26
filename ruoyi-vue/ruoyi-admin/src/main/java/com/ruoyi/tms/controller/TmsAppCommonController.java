package com.ruoyi.tms.controller;

import java.util.List;
import javax.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import com.ruoyi.common.config.RuoYiConfig;
import com.ruoyi.common.constant.UserConstants;
import com.ruoyi.common.core.domain.AjaxResult;
import com.ruoyi.common.core.domain.entity.SysDictData;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.DictUtils;
import com.ruoyi.common.utils.SecurityUtils;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.common.utils.file.FileUploadUtils;
import com.ruoyi.common.utils.file.MimeTypeUtils;
import com.ruoyi.tms.auth.CarrierTokenService;
import com.ruoyi.tms.domain.TmsCarrier;
import com.ruoyi.tms.domain.app.CarrierLoginUser;
import com.ruoyi.tms.mapper.TmsCarrierMapper;

/**
 * 承运商端 - 公共能力（上传/字典/我的资料/修改密码）
 *
 * @author ruoyi
 */
@RestController
@RequestMapping("/tms/app")
public class TmsAppCommonController extends TmsAppBaseController
{
    /** 图片大小上限：8MB（业务侧限制，与 Spring max-file-size 无关） */
    private static final long MAX_IMAGE_SIZE = 8L * 1024 * 1024;

    /** 图片校验失败统一文案 */
    private static final String MSG_IMAGE_ONLY = "仅支持 jpg/jpeg/png/gif/bmp/webp 图片，且不超过 8MB";

    @Autowired
    private TmsCarrierMapper carrierMapper;

    /** 公共图片上传 */
    @PostMapping("/common/upload")
    public AjaxResult upload(HttpServletRequest request, MultipartFile file) throws java.io.IOException
    {
        requireLogin(request);
        if (file == null || file.isEmpty())
        {
            return AjaxResult.error("上传文件不能为空");
        }
        if (file.getSize() > MAX_IMAGE_SIZE)
        {
            throw new ServiceException(MSG_IMAGE_ONLY);
        }
        // 显式做后缀白名单校验（不依赖全局默认白名单），校验失败统一转为业务异常
        String url;
        try
        {
            FileUploadUtils.assertAllowed(file, MimeTypeUtils.IMAGE_EXTENSION);
            url = FileUploadUtils.upload(RuoYiConfig.getUploadPath(), file, MimeTypeUtils.IMAGE_EXTENSION);
        }
        catch (java.io.IOException e)
        {
            throw e;
        }
        catch (Exception e)
        {
            throw new ServiceException(MSG_IMAGE_ONLY);
        }
        AjaxResult ajax = AjaxResult.success();
        ajax.put("url", url);
        ajax.put("fileName", url);
        return ajax;
    }

    /** 字典数据（移动端下拉使用） */
    @GetMapping("/dict/{dictType}")
    public AjaxResult dict(@PathVariable("dictType") String dictType)
    {
        List<SysDictData> data = DictUtils.getDictCache(dictType);
        return AjaxResult.success(data == null ? new java.util.ArrayList<SysDictData>() : data);
    }

    /** 我的承运商资料 */
    @GetMapping("/profile")
    public AjaxResult profile(HttpServletRequest request)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        TmsCarrier carrier = carrierMapper.selectCarrierById(loginUser.getCarrierId());
        if (carrier != null)
        {
            carrier.setPassword(null);
        }
        return AjaxResult.success(carrier);
    }

    /** 修改我的资料（仅允许维护联系方式，企业核心信息由管理端维护） */
    @PutMapping("/profile")
    public AjaxResult updateProfile(HttpServletRequest request, @RequestBody TmsCarrier form)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        TmsCarrier update = new TmsCarrier();
        update.setCarrierId(loginUser.getCarrierId());
        update.setContactPerson(form.getContactPerson());
        update.setContactPhone(form.getContactPhone());
        update.setEmail(form.getEmail());
        update.setAddress(form.getAddress());
        update.setUpdateBy(loginUser.getLoginName());
        return toAjax(carrierMapper.updateCarrier(update));
    }

    /** 修改密码（改密成功后当前令牌与该承运商全部令牌立即失效，P1-15） */
    @PutMapping("/updatePwd")
    public AjaxResult updatePwd(HttpServletRequest request, @RequestBody java.util.Map<String, String> body)
    {
        CarrierLoginUser loginUser = requireLogin(request);
        String oldPassword = body == null ? null : body.get("oldPassword");
        String newPassword = body == null ? null : body.get("newPassword");
        if (StringUtils.isEmpty(oldPassword) || StringUtils.isEmpty(newPassword))
        {
            return AjaxResult.error("原密码和新密码不能为空");
        }
        if (newPassword.length() < 6 || newPassword.length() > 20)
        {
            return AjaxResult.error("新密码长度必须在 6 到 20 个字符之间");
        }
        TmsCarrier carrier = carrierMapper.selectCarrierById(loginUser.getCarrierId());
        if (carrier == null)
        {
            return AjaxResult.error("承运商不存在");
        }
        String currentPassword = carrierMapper.selectPasswordById(carrier.getCarrierId());
        if (StringUtils.isEmpty(currentPassword) || !SecurityUtils.matchesPassword(oldPassword, currentPassword))
        {
            return AjaxResult.error("原密码错误");
        }
        if (SecurityUtils.matchesPassword(newPassword, currentPassword))
        {
            return AjaxResult.error("新密码不能与原密码相同");
        }
        TmsCarrier update = new TmsCarrier();
        update.setCarrierId(carrier.getCarrierId());
        // 与 TmsCarrierServiceImpl 保持同一套加盐规则
        update.setPassword(SecurityUtils.encryptPassword(newPassword));
        update.setUpdateBy(loginUser.getLoginName());
        int rows = carrierMapper.updateCarrier(update);
        if (rows <= 0)
        {
            return AjaxResult.error("密码修改失败，请稍后重试");
        }
        // 改密即踢下线：先删当前令牌，再清掉该承运商名下其余设备上的全部令牌
        carrierTokenService.delLoginUser(CarrierTokenService.getToken(request));
        carrierTokenService.invalidateByCarrierId(loginUser.getCarrierId());
        return AjaxResult.success("密码修改成功，请重新登录");
    }

    /** 修改头像（用上传后的地址回写） */
    @PostMapping("/avatar")
    public AjaxResult avatar(HttpServletRequest request, @org.springframework.web.bind.annotation.RequestParam("avatarfile") MultipartFile avatarfile) throws java.io.IOException, com.ruoyi.common.exception.file.InvalidExtensionException
    {
        CarrierLoginUser loginUser = requireLogin(request);
        if (avatarfile == null || avatarfile.isEmpty())
        {
            return AjaxResult.error("请选择头像文件");
        }
        String url = FileUploadUtils.upload(RuoYiConfig.getUploadPath(), avatarfile, MimeTypeUtils.IMAGE_EXTENSION);
        TmsCarrier update = new TmsCarrier();
        update.setCarrierId(loginUser.getCarrierId());
        update.setAvatar(url);
        update.setUpdateBy(loginUser.getLoginName());
        carrierMapper.updateCarrier(update);
        loginUser.setAvatar(url);
        carrierTokenService.refreshToken(loginUser);
        AjaxResult ajax = AjaxResult.success("头像修改成功");
        ajax.put("imgUrl", url);
        return ajax;
    }

    private AjaxResult toAjax(int rows)
    {
        return rows > 0 ? AjaxResult.success() : AjaxResult.error("操作失败");
    }

    /** 承运商状态常量（预留给后续扩展） */
    public static final String STATUS_NORMAL = UserConstants.NORMAL;
}
