package com.ruoyi.tms.domain.dto;

import java.io.Serializable;

/**
 * 承运商端登录入参
 *
 * 兼容两种账号字段名：移动端历史上用过 {@code loginName}，管理端习惯用 {@code username}，
 * 两者都可提交，服务端按 username → loginName 的顺序取值。
 *
 * @author ruoyi
 */
public class CarrierLoginBody implements Serializable
{
    private static final long serialVersionUID = 1L;

    /** 登录账号（首选） */
    private String username;

    /** 登录账号（兼容字段，等同 username） */
    private String loginName;

    /** 登录密码 */
    private String password;

    public String getUsername()
    {
        return username;
    }

    public void setUsername(String username)
    {
        this.username = username;
    }

    public String getLoginName()
    {
        return loginName;
    }

    public void setLoginName(String loginName)
    {
        this.loginName = loginName;
    }

    public String getPassword()
    {
        return password;
    }

    public void setPassword(String password)
    {
        this.password = password;
    }

    /** 取实际使用的账号：优先 username，其次 loginName */
    public String resolveAccount()
    {
        if (username != null && username.trim().length() > 0)
        {
            return username.trim();
        }
        if (loginName != null && loginName.trim().length() > 0)
        {
            return loginName.trim();
        }
        return null;
    }
}
