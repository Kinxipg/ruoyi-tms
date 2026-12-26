// 运单流转时间轴公共映射：状态名称、动作名称与配色
// 列表页抽屉（index.vue）与详情页（detail.vue）共用，避免两处重复维护

// 运单状态 -> 名称（与 tms_shipment.status 一致）
export const STATUS_MAP = {
  '10': '待接单',
  '20': '待提货',
  '30': '运输中',
  '40': '已签收'
}

// 动作 -> 明细节标题
export const ACTION_MAP = {
  create: '创建运单',
  accept: '承运商接单',
  assign: '录入派车信息',
  pickup: '提货确认',
  pod: '提交回单',
  pod_audit: '回单审核'
}

// 动作 -> 时间轴节点颜色（el-timeline-item 支持 primary/success/warning/danger/info）
// 回单审核区分通过（success）与驳回（danger），靠 toStatus 判断
export function actionType(action, toStatus) {
  if (action === 'pod_audit') {
    return toStatus === '40' ? 'success' : 'danger'
  }
  const map = {
    create: 'primary',
    accept: 'success',
    assign: 'info',
    pickup: 'warning',
    pod: 'warning'
  }
  return map[action] || 'info'
}

// el-tag 没有 primary 类型（默认即主色），这里把 primary 降级为空串
export function actionTagType(action, toStatus) {
  const type = actionType(action, toStatus)
  return type === 'primary' ? '' : type
}

// 状态名称（空状态显示 -，例如创建运单时没有前置状态）
export function statusText(status) {
  if (!status) {
    return '-'
  }
  return STATUS_MAP[status] || status
}

// 动作名称（未知动作直接显示原始 code，便于排查）
export function actionText(action) {
  if (!action) {
    return '-'
  }
  return ACTION_MAP[action] || action
}
