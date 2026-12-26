package com.ruoyi.tms.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.ruoyi.tms.domain.TmsOrder;
import com.ruoyi.tms.domain.TmsOrderDetail;

/**
 * 订单 数据层
 *
 * @author ruoyi
 */
public interface TmsOrderMapper
{
    TmsOrder selectOrderById(Long orderId);

    List<TmsOrder> selectOrderList(TmsOrder tmsOrder);

    /** 可配载订单（未完全调度且存在剩余量），供建单页选择 */
    List<TmsOrder> selectDispatchableOrderList(TmsOrder tmsOrder);

    int insertOrder(TmsOrder tmsOrder);

    int updateOrder(TmsOrder tmsOrder);

    int deleteOrderByIds(Long[] orderIds);

    /** 回算并写入调度状态（0待调度/1部分调度/2完全调度） */
    int refreshDispatchStatus(Long orderId);

    /** 判断订单号是否重复 */
    int countByOrderNo(String orderNo);

    /** 订单下明细（含剩余量） */
    List<TmsOrderDetail> selectDetailListByOrderId(Long orderId);
}
