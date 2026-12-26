import request from '@/utils/request'

// AI 填报助手（薄网关 → Python 侧车）。助手类接口统一 silent:true，由组件自己渲染错误/降级卡片，避免重复弹窗。
export function assistantFill(data) {
  return request({
    url: '/tms/assistant/fill',
    method: 'post',
    data: data,
    timeout: 60000,
    silent: true
  })
}

// 跨表单批量填报（v2 增强）：多行文本 → 多条回填建议（不提交）
export function assistantBatch(data) {
  return request({
    url: '/tms/assistant/batch',
    method: 'post',
    data: data,
    timeout: 60000,
    silent: true
  })
}

// 可用表单 Schema 列表
export function listAssistantSchemas() {
  return request({
    url: '/tms/assistant/schemas',
    method: 'get',
    silent: true
  })
}

// 单个表单 Schema（version > 0 时做版本 pin，用于排障与版本对比）
export function getAssistantSchema(formKey, version) {
  return request({
    url: '/tms/assistant/schemas/' + formKey,
    method: 'get',
    params: version ? { version: version } : {},
    silent: true
  })
}

// 多轮填报：起一轮会话（返回追问或本轮回填结论，不提交）
export function assistantChat(data) {
  return request({
    url: '/tms/assistant/chat',
    method: 'post',
    data: data,
    timeout: 60000,
    silent: true
  })
}

// 多轮填报：回答追问（会话状态在侧车，前端只带 sessionId）
export function assistantResume(sessionId, data) {
  return request({
    url: '/tms/assistant/chat/' + sessionId + '/resume',
    method: 'post',
    data: data,
    timeout: 60000,
    silent: true
  })
}

// 多轮会话快照（FR17）：刷新页面后按 sessionId 续接
export function assistantSession(sessionId) {
  return request({
    url: '/tms/assistant/chat/' + sessionId,
    method: 'get',
    timeout: 10000,
    silent: true
  })
}

// 多轮会话结束（FR17）：用户确认完成 / 显式关闭
export function assistantEndSession(sessionId) {
  return request({
    url: '/tms/assistant/chat/' + sessionId,
    method: 'delete',
    timeout: 10000,
    silent: true
  })
}

// 拍照识别：证件照片 → 字段候选（同一套代码校验）。field 指定附件字段实现 extractTo 定向抽取
export function assistantOcr(formData, formKey, sessionId, field) {
  const params = { formKey: formKey || 'driver' }
  if (sessionId) {
    params.sessionId = sessionId
  }
  if (field) {
    params.field = field
  }
  return request({
    url: '/tms/assistant/ocr',
    method: 'post',
    data: formData,
    params: params,
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 60000,
    silent: true
  })
}

// 附件回填（FR14）：把通用上传通道返回的 URL 落到附件字段（不提交表单）
export function assistantAttachment(data) {
  return request({
    url: '/tms/assistant/attachment',
    method: 'post',
    data: data,
    timeout: 15000,
    silent: true
  })
}

// 通用上传通道：与页面手选文件同一接口、同一权限与存储
export function uploadAssistantFile(formData) {
  return request({
    url: '/common/upload',
    method: 'post',
    data: formData,
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 30000,
    silent: true
  })
}

// 数据源分页查询（字典/业务下拉/省市区 region:*）
export function assistantDatasource(params) {
  return request({
    url: '/tms/assistant/datasource',
    method: 'get',
    params: params || {},
    timeout: 15000,
    silent: true
  })
}

// Agent 智能工作台：调用白名单工具循环
export function assistantAgentInvoke(data) {
  return request({
    url: '/tms/assistant/agent/invoke',
    method: 'post',
    data: data,
    timeout: 120000,
    silent: true
  })
}

// Agent 当前角色可用工具列表
export function assistantAgentTools() {
  return request({
    url: '/tms/assistant/agent/tools',
    method: 'get',
    timeout: 15000,
    silent: true
  })
}

// 观测汇总：看板页数据源
export function assistantMetrics(days) {
  return request({
    url: '/tms/assistant/metrics',
    method: 'get',
    params: { days: days || 7 },
    silent: true
  })
}
