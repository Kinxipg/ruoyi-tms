package com.ruoyi.tms.service;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import com.ruoyi.tms.domain.TmsOrder;

/**
 * 订单 服务层
 *
 * @author ruoyi
 */
public interface ITmsOrderService
{
    /** 查询订单列表（含计划/已配载数量合计） */
    List<TmsOrder> selectOrderList(TmsOrder tmsOrder);

    /** 查询订单详情（含明细） */
    TmsOrder selectOrderById(Long orderId);

    /** 查询可配载订单（未完全调度且仍有剩余量，供建单页选择） */
    List<TmsOrder> selectDispatchableOrderList(TmsOrder tmsOrder);

    /** 新增订单（含明细，自动生成订单号） */
    int insertOrder(TmsOrder tmsOrder);

    /** 修改订单（已配载明细的数量与删除受限） */
    int updateOrder(TmsOrder tmsOrder);

    /** 批量删除订单（存在已配载明细时阻止删除） */
    int deleteOrderByIds(Long[] orderIds);

    /** 回算并写入订单调度状态 */
    int refreshDispatchStatus(Long orderId);

    /** 地址智能解析：省级/市级/区县/详细地址 */
    Map<String, String> parseAddress(String address);

    /** 依据地址估算运距（公里），无法识别时返回 null */
    BigDecimal calculateDistance(String shipAddress, String recvAddress);

    /** 生成业务单号 */
    String generateOrderNo();
}
