package com.ruoyi.tms.service.impl;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.Date;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import com.ruoyi.common.annotation.DataScope;
import com.ruoyi.common.constant.UserConstants;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.DateUtils;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.tms.domain.TmsCarrier;
import com.ruoyi.tms.domain.TmsDriver;
import com.ruoyi.tms.domain.TmsOrderDetail;
import com.ruoyi.tms.domain.TmsPodRecord;
import com.ruoyi.tms.domain.TmsShipment;
import com.ruoyi.tms.domain.TmsShipmentLoad;
import com.ruoyi.tms.domain.TmsShipmentLog;
import com.ruoyi.tms.domain.TmsVehicle;
import com.ruoyi.tms.domain.dto.ShipmentCreateDto;
import com.ruoyi.tms.domain.vo.ShipmentDetailVo;
import com.ruoyi.tms.mapper.TmsCarrierMapper;
import com.ruoyi.tms.mapper.TmsDriverMapper;
import com.ruoyi.tms.mapper.TmsOrderDetailMapper;
import com.ruoyi.tms.mapper.TmsOrderMapper;
import com.ruoyi.tms.mapper.TmsPodRecordMapper;
import com.ruoyi.tms.mapper.TmsShipmentLoadMapper;
import com.ruoyi.tms.mapper.TmsShipmentMapper;
import com.ruoyi.tms.mapper.TmsVehicleMapper;
import com.ruoyi.tms.service.ITmsShipmentLogService;
import com.ruoyi.tms.service.ITmsShipmentService;
import com.ruoyi.tms.util.TmsSecurityUtils;

/**
 * 运单 服务实现
 *
 * 关键规则（并发安全与状态机）：
 * 1. 建单时以"条件 UPDATE"原子累加 tms_order_detail.dispatched_qty，
 *    affected=0 即代表余量不足/被并发抢占，整单回滚；
 * 2. 派车快照只在服务端由司机/车辆档案生成，客户端传入的姓名、电话、车牌一律忽略；
 * 3. 状态机：20 待提货 -> 30 运输中（提货确认）-> 40 已签收（回单审核通过），全部带前置状态条件；
 * 4. 删除运单：仅 20 且未派车可删，删除时回退已配载数量并回算订单调度状态。
 *
 * @author ruoyi
 */
@Service
public class TmsShipmentServiceImpl implements ITmsShipmentService
{
    /** 运单号前缀 */
    private static final String SHIPMENT_NO_PREFIX = "YS";

    private static final AtomicInteger SEQ = new AtomicInteger(0);

    @Autowired
    private TmsShipmentMapper shipmentMapper;

    @Autowired
    private TmsShipmentLoadMapper loadMapper;

    @Autowired
    private TmsOrderDetailMapper detailMapper;

    @Autowired
    private TmsOrderMapper orderMapper;

    @Autowired
    private TmsCarrierMapper carrierMapper;

    @Autowired
    private TmsDriverMapper driverMapper;

    @Autowired
    private TmsVehicleMapper vehicleMapper;

    @Autowired
    private TmsPodRecordMapper podMapper;

    @Autowired
    private ITmsShipmentLogService shipmentLogService;

    @Override
    @DataScope(deptAlias = "u", userAlias = "u", permission = "tms:shipment:list")
    public List<TmsShipment> selectShipmentList(TmsShipment tmsShipment)
    {
        return shipmentMapper.selectShipmentList(tmsShipment);
    }

