package com.ruoyi.tms.service.impl;

import java.util.List;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import com.ruoyi.common.constant.UserConstants;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.SecurityUtils;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.tms.domain.TmsCarrier;
import com.ruoyi.tms.domain.TmsDriver;
import com.ruoyi.tms.domain.TmsVehicle;
import com.ruoyi.tms.auth.CarrierTokenService;
import com.ruoyi.tms.mapper.TmsCarrierMapper;
import com.ruoyi.tms.mapper.TmsDriverMapper;
import com.ruoyi.tms.mapper.TmsVehicleMapper;
import com.ruoyi.tms.service.ITmsCarrierService;
import com.ruoyi.tms.util.TmsSecurityUtils;

/**
 * 承运商 服务实现
 *
 * @author ruoyi
 */
@Service
public class TmsCarrierServiceImpl implements ITmsCarrierService
{
    @Autowired
    private TmsCarrierMapper carrierMapper;

    @Autowired
    private TmsDriverMapper driverMapper;

    @Autowired
    private TmsVehicleMapper vehicleMapper;

    @Autowired
    private CarrierTokenService carrierTokenService;

    @Override
    public List<TmsCarrier> selectCarrierList(TmsCarrier tmsCarrier)
    {
        List<TmsCarrier> list = carrierMapper.selectCarrierList(tmsCarrier);
        // 密码永不出接口
        list.forEach(item -> item.setPassword(null));
        return list;
    }

    @Override
    public TmsCarrier selectCarrierById(Long carrierId)
    {
        TmsCarrier carrier = carrierMapper.selectCarrierById(carrierId);
        if (carrier != null)
        {
            carrier.setPassword(null);
        }
        return carrier;
    }

    @Override
    public List<TmsCarrier> selectEnabledCarrierList()
    {
        TmsCarrier query = new TmsCarrier();
        query.setStatus(UserConstants.NORMAL);
        List<TmsCarrier> list = carrierMapper.selectCarrierList(query);
        list.forEach(item -> item.setPassword(null));
        return list;
    }

    @Override
    public int insertCarrier(TmsCarrier tmsCarrier)
    {
        validateCarrier(tmsCarrier, true);
        if (!checkCarrierCodeUnique(tmsCarrier))
        {
            throw new ServiceException("新增承运商失败，承运商编码" + tmsCarrier.getCarrierCode() + "已存在");
        }
        if (!checkLoginNameUnique(tmsCarrier))
        {
            throw new ServiceException("新增承运商失败，登录账号" + tmsCarrier.getLoginName() + "已存在");
        }
        tmsCarrier.setPassword(SecurityUtils.encryptPassword(tmsCarrier.getPassword()));
        if (StringUtils.isEmpty(tmsCarrier.getStatus()))
        {
            tmsCarrier.setStatus(UserConstants.NORMAL);
        }
        tmsCarrier.setCreateBy(TmsSecurityUtils.getOperator());
        return carrierMapper.insertCarrier(tmsCarrier);
    }

