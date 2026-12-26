import request from '@/utils/request'

// 查询回单（磅单）列表
export function listPod(query) {
  return request({
    url: '/tms/pod/list',
    method: 'get',
    params: query
  })
}

// 查询回单详细
export function getPod(podId) {
  return request({
    url: '/tms/pod/' + podId,
    method: 'get'
  })
}

// 审核回单（1 通过 / 2 驳回）
export function auditPod(data) {
  return request({
    url: '/tms/pod/audit',
    method: 'post',
    data: data
  })
}