    @Override
    public ShipmentDetailVo selectShipmentDetail(Long shipmentId)
    {
        TmsShipment shipment = shipmentMapper.selectShipmentById(shipmentId);
        if (shipment == null || "2".equals(shipment.getDelFlag()))
        {
            throw new ServiceException("运单不存在或已被删除");
        }
        return buildDetailVo(shipment);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public TmsShipment createByOrders(ShipmentCreateDto dto, String operator)
    {
        if (dto == null || StringUtils.isNull(dto.getCarrierId()))
        {
            throw new ServiceException("请选择承运商");
        }
        if (dto.getItems() == null || dto.getItems().isEmpty())
        {
            throw new ServiceException("请至少选择一条订单明细进行配载");
        }
        TmsCarrier carrier = carrierMapper.selectCarrierById(dto.getCarrierId());
        if (carrier == null || "2".equals(carrier.getDelFlag()))
        {
            throw new ServiceException("承运商不存在或已被删除");
        }
        if (!UserConstants.NORMAL.equals(carrier.getStatus()))
        {
            throw new ServiceException("承运商已停用，不能建单");
        }

        List<TmsShipmentLoad> loads = new ArrayList<TmsShipmentLoad>();
        Set<Long> orderIds = new LinkedHashSet<Long>();
        BigDecimal totalQty = BigDecimal.ZERO;

        for (ShipmentCreateDto.LoadItem item : dto.getItems())
        {
            if (item == null || StringUtils.isNull(item.getOrderDetailId()))
            {
                throw new ServiceException("配载明细缺少订单明细ID");
            }
            BigDecimal qty = item.getLoadQty();
            if (qty == null || qty.compareTo(BigDecimal.ZERO) <= 0)
            {
                throw new ServiceException("配载数量必须大于 0");
            }
            TmsOrderDetail detail = detailMapper.selectDetailById(item.getOrderDetailId());
            if (detail == null)
            {
                throw new ServiceException("订单明细不存在，可能已被删除");
            }
            if (item.getOrderId() != null && !item.getOrderId().equals(detail.getOrderId()))
            {
                throw new ServiceException("订单明细与订单不匹配，请刷新后重试");
            }
            // 原子累加：余量不足或并发抢占时返回 0
            int affected = detailMapper.increaseDispatchedQty(detail.getDetailId(), qty, detail.getOrderId());
            if (affected == 0)
            {
                BigDecimal remain = detail.getRemainQty() == null
                        ? detail.getPlanQty().subtract(detail.getDispatchedQty() == null ? BigDecimal.ZERO : detail.getDispatchedQty())
                        : detail.getRemainQty();
                throw new ServiceException("货品【" + detail.getGoodsName() + "】剩余可配载数量不足（剩余 " + remain.stripTrailingZeros().toPlainString()
                        + " " + detail.getUnit() + "），请刷新后重试");
            }

            TmsShipmentLoad load = new TmsShipmentLoad();
            load.setOrderId(detail.getOrderId());
            load.setOrderDetailId(detail.getDetailId());
            load.setOrderNo(detail.getOrderNo());
            load.setGoodsName(detail.getGoodsName());
            load.setPackageType(detail.getPackageType());
            load.setLoadQty(qty);
            load.setUnit(detail.getUnit());
            loads.add(load);

            orderIds.add(detail.getOrderId());
            totalQty = totalQty.add(qty);
        }

        TmsShipment shipment = new TmsShipment();
        shipment.setShipmentNo(generateShipmentNo());
        shipment.setCarrierId(dto.getCarrierId());
        shipment.setTransportType(StringUtils.isEmpty(dto.getTransportType()) ? "整车" : dto.getTransportType());
        shipment.setPlanShipQty(totalQty);
        shipment.setPlanTotalWeight(dto.getPlanTotalWeight() != null
                && dto.getPlanTotalWeight().compareTo(java.math.BigDecimal.ZERO) > 0
                ? dto.getPlanTotalWeight() : null);
        shipment.setStatus("20");
        shipment.setRemark(dto.getRemark());
        shipment.setCreateBy(operator);
        shipmentMapper.insertShipment(shipment);

        for (TmsShipmentLoad load : loads)
        {
            load.setShipmentId(shipment.getShipmentId());
        }
        loadMapper.batchInsertLoad(loads);

        // 订单调度状态回算
        for (Long orderId : orderIds)
        {
            orderMapper.refreshDispatchStatus(orderId);
        }

        // 流转日志：建单即进入待提货(20)，fromStatus 为空表示"无前置状态"
        TmsShipmentLoad firstLoad = loads.get(0);
        java.math.BigDecimal totalLoadQty = java.math.BigDecimal.ZERO;
        java.util.LinkedHashSet<String> orderNos = new java.util.LinkedHashSet<String>();
        for (TmsShipmentLoad item : loads)
        {
            if (item.getLoadQty() != null)
            {
                totalLoadQty = totalLoadQty.add(item.getLoadQty());
            }
            if (item.getOrderNo() != null)
            {
                orderNos.add(item.getOrderNo());
            }
        }
        String orderDesc = orderNos.size() > 1
                ? "由订单 " + safeText(firstLoad.getOrderNo()) + " 等 " + orderNos.size() + " 个订单"
                : "由订单 " + safeText(firstLoad.getOrderNo());
        shipmentLogService.record(shipment.getShipmentId(), shipment.getShipmentNo(), "create", null, "20",
                orderDesc + " 创建运单，共 " + loads.size() + " 项货品、载货 " + qtyText(totalLoadQty)
                        + "，计划总量 " + qtyText(shipment.getPlanShipQty()),
                TmsSecurityUtils.getOperator());

        shipment.setLoadList(loads);
        return shipment;
    }

    /**
     * 管理端修改运单：字段白名单 + 状态校验。
     * 只允许改 transportType / planTotalWeight / remark，其余（承运商归属、计划数量、
     * 派车快照、状态机字段）一律不透传；已提货运单不允许改基础信息。
     */
    @Override
    public int updateShipment(TmsShipment form)
    {
        if (form == null || StringUtils.isNull(form.getShipmentId()))
        {
            throw new ServiceException("运单不存在或已被删除");
        }
        TmsShipment old = shipmentMapper.selectShipmentById(form.getShipmentId());
        if (old == null || "2".equals(old.getDelFlag()))
        {
            throw new ServiceException("运单不存在或已被删除");
        }
        if (!"20".equals(old.getStatus()))
        {
            throw new ServiceException("运单已提货，不允许修改基础信息");
        }
        // 只把白名单字段复制到新对象，客户端传来的其它字段直接丢弃
        TmsShipment update = new TmsShipment();
        update.setShipmentId(old.getShipmentId());
        update.setTransportType(form.getTransportType());
        update.setPlanTotalWeight(form.getPlanTotalWeight());
        update.setRemark(form.getRemark());
        update.setUpdateBy(TmsSecurityUtils.getOperator());
        // 落库语句自带 status = '20' 前置条件：校验与更新之间若被提货，这里命中 0 行必须报错，
        // 不能静默返回 0 让调用方以为修改成功。
        int rows = shipmentMapper.updateShipment(update);
        if (rows == 0)
        {
            throw new ServiceException("运单状态已变更（可能刚被提货），请刷新后重试");
        }
        return rows;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int deleteShipmentByIds(Long[] shipmentIds)
    {
        Set<Long> orderIds = new LinkedHashSet<Long>();
        int candidates = 0;
        for (Long shipmentId : shipmentIds)
        {
            TmsShipment shipment = shipmentMapper.selectShipmentById(shipmentId);
            if (shipment == null || "2".equals(shipment.getDelFlag()))
            {
                continue;
            }
            if (!"20".equals(shipment.getStatus()))
            {
                throw new ServiceException("运单【" + shipment.getShipmentNo() + "】已提货，不允许删除");
            }
            if (shipment.getDriverId() != null)
            {
                throw new ServiceException("运单【" + shipment.getShipmentNo() + "】已录入派车信息，不允许删除");
            }
            candidates++;
            List<TmsShipmentLoad> loads = loadMapper.selectLoadListByShipmentId(shipmentId);
            for (TmsShipmentLoad load : loads)
            {
                detailMapper.decreaseDispatchedQty(load.getOrderDetailId(), load.getLoadQty());
                orderIds.add(load.getOrderId());
            }
            loadMapper.deleteLoadByShipmentIds(new Long[] { shipmentId });
        }
        if (candidates == 0)
        {
            return 0;
        }
        int rows = shipmentMapper.deleteShipmentByIds(shipmentIds);
        if (rows < candidates)
        {
            // 有运单在校验之后被提货（delete 自带 status='20' 条件命中不到），整单回滚，
            // 已回退的配载数量也随之撤销，避免"删除成功但货已提走"的脏数据。
            throw new ServiceException("部分运单状态已变更（可能刚被提货），本次删除已取消，请刷新后重试");
        }
        for (Long orderId : orderIds)
        {
            orderMapper.refreshDispatchStatus(orderId);
        }
        return rows;
    }

    @Override
    public List<TmsShipment> selectCarrierShipmentList(Long carrierId, TmsShipment query)
    {
        TmsShipment condition = query == null ? new TmsShipment() : query;
        // 数据隔离红线：承运商端强制按登录承运商过滤
        condition.setCarrierId(carrierId);
        List<TmsShipment> list = shipmentMapper.selectShipmentList(condition);
        for (TmsShipment shipment : list)
        {
            shipment.setLoadList(loadMapper.selectLoadListByShipmentId(shipment.getShipmentId()));
            enrichShipmentRoutes(shipment);
        }
        return list;
    }

    /** 汇总运单关联订单的起运地、目的地与内部单号（供承运商 App 卡片与详情展示） */
    private void enrichShipmentRoutes(TmsShipment shipment)
    {
        if (shipment == null)
        {
            return;
        }
        List<TmsShipmentLoad> loads = shipment.getLoadList();
        if (loads == null)
        {
            loads = loadMapper.selectLoadListByShipmentId(shipment.getShipmentId());
            shipment.setLoadList(loads);
        }
        if (loads == null || loads.isEmpty())
        {
            return;
        }
        Set<Long> orderIds = new LinkedHashSet<Long>();
        List<String> orderNos = new ArrayList<String>();
        for (TmsShipmentLoad ld : loads)
        {
            if (ld.getOrderId() != null)
            {
                orderIds.add(ld.getOrderId());
            }
            if (StringUtils.isNotEmpty(ld.getOrderNo()) && !orderNos.contains(ld.getOrderNo()))
            {
                orderNos.add(ld.getOrderNo());
            }
        }
        List<String> origins = new ArrayList<String>();
        List<String> dests = new ArrayList<String>();
        for (Long orderId : orderIds)
        {
            try
            {
                com.ruoyi.tms.domain.TmsOrder ord = orderMapper.selectOrderById(orderId);
                if (ord == null)
                {
                    continue;
                }
                if (StringUtils.isNotEmpty(ord.getOrderNo()) && !orderNos.contains(ord.getOrderNo()))
                {
                    orderNos.add(ord.getOrderNo());
                }
                String origin = joinRoute(ord.getShipProvince(), ord.getShipCity(), ord.getShipDistrict(), ord.getShipAddress());
                if (StringUtils.isEmpty(origin))
                {
                    origin = ord.getRawAddress();
                }
                String dest = joinRoute(ord.getRecvProvince(), ord.getRecvCity(), ord.getRecvDistrict(), ord.getRecvAddress());
                if (StringUtils.isNotEmpty(origin) && !origins.contains(origin))
                {
                    origins.add(origin);
                }
                if (StringUtils.isNotEmpty(dest) && !dests.contains(dest))
                {
                    dests.add(dest);
                }
            }
            catch (Exception ignored)
            {
                // 地址汇总失败不影响运单主信息查询
            }
        }
        shipment.setOriginAddress(StringUtils.join(origins.toArray(new String[0]), "；"));
        shipment.setDestAddress(StringUtils.join(dests.toArray(new String[0]), "；"));
        shipment.setOrderNos(StringUtils.join(orderNos.toArray(new String[0]), " / "));
    }

    private String joinRoute(String p, String c, String d, String addr)
    {
        StringBuilder sb = new StringBuilder();
        if (StringUtils.isNotEmpty(p)) sb.append(p);
        if (StringUtils.isNotEmpty(c) && (StringUtils.isEmpty(p) || !p.contains(c))) sb.append(c);
        if (StringUtils.isNotEmpty(d)) sb.append(d);
        if (StringUtils.isNotEmpty(addr)) sb.append(addr);
        return sb.toString();
    }

    @Override
    public ShipmentDetailVo selectCarrierShipmentDetail(Long carrierId, Long shipmentId)
    {
        TmsShipment shipment = shipmentMapper.selectShipmentById(shipmentId);
        if (shipment == null || "2".equals(shipment.getDelFlag()))
        {
            throw new ServiceException("运单不存在或已被删除");
        }
        if (!carrierId.equals(shipment.getCarrierId()))
        {
            throw new ServiceException("无权查看该运单");
        }
        return buildDetailVo(shipment);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int assignShipment(Long carrierId, Long shipmentId, Long driverId, Long vehicleId, String operator)
    {
        TmsShipment shipment = shipmentMapper.selectShipmentById(shipmentId);
        if (shipment == null || "2".equals(shipment.getDelFlag()))
        {
            throw new ServiceException("运单不存在或已被删除");
        }
        if (!carrierId.equals(shipment.getCarrierId()))
        {
            throw new ServiceException("无权操作该运单");
        }
        if (!"20".equals(shipment.getStatus()))
        {
            throw new ServiceException("运单当前状态不是待提货，不能录入派车信息");
        }
        if (StringUtils.isNull(driverId))
        {
            throw new ServiceException("请选择驾驶员");
        }
        TmsDriver driver = driverMapper.selectDriverById(driverId);
        if (driver == null || "2".equals(driver.getDelFlag()))
        {
            throw new ServiceException("驾驶员不存在或已被删除");
        }
        if (!carrierId.equals(driver.getCarrierId()))
        {
            throw new ServiceException("只能选择本承运商的驾驶员");
        }
        if (!UserConstants.NORMAL.equals(driver.getStatus()))
        {
            throw new ServiceException("驾驶员已停用，不能派车");
        }

        Long finalVehicleId = vehicleId == null ? driver.getDefaultVehicleId() : vehicleId;
        if (StringUtils.isNull(finalVehicleId))
        {
            throw new ServiceException("请选择车辆");
        }
        TmsVehicle vehicle = vehicleMapper.selectVehicleById(finalVehicleId);
        if (vehicle == null || "2".equals(vehicle.getDelFlag()))
        {
            throw new ServiceException("车辆不存在或已被删除");
        }
        if (!carrierId.equals(vehicle.getCarrierId()))
        {
            throw new ServiceException("只能选择本承运商的车辆");
        }
        if (!UserConstants.NORMAL.equals(vehicle.getStatus()))
        {
            throw new ServiceException("车辆已停用，不能派车");
        }

        // 幂等：重复提交相同司机/车辆直接成功
        if (driverId.equals(shipment.getDriverId()) && finalVehicleId.equals(shipment.getVehicleId()))
        {
            return 1;
        }

        // 服务端生成快照，客户端传入的任何快照字段都不参与
        TmsShipment update = new TmsShipment();
        update.setShipmentId(shipmentId);
        update.setDriverId(driver.getDriverId());
        update.setDriverName(driver.getDriverName());
        update.setDriverPhone(driver.getPhone());
        update.setDriverIdCard(driver.getIdCard());
        update.setDriverLicenseNo(driver.getLicenseNo());
        update.setVehicleId(vehicle.getVehicleId());
        update.setPlateNo(vehicle.getPlateNo());
        update.setVehicleType(vehicle.getVehicleType());
        update.setUpdateBy(operator);
        // 专用条件更新：where shipment_id = ? and status = '20' and del_flag = '0'
        // 0 行即表示读取状态后被并发改变（司机同时点了提货 / 运单被删除），整单失败避免写脏快照
        int rows = shipmentMapper.updateAssignInfo(update);
        if (rows == 0)
        {
            throw new ServiceException("运单状态已变更，请刷新后重试");
        }
        // 状态 20 -> 20：只写入派车快照，状态不变；幂等（上述提前 return）不记录
        shipmentLogService.record(shipmentId, shipment.getShipmentNo(), "assign", "20", "20",
                "录入派车信息：司机" + safeText(driver.getDriverName()) + "(" + safeText(driver.getPhone())
                        + ")，车辆" + safeText(vehicle.getPlateNo()) + "，司机电话" + safeText(driver.getPhone()),
                TmsSecurityUtils.getOperator());
        return rows;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int pickupShipment(Long carrierId, Long shipmentId, Date shipTime, String companyPodNo, String pickupPhoto,
            String operator)
    {
        return pickupShipment(carrierId, shipmentId, shipTime, companyPodNo, pickupPhoto, null, operator);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int pickupShipment(Long carrierId, Long shipmentId, Date shipTime, String companyPodNo, String pickupPhoto,
            java.math.BigDecimal planShipQty, String operator)
    {
        if (planShipQty != null && planShipQty.compareTo(java.math.BigDecimal.ZERO) <= 0)
        {
            throw new ServiceException("计划发货量必须大于 0");
        }
        TmsShipment shipment = shipmentMapper.selectShipmentById(shipmentId);
        if (shipment == null || "2".equals(shipment.getDelFlag()))
        {
            throw new ServiceException("运单不存在或已被删除");
        }
        if (!carrierId.equals(shipment.getCarrierId()))
        {
            throw new ServiceException("无权操作该运单");
        }
        if (!"20".equals(shipment.getStatus()))
        {
            throw new ServiceException("运单当前状态不是待提货，不能重复提货");
        }
        Date finalShipTime = shipTime == null ? new Date() : shipTime;
        // 一条 SQL 原子完成：状态 20 -> 30 + 提货时间 + 磅单号 + 提货照片（后两者非空才覆盖）
        int affected = shipmentMapper.updateToTransporting(shipmentId, finalShipTime, companyPodNo, pickupPhoto,
                planShipQty, operator);
        if (affected == 0)
        {
            throw new ServiceException("运单状态已变更，请刷新后重试");
        }
        // 状态机已原子完成 20 -> 30，此处只补审计留痕
        shipmentLogService.record(shipmentId, shipment.getShipmentNo(), "pickup", "20", "30",
                "提货确认：发货时间" + DateUtils.parseDateToStr(DateUtils.YYYY_MM_DD_HH_MM_SS, finalShipTime)
                        + "，公司磅单号" + safeText(companyPodNo),
                TmsSecurityUtils.getOperator());
        return affected;
    }

    @Override
    public int acceptShipment(Long carrierId, Long shipmentId, String operator)
    {
        TmsShipment shipment = shipmentMapper.selectShipmentById(shipmentId);
        if (shipment == null || "2".equals(shipment.getDelFlag()))
        {
            throw new ServiceException("运单不存在或已被删除");
        }
        if (!carrierId.equals(shipment.getCarrierId()))
        {
            throw new ServiceException("无权操作该运单");
        }
        if ("20".equals(shipment.getStatus()) || "30".equals(shipment.getStatus()) || "40".equals(shipment.getStatus()))
        {
            // 新版本建单后直接进入待提货，接单动作对当前状态为幂等空操作
            return 1;
        }
        if (!"10".equals(shipment.getStatus()))
        {
            throw new ServiceException("当前运单状态不支持接单");
        }
        int affected = shipmentMapper.updateStatus(shipmentId, "10", "20", operator);
        if (affected == 0)
        {
            throw new ServiceException("运单状态已变更，请刷新后重试");
        }
        // 只有真正发生 10 -> 20 才留痕（上面的幂等空操作分支不记录）
        shipmentLogService.record(shipmentId, shipment.getShipmentNo(), "accept", "10", "20", "承运商接单",
                TmsSecurityUtils.getOperator());
        return affected;
    }

    /**
     * 组装运单详情（含配载明细、回单、按状态计算的可操作按钮）
     */
    private ShipmentDetailVo buildDetailVo(TmsShipment shipment)
    {
        enrichShipmentRoutes(shipment);
        ShipmentDetailVo vo = new ShipmentDetailVo();
        vo.setShipment(shipment);
        vo.setCarrierName(shipment.getCarrierName());
        vo.setLoadList(loadMapper.selectLoadListByShipmentId(shipment.getShipmentId()));
        TmsPodRecord pod = podMapper.selectPodByShipmentId(shipment.getShipmentId());
        vo.setPod(pod);

        List<String> actions = new ArrayList<String>();
        if ("20".equals(shipment.getStatus()))
        {
            actions.add("accept");
            actions.add("assign");
            actions.add("pickup");
        }
        else if ("10".equals(shipment.getStatus()))
        {
            actions.add("accept");
        }
        else if ("30".equals(shipment.getStatus()))
        {
            if (pod == null || "2".equals(pod.getAuditStatus()))
            {
                actions.add("pod");
            }
        }
        vo.setActions(actions);
        return vo;
    }

    @Override
    public List<TmsShipmentLog> selectTimeline(Long shipmentId)
    {
        TmsShipment shipment = shipmentMapper.selectShipmentById(shipmentId);
        if (shipment == null || "2".equals(shipment.getDelFlag()))
        {
            throw new ServiceException("运单不存在或已被删除");
        }
        return shipmentLogService.selectByShipmentId(shipmentId);
    }

    /**
     * 运单号：YS + yyMMddHHmmss + 3 位序列
     */
    private String generateShipmentNo()
    {
        return SHIPMENT_NO_PREFIX + DateUtils.dateTimeNow("yyMMddHHmmss")
                + String.format("%03d", Math.abs(SEQ.incrementAndGet()) % 1000);
    }

    /**
     * 数量文案：去掉无意义的尾随 0，避免日志里出现 "10.000"
     */
    private String qtyText(BigDecimal qty)
    {
        return qty == null ? "0" : qty.stripTrailingZeros().toPlainString();
    }

    /**
     * 快照字段判空，避免日志正文出现 "null"
     */
    private String safeText(String value)
    {
        return StringUtils.isEmpty(value) ? "-" : value;
    }
}
