import request from '@/utils/request'

// 查询运单列表
export function listShipment(query) {
  return request({
    url: '/tms/shipment/list',
    method: 'get',
    params: query
  })
}

// 查询运单详细（含配载明细、回单）
export function getShipment(shipmentId) {
  return request({
    url: '/tms/shipment/' + shipmentId,
    method: 'get'
  })
}

// 查询运单流转时间轴（创建/接单/派车/提货/回单/审核）
export function getShipmentTimeline(shipmentId) {
  return request({
    url: '/tms/shipment/' + shipmentId + '/timeline',
    method: 'get'
  })
}

// 按订单明细建单
export function createByOrders(data) {
  return request({
    url: '/tms/shipment/createByOrders',
    method: 'post',
    data: data
  })
}

// 修改运单（运输类型、计划重量、备注）
export function updateShipment(data) {
  return request({
    url: '/tms/shipment',
    method: 'put',
    data: data
  })
}

// 删除运单
export function delShipment(shipmentId) {
  return request({
    url: '/tms/shipment/' + shipmentId,
    method: 'delete'
  })
}
