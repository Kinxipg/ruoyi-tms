import request from '@/utils/request'

// 动态表单运行时记录 CRUD（Schema 发布后零 Java 代码录入/查询/详情）
export function listDynamicRecords(formKey, query) {
  return request({
    url: '/tms/dynamic-form/list/' + formKey,
    method: 'get',
    params: query || {}
  })
}

export function getDynamicRecord(recordId) {
  return request({
    url: '/tms/dynamic-form/' + recordId,
    method: 'get'
  })
}

export function addDynamicRecord(data) {
  return request({
    url: '/tms/dynamic-form',
    method: 'post',
    data: data
  })
}

export function updateDynamicRecord(recordId, data) {
  return request({
    url: '/tms/dynamic-form/' + recordId,
    method: 'put',
    data: data
  })
}

export function delDynamicRecord(recordIds) {
  return request({
    url: '/tms/dynamic-form/' + recordIds,
    method: 'delete'
  })
}
