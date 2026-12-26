import config from '@/config'
import { getToken } from '@/utils/auth'

/**
 * AI 填报助手（承运商移动端）
 *
 * 走后端薄网关 /tms/app/assistant/*，由后端转给 Python 侧车做识别与校验。
 * 说明：这里直接用 uni.request 而不用 @/utils/request，是为了拿到 HTTP 状态码后
 * 由调用方（组件）决定提示文案：429 限流与网络异常必须各自给一句人话，
 * 且任何异常都不能被全局拦截器弹两次 toast、更不能影响表单原有录入与保存。
 */

function authHeader() {
  const token = getToken()
  return token ? { 'Tms-Token': token } : {}
}

function doRequest(options) {
  const opt = options || {}
  return new Promise((resolve, reject) => {
    uni.request({
      url: config.baseUrl + opt.url,
      method: opt.method || 'GET',
      timeout: opt.timeout || 20000,
      header: Object.assign({ 'Content-Type': 'application/json' }, authHeader()),
      data: opt.data,
      dataType: 'json',
      success: res => {
        const statusCode = res.statusCode || 0
        const body = res.data && typeof res.data === 'object' ? res.data : {}
        // 限流：HTTP 429 / 业务码 429
        if (statusCode === 429 || body.code === 429) {
          reject({ code: 429, statusCode: statusCode, msg: body.msg || '识别过于频繁，请稍后再试' })
          return
        }
        if (statusCode < 200 || statusCode >= 300) {
          reject({ code: body.code || statusCode, statusCode: statusCode, msg: body.msg || '助手暂不可用，请手工录入' })
          return
        }
        if (body.code && body.code !== 200) {
          reject({ code: body.code, statusCode: statusCode, msg: body.msg || '助手暂不可用，请手工录入' })
          return
        }
        resolve(body.data)
      },
      fail: err => {
        reject({ code: -1, statusCode: 0, msg: '助手暂不可用，请手工录入', error: err })
      }
    })
  })
}

// 智能识别并生成回填建议（幂等：同一 requestId 在 TTL 内返回首次结果）
export function assistantFill(data) {
  return doRequest({ url: '/tms/app/assistant/fill', method: 'POST', data: data })
}

// 可用表单 Schema 列表
export function listAssistantSchemas() {
  return doRequest({ url: '/tms/app/assistant/schemas', method: 'GET' })
}

// 单个表单 Schema
export function getAssistantSchema(formKey) {
  return doRequest({ url: '/tms/app/assistant/schemas/' + formKey, method: 'GET' })
}

export default { assistantFill, listAssistantSchemas, getAssistantSchema }
