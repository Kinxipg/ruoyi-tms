import request from '@/utils/request'

// 表单 Schema 版本管理（阶段二 v2 P0）
export function listFormSchema(query) {
  return request({
    url: '/tms/form-schema/list',
    method: 'get',
    params: query
  })
}

// 某表单的全部版本
export function listFormSchemaVersions(formKey) {
  return request({
    url: '/tms/form-schema/versions/' + formKey,
    method: 'get'
  })
}

// 版本详情（含 YAML 正文）
export function getFormSchema(schemaId) {
  return request({
    url: '/tms/form-schema/' + schemaId,
    method: 'get'
  })
}

// 当前线上 Schema（运行时 JSON，供 DynamicForm 零代码渲染）
export function getOnlineRuntimeSchema(formKey) {
  return request({
    url: '/tms/form-schema/online/' + formKey,
    method: 'get',
    silent: true
  })
}

// 指定版本运行时 JSON（草稿/灰度预览 pin 用）
export function getRuntimePreviewSchema(schemaId) {
  return request({
    url: '/tms/form-schema/runtime-preview/' + schemaId,
    method: 'get',
    silent: true
  })
}

// 新增草稿
export function addFormSchema(data) {
  return request({
    url: '/tms/form-schema',
    method: 'post',
    data: data
  })
}

// 修改草稿（仅 draft）
export function updateFormSchema(data) {
  return request({
    url: '/tms/form-schema',
    method: 'put',
    data: data
  })
}

// 发布为线上版本
export function publishFormSchema(schemaId) {
  return request({
    url: '/tms/form-schema/publish/' + schemaId,
    method: 'post'
  })
}

// 灰度发布
export function grayFormSchema(schemaId, grayRatio) {
  return request({
    url: '/tms/form-schema/gray/' + schemaId,
    method: 'post',
    params: { grayRatio: grayRatio }
  })
}

// 下线
export function offlineFormSchema(schemaId) {
  return request({
    url: '/tms/form-schema/offline/' + schemaId,
    method: 'post'
  })
}

// 删除
export function delFormSchema(schemaId) {
  return request({
    url: '/tms/form-schema/' + schemaId,
    method: 'delete'
  })
}

// 手动回滚到指定版本（不传 targetSchemaId 则自动回滚上一已发布版本）
export function rollbackFormSchema(formKey, targetSchemaId, reason) {
  return request({
    url: '/tms/form-schema/rollback/' + formKey,
    method: 'post',
    params: { targetSchemaId: targetSchemaId || undefined, reason: reason || '人工回滚' }
  })
}

// 回滚审计日志列表
export function listSchemaRollbackLogs(formKey) {
  return request({
    url: '/tms/form-schema/rollback-logs',
    method: 'get',
    params: { formKey: formKey }
  })
}