    @Override
    public int updateCarrier(TmsCarrier tmsCarrier)
    {
        TmsCarrier old = carrierMapper.selectCarrierById(tmsCarrier.getCarrierId());
        if (old == null)
        {
            throw new ServiceException("承运商不存在或已被删除");
        }
        validateCarrier(tmsCarrier, false);
        if (StringUtils.isNotEmpty(tmsCarrier.getCarrierCode()) && !checkCarrierCodeUnique(tmsCarrier))
        {
            throw new ServiceException("修改承运商失败，承运商编码" + tmsCarrier.getCarrierCode() + "已存在");
        }
        if (StringUtils.isNotEmpty(tmsCarrier.getLoginName()) && !checkLoginNameUnique(tmsCarrier))
        {
            throw new ServiceException("修改承运商失败，登录账号" + tmsCarrier.getLoginName() + "已存在");
        }
        // 密码为空表示不修改；非空则重新加密（等价于管理端"重置密码"）
        boolean passwordChanged = StringUtils.isNotEmpty(tmsCarrier.getPassword());
        if (passwordChanged)
        {
            tmsCarrier.setPassword(SecurityUtils.encryptPassword(tmsCarrier.getPassword()));
        }
        else
        {
            tmsCarrier.setPassword(null);
        }
        if (StringUtils.isEmpty(tmsCarrier.getLoginName()))
        {
            tmsCarrier.setLoginName(null);
        }
        tmsCarrier.setUpdateBy(TmsSecurityUtils.getOperator());
        int rows = carrierMapper.updateCarrier(tmsCarrier);
        // 停用（状态改为非启用）或重置密码后，该承运商已签发的令牌立即失效（P1-07 / P1-15）
        boolean disabled = StringUtils.isNotEmpty(tmsCarrier.getStatus())
                && !UserConstants.NORMAL.equals(tmsCarrier.getStatus());
        if (rows > 0 && (disabled || passwordChanged))
        {
            carrierTokenService.invalidateByCarrierId(tmsCarrier.getCarrierId());
        }
        return rows;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int deleteCarrierByIds(Long[] carrierIds)
    {
        for (Long carrierId : carrierIds)
        {
            TmsCarrier carrier = carrierMapper.selectCarrierById(carrierId);
            if (carrier == null)
            {
                continue;
            }
            if (carrierMapper.countShipmentByCarrierId(carrierId) > 0)
            {
                throw new ServiceException("承运商【" + carrier.getCarrierName() + "】已存在运单数据，不允许删除，请改为停用");
            }
            TmsDriver driverQuery = new TmsDriver();
            driverQuery.setCarrierId(carrierId);
            if (driverMapper.selectDriverList(driverQuery).size() > 0)
            {
                throw new ServiceException("承运商【" + carrier.getCarrierName() + "】下存在驾驶员档案，不允许删除");
            }
            TmsVehicle vehicleQuery = new TmsVehicle();
            vehicleQuery.setCarrierId(carrierId);
            if (vehicleMapper.selectVehicleList(vehicleQuery).size() > 0)
            {
                throw new ServiceException("承运商【" + carrier.getCarrierName() + "】下存在车辆档案，不允许删除");
            }
        }
        int rows = carrierMapper.deleteCarrierByIds(carrierIds);
        // 承运商被删除后，其已签发的令牌立即失效（P1-07）
        for (Long carrierId : carrierIds)
        {
            carrierTokenService.invalidateByCarrierId(carrierId);
        }
        return rows;
    }

    @Override
    public boolean checkCarrierCodeUnique(TmsCarrier tmsCarrier)
    {
        Long carrierId = StringUtils.isNull(tmsCarrier.getCarrierId()) ? -1L : tmsCarrier.getCarrierId();
        return carrierMapper.checkCarrierCodeUnique(tmsCarrier.getCarrierCode(), carrierId) == 0;
    }

    @Override
    public boolean checkLoginNameUnique(TmsCarrier tmsCarrier)
    {
        Long carrierId = StringUtils.isNull(tmsCarrier.getCarrierId()) ? -1L : tmsCarrier.getCarrierId();
        return carrierMapper.checkLoginNameUnique(tmsCarrier.getLoginName(), carrierId) == 0;
    }

    /**
     * 基础字段校验
     */
    private void validateCarrier(TmsCarrier carrier, boolean creating)
    {
        if (creating)
        {
            if (StringUtils.isEmpty(carrier.getCarrierName()))
            {
                throw new ServiceException("承运商名称不能为空");
            }
            if (StringUtils.isEmpty(carrier.getCarrierCode()))
            {
                throw new ServiceException("承运商编码不能为空");
            }
            if (StringUtils.isEmpty(carrier.getLoginName()))
            {
                throw new ServiceException("登录账号不能为空");
            }
            if (StringUtils.isEmpty(carrier.getPassword()))
            {
                throw new ServiceException("登录密码不能为空");
            }
        }
        if (StringUtils.isNotEmpty(carrier.getContactPhone()) && !carrier.getContactPhone().matches("^1[3-9]\\d{9}$"))
        {
            throw new ServiceException("联系电话格式不正确，应为 11 位手机号");
        }
        if (StringUtils.isNotEmpty(carrier.getEmail()) && !carrier.getEmail().matches("^[\\w.-]+@[\\w-]+(\\.[\\w-]+)+$"))
        {
            throw new ServiceException("邮箱格式不正确");
        }
        if (carrier.getContractStart() != null && carrier.getContractEnd() != null
                && carrier.getContractEnd().before(carrier.getContractStart()))
        {
            throw new ServiceException("合同结束日期不能早于开始日期");
        }
    }
}
