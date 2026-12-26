import request from '@/utils/request'

// 查询订单列表（含明细分页）
export function listOrder(query) {
  return request({
    url: '/tms/order/list',
    method: 'get',
    params: query
  })
}

// 查询可配载订单（dispatch_status != 2 且存在剩余量）
export function listDispatchableOrder(query) {
  return request({
    url: '/tms/order/dispatchable',
    method: 'get',
    params: query
  })
}

// 查询订单详细（含明细）
export function getOrder(orderId) {
  return request({
    url: '/tms/order/' + orderId,
    method: 'get'
  })
}

// 新增订单
export function addOrder(data) {
  return request({
    url: '/tms/order',
    method: 'post',
    data: data
  })
}

// 修改订单
export function updateOrder(data) {
  return request({
    url: '/tms/order',
    method: 'put',
    data: data
  })
}

// 删除订单
export function delOrder(orderId) {
  return request({
    url: '/tms/order/' + orderId,
    method: 'delete'
  })
}

// 地址智能解析
export function parseAddress(address) {
  return request({
    url: '/tms/order/parseAddress',
    method: 'get',
    params: { address: address }
  })
}

// 距离测算
export function calculateDistance(shipAddress, recvAddress) {
  return request({
    url: '/tms/order/calculateDistance',
    method: 'get',
    params: { shipAddress: shipAddress, recvAddress: recvAddress }
  })
}
