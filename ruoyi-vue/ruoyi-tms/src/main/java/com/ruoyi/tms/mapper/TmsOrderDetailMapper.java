package com.ruoyi.tms.mapper;

import java.math.BigDecimal;
import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.ruoyi.tms.domain.TmsOrderDetail;

/**
 * 订单明细 数据层
 *
 * @author ruoyi
 */
public interface TmsOrderDetailMapper
{
    TmsOrderDetail selectDetailById(Long detailId);

    List<TmsOrderDetail> selectDetailList(TmsOrderDetail tmsOrderDetail);

    int insertDetail(TmsOrderDetail detail);

    int updateDetail(TmsOrderDetail detail);

    int deleteDetailById(Long detailId);

    int deleteDetailByOrderIds(Long[] orderIds);

    /** 订单下已配载数量大于 0 的明细条数（用于"存在配载的订单/明细不可删"校验） */
    int countDispatchedDetailByOrderId(Long orderId);

    /**
     * 原子累加已配载数量：仅当剩余可配载 >= qty 时才成功，返回 0 表示被并发抢占/余量不足
     */
    int increaseDispatchedQty(@Param("detailId") Long detailId, @Param("qty") BigDecimal qty, @Param("orderId") Long orderId);

    /** 回退已配载数量（运单删除时） */
    int decreaseDispatchedQty(@Param("detailId") Long detailId, @Param("qty") BigDecimal qty);

    /** 按明细ID集合查询（含 order_no） */
    List<TmsOrderDetail> selectDetailListByIds(@Param("detailIds") List<Long> detailIds);
}
