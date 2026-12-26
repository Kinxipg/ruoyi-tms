package com.ruoyi.tms.service;

import java.util.List;
import com.ruoyi.tms.domain.TmsCarrier;

/**
 * 承运商 服务层
 *
 * @author ruoyi
 */
public interface ITmsCarrierService
{
    /** 查询承运商列表 */
    List<TmsCarrier> selectCarrierList(TmsCarrier tmsCarrier);

    /** 查询承运商详情（不返回密码） */
    TmsCarrier selectCarrierById(Long carrierId);

    /** 查询启用中的承运商（建单页下拉，停用的不可选） */
    List<TmsCarrier> selectEnabledCarrierList();

    /** 新增承运商（登录账号唯一、密码 BCrypt 加密） */
    int insertCarrier(TmsCarrier tmsCarrier);

    /** 修改承运商（密码为空表示不修改） */
    int updateCarrier(TmsCarrier tmsCarrier);

    /** 批量删除承运商（存在运单等业务数据时阻止删除） */
    int deleteCarrierByIds(Long[] carrierIds);

    /** 校验承运商编码是否唯一 */
    boolean checkCarrierCodeUnique(TmsCarrier tmsCarrier);

    /** 校验登录账号是否唯一 */
    boolean checkLoginNameUnique(TmsCarrier tmsCarrier);
}
