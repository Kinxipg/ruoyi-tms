package com.ruoyi.tms.service.impl;

import java.math.BigDecimal;
import java.util.List;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import com.ruoyi.common.constant.UserConstants;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.tms.domain.TmsShipment;
import com.ruoyi.tms.domain.TmsVehicle;
import com.ruoyi.tms.mapper.TmsDriverMapper;
import com.ruoyi.tms.mapper.TmsShipmentMapper;
import com.ruoyi.tms.mapper.TmsVehicleMapper;
import com.ruoyi.tms.service.ITmsVehicleService;
import com.ruoyi.tms.util.TmsSecurityUtils;

/**
 * 车辆 服务实现
 *
 * @author ruoyi
 */
@Service
public class TmsVehicleServiceImpl implements ITmsVehicleService
{
    /** 车牌省份简称 */
    private static final String PLATE_PROVINCE = "京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼";

    /** 普通车牌（7位） */
    private static final String PLATE_NORMAL = "^[" + PLATE_PROVINCE + "][A-Z][A-HJ-NP-Z0-9]{4}[A-HJ-NP-Z0-9挂学警港澳]$";

    /** 新能源车牌（8位：小型 D/F 前置，大型 D/F 置于末位） */
    private static final String PLATE_NEW_ENERGY = "^[" + PLATE_PROVINCE + "][A-Z]([A-HJ-NP-Z0-9]{5}[DF]|[DF][A-HJ-NP-Z0-9]{5})$";

    @Autowired
    private TmsVehicleMapper vehicleMapper;

    @Autowired
    private TmsDriverMapper driverMapper;

    @Autowired
    private TmsShipmentMapper shipmentMapper;

    @Override
    public List<TmsVehicle> selectVehicleList(TmsVehicle tmsVehicle)
    {
        return vehicleMapper.selectVehicleList(tmsVehicle);
    }

    @Override
    public TmsVehicle selectVehicleById(Long vehicleId)
    {
        return vehicleMapper.selectVehicleById(vehicleId);
    }

    @Override
    public int insertVehicle(TmsVehicle tmsVehicle)
    {
        validate(tmsVehicle, true);
        if (!checkPlateNoUnique(tmsVehicle))
        {
            throw new ServiceException("该车牌号已存在");
        }
        if (StringUtils.isEmpty(tmsVehicle.getStatus()))
        {
            tmsVehicle.setStatus(UserConstants.NORMAL);
        }
        tmsVehicle.setCreateBy(TmsSecurityUtils.getOperator());
        return vehicleMapper.insertVehicle(tmsVehicle);
    }

    @Override
    public int updateVehicle(TmsVehicle tmsVehicle)
    {
        TmsVehicle old = vehicleMapper.selectVehicleById(tmsVehicle.getVehicleId());
        if (old == null)
        {
            throw new ServiceException("车辆不存在或已被删除");
        }
        if (StringUtils.isNull(tmsVehicle.getCarrierId()))
        {
            tmsVehicle.setCarrierId(old.getCarrierId());
        }
        if (!old.getCarrierId().equals(tmsVehicle.getCarrierId()))
        {
            throw new ServiceException("不允许把车辆转移到其他承运商");
        }
        validate(tmsVehicle, false);
        if (!checkPlateNoUnique(tmsVehicle))
        {
            throw new ServiceException("该车牌号已存在");
        }
        tmsVehicle.setUpdateBy(TmsSecurityUtils.getOperator());
        return vehicleMapper.updateVehicle(tmsVehicle);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int deleteVehicleByIds(Long[] vehicleIds)
    {
        // 第一轮：全量校验，任一车辆存在待提货运单即整体拒绝（此时尚未产生任何写操作）
        for (Long vehicleId : vehicleIds)
        {
            TmsVehicle vehicle = vehicleMapper.selectVehicleById(vehicleId);
            if (vehicle == null)
            {
                continue;
            }
            TmsShipment query = new TmsShipment();
            query.setVehicleId(vehicleId);
            for (TmsShipment shipment : shipmentMapper.selectShipmentList(query))
            {
                if ("20".equals(shipment.getStatus()))
                {
                    throw new ServiceException("车辆【" + vehicle.getPlateNo() + "】存在待提货运单，请先完成或删除运单");
                }
            }
        }
        // 第二轮：校验全部通过后再统一清空司机默认车辆引用（车辆删除场景按车辆维度清理是正确的）
        for (Long vehicleId : vehicleIds)
        {
            if (driverMapper.countDriverByVehicleId(vehicleId) > 0)
            {
                driverMapper.clearDefaultVehicle(vehicleId);
            }
        }
        return vehicleMapper.deleteVehicleByIds(vehicleIds);
    }

    @Override
    public boolean belongsToCarrier(Long vehicleId, Long carrierId)
    {
        if (vehicleId == null || carrierId == null)
        {
            return false;
        }
        TmsVehicle vehicle = vehicleMapper.selectVehicleById(vehicleId);
        return vehicle != null && carrierId.equals(vehicle.getCarrierId());
    }

    private boolean checkPlateNoUnique(TmsVehicle vehicle)
    {
        Long vehicleId = StringUtils.isNull(vehicle.getVehicleId()) ? -1L : vehicle.getVehicleId();
        // 车牌号在全部承运商范围内唯一，因此不限制 carrierId
        return vehicleMapper.checkPlateNoUnique(vehicle.getPlateNo(), null, vehicleId) == 0;
    }

    private void validate(TmsVehicle vehicle, boolean creating)
    {
        if (StringUtils.isNull(vehicle.getCarrierId()))
        {
            throw new ServiceException("所属承运商不能为空");
        }
        if (StringUtils.isEmpty(vehicle.getPlateNo()))
        {
            throw new ServiceException("车牌号不能为空");
        }
        String plateNo = vehicle.getPlateNo().trim().toUpperCase().replace(" ", "");
        vehicle.setPlateNo(plateNo);
        boolean normal = plateNo.matches(PLATE_NORMAL);
        boolean newEnergy = plateNo.matches(PLATE_NEW_ENERGY);
        if (!normal && !newEnergy)
        {
            throw new ServiceException("车牌号格式不正确，请填写合法的普通车牌或新能源车牌");
        }
        if (StringUtils.isEmpty(vehicle.getPlateType()))
        {
            vehicle.setPlateType(newEnergy ? "新能源" : "蓝牌");
        }
        if (StringUtils.isEmpty(vehicle.getVehicleType()))
        {
            throw new ServiceException("车型不能为空");
        }
        if (vehicle.getLoadTon() == null || vehicle.getLoadTon().compareTo(BigDecimal.ZERO) <= 0)
        {
            throw new ServiceException("载重必须大于 0");
        }
        if (vehicle.getLengthM() != null && vehicle.getLengthM().compareTo(BigDecimal.ZERO) <= 0)
        {
            throw new ServiceException("车长必须大于 0");
        }
    }
}
