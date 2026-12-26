package com.ruoyi.tms.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.ruoyi.tms.domain.TmsCarrier;

/**
 * 承运商 数据层
 *
 * @author ruoyi
 */
public interface TmsCarrierMapper
{
    TmsCarrier selectCarrierById(Long carrierId);

    List<TmsCarrier> selectCarrierList(TmsCarrier tmsCarrier);

    /** 按登录账号查询（含 password，仅登录用） */
    TmsCarrier selectCarrierByLoginName(String loginName);

    /** 仅查询登录密码（用于修改密码时校验原密码） */
    String selectPasswordById(Long carrierId);

    int insertCarrier(TmsCarrier tmsCarrier);

    int updateCarrier(TmsCarrier tmsCarrier);

    /** 逻辑删除 */
    int deleteCarrierByIds(Long[] carrierIds);

    /** 校验编码唯一（排除自身） */
    int checkCarrierCodeUnique(@Param("carrierCode") String carrierCode, @Param("carrierId") Long carrierId);

    /** 校验登录账号唯一（排除自身） */
    int checkLoginNameUnique(@Param("loginName") String loginName, @Param("carrierId") Long carrierId);

    /** 承运商是否被运单引用（用于删除前校验） */
    int countShipmentByCarrierId(Long carrierId);
}
