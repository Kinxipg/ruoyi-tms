import request from '@/utils/request'

// 查询承运商列表
export function listCarrier(query) {
  return request({
    url: '/tms/carrier/list',
    method: 'get',
    params: query
  })
}

// 查询启用的承运商（下拉用）
export function listEnabledCarrier() {
  return request({
    url: '/tms/carrier/enabled',
    method: 'get'
  })
}

// 查询承运商详细
export function getCarrier(carrierId) {
  return request({
    url: '/tms/carrier/' + carrierId,
    method: 'get'
  })
}

// 新增承运商
export function addCarrier(data) {
  return request({
    url: '/tms/carrier',
    method: 'post',
    data: data
  })
}

// 修改承运商
export function updateCarrier(data) {
  return request({
    url: '/tms/carrier',
    method: 'put',
    data: data
  })
}

// 删除承运商
export function delCarrier(carrierId) {
  return request({
    url: '/tms/carrier/' + carrierId,
    method: 'delete'
  })
}
