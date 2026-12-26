package com.ruoyi.tms.service.impl;

import java.util.List;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import com.ruoyi.common.constant.UserConstants;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.tms.domain.TmsDriver;
import com.ruoyi.tms.domain.TmsVehicle;
import com.ruoyi.tms.mapper.TmsDriverMapper;
import com.ruoyi.tms.mapper.TmsShipmentMapper;
import com.ruoyi.tms.mapper.TmsVehicleMapper;
import com.ruoyi.tms.util.IdCardUtils;
import com.ruoyi.tms.service.ITmsDriverService;
import com.ruoyi.tms.util.TmsSecurityUtils;

/**
 * 驾驶员 服务实现
 *
 * @author ruoyi
 */
@Service
public class TmsDriverServiceImpl implements ITmsDriverService
{
    @Autowired
    private TmsDriverMapper driverMapper;

    @Autowired
    private TmsVehicleMapper vehicleMapper;

    @Autowired
    private TmsShipmentMapper shipmentMapper;

    @Override
    public List<TmsDriver> selectDriverList(TmsDriver tmsDriver)
    {
        return driverMapper.selectDriverList(tmsDriver);
    }

    @Override
    public TmsDriver selectDriverById(Long driverId)
    {
        return driverMapper.selectDriverById(driverId);
    }

    @Override
    public int insertDriver(TmsDriver tmsDriver)
    {
        validate(tmsDriver, true);
        checkDefaultVehicle(tmsDriver);
        if (StringUtils.isEmpty(tmsDriver.getStatus()))
        {
            tmsDriver.setStatus(UserConstants.NORMAL);
        }
        tmsDriver.setCreateBy(TmsSecurityUtils.getOperator());
        return driverMapper.insertDriver(tmsDriver);
    }

    @Override
    public int updateDriver(TmsDriver tmsDriver)
    {
        TmsDriver old = driverMapper.selectDriverById(tmsDriver.getDriverId());
        if (old == null)
        {
            throw new ServiceException("驾驶员不存在或已被删除");
        }
        if (StringUtils.isNull(tmsDriver.getCarrierId()))
        {
            tmsDriver.setCarrierId(old.getCarrierId());
        }
        if (!old.getCarrierId().equals(tmsDriver.getCarrierId()))
        {
            throw new ServiceException("不允许把驾驶员转移到其他承运商");
        }
        validate(tmsDriver, false);
        checkDefaultVehicle(tmsDriver);
        tmsDriver.setUpdateBy(TmsSecurityUtils.getOperator());
        return driverMapper.updateDriver(tmsDriver);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int deleteDriverByIds(Long[] driverIds)
    {
        for (Long driverId : driverIds)
        {
            TmsDriver driver = driverMapper.selectDriverById(driverId);
            if (driver == null)
            {
                continue;
            }
            if (shipmentMapper != null)
            {
                // 运单里保存的是快照，历史运单不受影响；此处仅做提示性校验
                com.ruoyi.tms.domain.TmsShipment query = new com.ruoyi.tms.domain.TmsShipment();
                query.setDriverId(driverId);
                List<com.ruoyi.tms.domain.TmsShipment> shipments = shipmentMapper.selectShipmentList(query);
                for (com.ruoyi.tms.domain.TmsShipment shipment : shipments)
                {
                    if ("20".equals(shipment.getStatus()))
                    {
                        throw new ServiceException("驾驶员【" + driver.getDriverName() + "】存在待提货运单，请先完成或删除运单");
                    }
                }
            }
            // 只解除该司机自己的默认车辆绑定，避免误清其它司机的绑定
            if (driver.getDefaultVehicleId() != null)
            {
                driverMapper.clearDefaultVehicleByDriverId(driverId);
            }
        }
        return driverMapper.deleteDriverByIds(driverIds);
    }

    @Override
    public boolean belongsToCarrier(Long driverId, Long carrierId)
    {
        if (driverId == null || carrierId == null)
        {
            return false;
        }
        TmsDriver driver = driverMapper.selectDriverById(driverId);
        return driver != null && carrierId.equals(driver.getCarrierId());
    }

    private void checkDefaultVehicle(TmsDriver driver)
    {
        if (driver.getDefaultVehicleId() == null)
        {
            return;
        }
        TmsVehicle vehicle = vehicleMapper.selectVehicleById(driver.getDefaultVehicleId());
        if (vehicle == null)
        {
            throw new ServiceException("默认车辆不存在");
        }
        if (!vehicle.getCarrierId().equals(driver.getCarrierId()))
        {
            throw new ServiceException("默认车辆必须属于同一承运商");
        }
    }

    private void validate(TmsDriver driver, boolean creating)
    {
        if (StringUtils.isNull(driver.getCarrierId()))
        {
            throw new ServiceException("所属承运商不能为空");
        }
        if (StringUtils.isEmpty(driver.getDriverName()))
        {
            throw new ServiceException("驾驶员姓名不能为空");
        }
        if (StringUtils.isEmpty(driver.getPhone()))
        {
            throw new ServiceException("联系电话不能为空");
        }
        if (!driver.getPhone().matches("^1[3-9]\\d{9}$"))
        {
            throw new ServiceException("联系电话格式不正确，应为 11 位手机号");
        }
        if (creating && StringUtils.isEmpty(driver.getIdCard()))
        {
            throw new ServiceException("身份证号不能为空");
        }
        if (StringUtils.isNotEmpty(driver.getIdCard()))
        {
            String idCard = driver.getIdCard().trim().toUpperCase();
            if (idCard.length() != 18)
            {
                throw new ServiceException("身份证号应为 18 位");
            }
            if (!IdCardUtils.isValid(idCard))
            {
                throw new ServiceException("身份证号校验位不正确或出生日期不合法，请核对");
            }
            // 统一大写 X 后落库，避免 x/X 混用导致同一人重复建档
            driver.setIdCard(idCard);
        }
        if (creating && StringUtils.isEmpty(driver.getLicenseNo()))
        {
            throw new ServiceException("驾驶证号不能为空");
        }
        if (creating && StringUtils.isEmpty(driver.getLicenseType()))
        {
            throw new ServiceException("准驾车型不能为空");
        }
        if (StringUtils.isNotEmpty(driver.getLicenseType())
                && !java.util.Arrays.asList("A1", "A2", "B2", "C1").contains(driver.getLicenseType()))
        {
            throw new ServiceException("准驾车型只能是 A1、A2、B2、C1");
        }
    }
}
