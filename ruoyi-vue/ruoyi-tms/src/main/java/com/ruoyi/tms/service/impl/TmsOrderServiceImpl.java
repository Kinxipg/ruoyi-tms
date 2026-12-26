package com.ruoyi.tms.service.impl;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import com.ruoyi.common.annotation.DataScope;
import com.ruoyi.common.exception.ServiceException;
import com.ruoyi.common.utils.DateUtils;
import com.ruoyi.common.utils.StringUtils;
import com.ruoyi.tms.domain.TmsOrder;
import com.ruoyi.tms.domain.TmsOrderDetail;
import com.ruoyi.tms.mapper.TmsOrderDetailMapper;
import com.ruoyi.tms.mapper.TmsOrderMapper;
import com.ruoyi.tms.service.ITmsOrderService;
import com.ruoyi.tms.util.AddressUtils;
import com.ruoyi.tms.util.TmsSecurityUtils;

/**
 * 订单 服务实现
 *
 * 关键规则：
 * 1. 订单号可手工录入，留空由系统生成，必须唯一；
 * 2. 调度状态 dispatchStatus 只由系统回算，业务代码永不接受前端传值；
 * 3. 已产生配载的明细不允许删除、不允许把计划数量改到小于已配载数量。
 *
 * @author ruoyi
 */
@Service
public class TmsOrderServiceImpl implements ITmsOrderService
{
    /** 订单号前缀 */
    private static final String ORDER_NO_PREFIX = "TMS";

    private static final AtomicInteger SEQ = new AtomicInteger(0);

    @Autowired
    private TmsOrderMapper orderMapper;

    @Autowired
    private TmsOrderDetailMapper detailMapper;

    @Override
    @DataScope(deptAlias = "u", userAlias = "u", permission = "tms:order:list")
    public List<TmsOrder> selectOrderList(TmsOrder tmsOrder)
    {
        List<TmsOrder> list = orderMapper.selectOrderList(tmsOrder);
        if (list != null && !list.isEmpty())
        {
            for (TmsOrder order : list)
            {
                order.setOrderDetailList(orderMapper.selectDetailListByOrderId(order.getOrderId()));
            }
        }
        return list;
    }

    @Override
    public TmsOrder selectOrderById(Long orderId)
    {
        TmsOrder order = orderMapper.selectOrderById(orderId);
        if (order != null)
        {
            order.setOrderDetailList(orderMapper.selectDetailListByOrderId(orderId));
        }
        return order;
    }

