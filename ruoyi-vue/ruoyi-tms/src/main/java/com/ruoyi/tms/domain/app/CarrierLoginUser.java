package com.ruoyi.tms.domain.app;

import java.io.Serializable;
import java.util.Date;

/**
 * 承运商端登录用户（与后台 SysUser 完全隔离，存放在独立 Redis key 中）
 *
 * @author ruoyi
 */
public class CarrierLoginUser implements Serializable
{
    private static final long serialVersionUID = 1L;

    /** 承运商ID */
    private Long carrierId;

    /** 承运商名称 */
    private String carrierName;

    /** 登录账号 */
    private String loginName;

    /** 联系人 */
    private String contactPerson;

    /** 头像/许可证图片（前端展示用） */
    private String avatar;

    /**
     * 登录时间
     *
     * 只由 CarrierTokenService.createToken 写入一次，滑动续期不再覆盖，
     * 作为绝对会话上限（MAX_SESSION_HOURS = 12）的计算基准。
     */
    private Date loginTime;

    /** 令牌过期时间戳（毫秒） */
    private Long expireTime;

    /** 令牌 */
    private String token;

    public Long getCarrierId()
    {
        return carrierId;
    }

    public void setCarrierId(Long carrierId)
    {
        this.carrierId = carrierId;
    }

    public String getCarrierName()
    {
        return carrierName;
    }

    public void setCarrierName(String carrierName)
    {
        this.carrierName = carrierName;
    }

    public String getLoginName()
    {
        return loginName;
    }

    public void setLoginName(String loginName)
    {
        this.loginName = loginName;
    }

    public String getContactPerson()
    {
        return contactPerson;
    }

    public void setContactPerson(String contactPerson)
    {
        this.contactPerson = contactPerson;
    }

    public String getAvatar()
    {
        return avatar;
    }

    public void setAvatar(String avatar)
    {
        this.avatar = avatar;
    }

    public Date getLoginTime()
    {
        return loginTime;
    }

    public void setLoginTime(Date loginTime)
    {
        this.loginTime = loginTime;
    }

    public Long getExpireTime()
    {
        return expireTime;
    }

    public void setExpireTime(Long expireTime)
    {
        this.expireTime = expireTime;
    }

    public String getToken()
    {
        return token;
    }

    public void setToken(String token)
    {
        this.token = token;
    }
}