    @Override
    @DataScope(deptAlias = "u", userAlias = "u", permission = "tms:order:list")
    public List<TmsOrder> selectDispatchableOrderList(TmsOrder tmsOrder)
    {
        List<TmsOrder> list = orderMapper.selectDispatchableOrderList(tmsOrder);
        // 建单页需要直接展示每条明细的剩余量
        for (TmsOrder order : list)
        {
            order.setOrderDetailList(orderMapper.selectDetailListByOrderId(order.getOrderId()));
        }
        return list;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int insertOrder(TmsOrder tmsOrder)
    {
        // PRD 4.2：内部单号由服务端自动生成（新增只读）；来源类型按创建来源固定为手工录入 0
        tmsOrder.setOrderNo(generateUniqueOrderNo());
        tmsOrder.setSourceType("0");
        normalizeOrderFields(tmsOrder, null);
        validateOrder(tmsOrder, true);
        tmsOrder.setDispatchStatus("0");
        if (tmsOrder.getDistanceKm() == null)
        {
            BigDecimal estimate = AddressUtils.estimateDistance(
                    StringUtils.isNotEmpty(tmsOrder.getShipAddress()) ? tmsOrder.getShipAddress() : tmsOrder.getRawAddress(),
                    (StringUtils.isNotEmpty(tmsOrder.getRecvAddress()) ? tmsOrder.getRecvAddress()
                            : (tmsOrder.getRecvProvince() + tmsOrder.getRecvCity() + (tmsOrder.getRecvDistrict() == null ? "" : tmsOrder.getRecvDistrict()))));
            tmsOrder.setDistanceKm(estimate == null ? BigDecimal.ZERO : estimate);
        }
        tmsOrder.setCreateBy(TmsSecurityUtils.getOperator());
        int rows = orderMapper.insertOrder(tmsOrder);

        for (TmsOrderDetail detail : tmsOrder.getOrderDetailList())
        {
            detail.setOrderId(tmsOrder.getOrderId());
            detail.setDispatchedQty(BigDecimal.ZERO);
            fillDetailDefaults(detail, tmsOrder.getOrderNo());
            detail.setCreateBy(tmsOrder.getCreateBy());
            detailMapper.insertDetail(detail);
        }
        // O-11：回查落库结果，把 create_time / update_time 带回给调用方，
        // 避免前端插入后读到的 createTime 为 null（要等下一次列表刷新才对）
        TmsOrder saved = orderMapper.selectOrderById(tmsOrder.getOrderId());
        if (saved != null)
        {
            tmsOrder.setCreateTime(saved.getCreateTime());
            tmsOrder.setUpdateTime(saved.getUpdateTime());
        }
        return rows;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int updateOrder(TmsOrder tmsOrder)
    {
        TmsOrder old = orderMapper.selectOrderById(tmsOrder.getOrderId());
        if (old == null)
        {
            throw new ServiceException("订单不存在或已被删除");
        }
        // PRD：内部单号与来源类型修改时只读，由系统保留原值
        tmsOrder.setOrderNo(old.getOrderNo());
        tmsOrder.setSourceType(old.getSourceType());
        tmsOrder.setDispatchStatus(old.getDispatchStatus());
        normalizeOrderFields(tmsOrder, old);
        validateOrder(tmsOrder, false);
        tmsOrder.setUpdateBy(TmsSecurityUtils.getOperator());
        int rows = orderMapper.updateOrder(tmsOrder);

        List<TmsOrderDetail> submitDetails = tmsOrder.getOrderDetailList();
        if (submitDetails != null)
        {
            List<TmsOrderDetail> oldDetails = orderMapper.selectDetailListByOrderId(tmsOrder.getOrderId());
            Map<Long, TmsOrderDetail> oldMap = new LinkedHashMap<Long, TmsOrderDetail>();
            for (TmsOrderDetail detail : oldDetails)
            {
                oldMap.put(detail.getDetailId(), detail);
            }
            List<Long> submitIds = new ArrayList<Long>();
            for (TmsOrderDetail detail : submitDetails)
            {
                if (detail.getDetailId() != null)
                {
                    submitIds.add(detail.getDetailId());
                }
            }
            // 已配载的明细不得删除，也不得把计划数量改小于已配载数量
            for (TmsOrderDetail detail : oldDetails)
            {
                BigDecimal dispatched = detail.getDispatchedQty() == null ? BigDecimal.ZERO : detail.getDispatchedQty();
                if (!submitIds.contains(detail.getDetailId()) && dispatched.compareTo(BigDecimal.ZERO) > 0)
                {
                    throw new ServiceException("货品【" + detail.getGoodsName() + "】已产生配载，不能删除该明细");
                }
            }
            for (TmsOrderDetail detail : submitDetails)
            {
                fillDetailDefaults(detail, tmsOrder.getOrderNo());
                validateDetail(detail);
                detail.setOrderId(tmsOrder.getOrderId());
                if (detail.getDetailId() != null && oldMap.containsKey(detail.getDetailId()))
                {
                    TmsOrderDetail oldDetail = oldMap.get(detail.getDetailId());
                    BigDecimal dispatched = oldDetail.getDispatchedQty() == null ? BigDecimal.ZERO
                            : oldDetail.getDispatchedQty();
                    if (detail.getPlanQty().compareTo(dispatched) < 0)
                    {
                        throw new ServiceException("货品【" + detail.getGoodsName() + "】计划数量不能小于已配载数量 " + dispatched);
                    }
                    detail.setUpdateBy(tmsOrder.getUpdateBy());
                    detailMapper.updateDetail(detail);
                }
                else
                {
                    detail.setDispatchedQty(BigDecimal.ZERO);
                    detail.setCreateBy(tmsOrder.getUpdateBy());
                    detailMapper.insertDetail(detail);
                }
            }
            // 删除本次未提交且未配载的明细
            for (TmsOrderDetail detail : oldDetails)
            {
                BigDecimal dispatched = detail.getDispatchedQty() == null ? BigDecimal.ZERO : detail.getDispatchedQty();
                if (!submitIds.contains(detail.getDetailId()) && dispatched.compareTo(BigDecimal.ZERO) == 0)
                {
                    detailMapper.deleteDetailById(detail.getDetailId());
                }
            }
            orderMapper.refreshDispatchStatus(tmsOrder.getOrderId());
        }
        return rows;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int deleteOrderByIds(Long[] orderIds)
    {
        for (Long orderId : orderIds)
        {
            TmsOrder order = orderMapper.selectOrderById(orderId);
            if (order == null)
            {
                continue;
            }
            if (detailMapper.countDispatchedDetailByOrderId(orderId) > 0)
            {
                throw new ServiceException("订单【" + order.getOrderNo() + "】已存在配载记录，不允许删除，请先删除相关运单");
            }
        }
        detailMapper.deleteDetailByOrderIds(orderIds);
        return orderMapper.deleteOrderByIds(orderIds);
    }

    @Override
    public int refreshDispatchStatus(Long orderId)
    {
        return orderMapper.refreshDispatchStatus(orderId);
    }

    @Override
    public Map<String, String> parseAddress(String address)
    {
        Map<String, String> result = new HashMap<String, String>();
        Map<String, String> parsed = AddressUtils.parse(address);
        result.put("province", parsed.get("province"));
        result.put("city", parsed.get("city"));
        result.put("district", parsed.get("district"));
        result.put("detail", parsed.get("detail"));
        return result;
    }

    @Override
    public BigDecimal calculateDistance(String shipAddress, String recvAddress)
    {
        if (StringUtils.isEmpty(shipAddress) || StringUtils.isEmpty(recvAddress))
        {
            throw new ServiceException("发货地址与收货地址不能为空");
        }
        BigDecimal distance = AddressUtils.estimateDistance(shipAddress, recvAddress);
        if (distance == null)
        {
            throw new ServiceException("地址无法识别，未能自动计算运距，请手工填写");
        }
        return distance;
    }

    @Override
    public String generateOrderNo()
    {
        return generateUniqueOrderNo();
    }

    /**
     * 生成唯一订单号：TMS + yyMMddHHmmss + 3 位序列
     */
    private String generateUniqueOrderNo()
    {
        for (int i = 0; i < 20; i++)
        {
            String candidate = ORDER_NO_PREFIX + DateUtils.dateTimeNow("yyMMddHHmmss")
                    + String.format("%03d", Math.abs(SEQ.incrementAndGet()) % 1000);
            if (orderMapper.countByOrderNo(candidate) == 0)
            {
                return candidate;
            }
        }
        throw new ServiceException("订单号生成失败，请稍后重试");
    }

    /**
     * 原始地址解析回填省市区与装货明细；目的省市区可由完整收货地址补齐；明细单位默认吨。
     */
    private void normalizeOrderFields(TmsOrder order, TmsOrder old)
    {
        if (StringUtils.isEmpty(order.getRawAddress()))
        {
            order.setRawAddress(StringUtils.isNotEmpty(order.getShipAddress()) ? order.getShipAddress()
                    : (old != null ? old.getRawAddress() : null));
        }
        if (StringUtils.isNotEmpty(order.getRawAddress()))
        {
            Map<String, String> parsed = AddressUtils.parse(order.getRawAddress());
            if (StringUtils.isEmpty(order.getShipProvince())) order.setShipProvince(parsed.get("province"));
            if (StringUtils.isEmpty(order.getShipCity())) order.setShipCity(parsed.get("city"));
            if (StringUtils.isEmpty(order.getShipDistrict())) order.setShipDistrict(parsed.get("district"));
            String shipDetail = parsed.get("detail");
            if (StringUtils.isEmpty(order.getShipAddress()))
            {
                order.setShipAddress(shipDetail);
            }
            else if (StringUtils.isNotEmpty(shipDetail)
                    && ((parsed.get("province") != null && order.getShipAddress().startsWith(parsed.get("province")))
                        || (parsed.get("city") != null && order.getShipAddress().startsWith(parsed.get("city")))))
            {
                order.setShipAddress(shipDetail);
            }
        }
        if (StringUtils.isNotEmpty(order.getRecvAddress()))
        {
            Map<String, String> recvParsed = AddressUtils.parse(order.getRecvAddress());
            if (StringUtils.isEmpty(order.getRecvProvince())) order.setRecvProvince(recvParsed.get("province"));
            if (StringUtils.isEmpty(order.getRecvCity())) order.setRecvCity(recvParsed.get("city"));
            if (StringUtils.isEmpty(order.getRecvDistrict())) order.setRecvDistrict(recvParsed.get("district"));
            String recvDetail = recvParsed.get("detail");
            if (StringUtils.isNotEmpty(recvDetail)
                    && ((recvParsed.get("province") != null && order.getRecvAddress().startsWith(recvParsed.get("province")))
                        || (recvParsed.get("city") != null && order.getRecvAddress().startsWith(recvParsed.get("city")))))
            {
                order.setRecvAddress(recvDetail);
            }
        }
        if (order.getOrderDetailList() != null)
        {
            for (TmsOrderDetail detail : order.getOrderDetailList())
            {
                fillDetailDefaults(detail, order.getOrderNo());
            }
        }
    }

    private void fillDetailDefaults(TmsOrderDetail detail, String orderNo)
    {
        if (StringUtils.isEmpty(detail.getUnit()))
        {
            detail.setUnit("吨");
        }
        if (StringUtils.isEmpty(detail.getPackageType()))
        {
            detail.setPackageType("散装");
        }
        if (StringUtils.isEmpty(detail.getMaterialCode()))
        {
            String suffix = orderNo == null ? "" : orderNo.replaceAll("[^0-9]", "");
            if (suffix.length() > 6) suffix = suffix.substring(suffix.length() - 6);
            detail.setMaterialCode("M" + (suffix.isEmpty() ? String.valueOf(System.currentTimeMillis() % 1000000L) : suffix)
                    + String.format("%03d", Math.abs(SEQ.incrementAndGet()) % 1000));
        }
    }

    private void validateOrder(TmsOrder order, boolean creating)
    {
        if (StringUtils.isEmpty(order.getCustomerName()))
        {
            throw new ServiceException("结算客户名称不能为空");
        }
        if (StringUtils.isEmpty(order.getRawAddress()))
        {
            throw new ServiceException("原始地址不能为空");
        }
        if (StringUtils.isEmpty(order.getRecvProvince()))
        {
            throw new ServiceException("目的省不能为空");
        }
        if (StringUtils.isEmpty(order.getRecvCity()))
        {
            throw new ServiceException("目的市不能为空");
        }
        if (order.getOrderDetailList() == null || order.getOrderDetailList().isEmpty())
        {
            throw new ServiceException("订单明细不能为空，至少录入一条货物信息");
        }
        if (StringUtils.isNotEmpty(order.getContactPhone()) && !order.getContactPhone().matches("^1[3-9]\\d{9}$")
                && !order.getContactPhone().matches("^0\\d{2,3}-?\\d{7,8}$"))
        {
            throw new ServiceException("联系电话格式不正确，应为 11 位手机号或座机号");
        }
        if (StringUtils.isNotEmpty(order.getCostDept())
                && !java.util.Arrays.asList("销售", "研发", "项目").contains(order.getCostDept()))
        {
            throw new ServiceException("费用部门必须是 销售/研发/项目 之一");
        }
        for (TmsOrderDetail detail : order.getOrderDetailList())
        {
            validateDetail(detail);
        }
    }

    private void validateDetail(TmsOrderDetail detail)
    {
        if (StringUtils.isEmpty(detail.getGoodsName()))
        {
            throw new ServiceException("货品名称不能为空");
        }
        if (StringUtils.isEmpty(detail.getPackageType()))
        {
            throw new ServiceException("包装类型不能为空");
        }
        if (detail.getPlanQty() == null || detail.getPlanQty().compareTo(BigDecimal.ZERO) <= 0)
        {
            throw new ServiceException("计划数量必须大于 0");
        }
        if (StringUtils.isEmpty(detail.getUnit()))
        {
            throw new ServiceException("单位不能为空");
        }
    }
}
