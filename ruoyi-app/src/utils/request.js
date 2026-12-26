import store from '@/store'
import config from '@/config'
import { getToken } from '@/utils/auth'
import errorCode from '@/utils/errorCode'
import { toast, showConfirm, tansParams } from '@/utils/common'

let timeout = 15000
const baseUrl = config.baseUrl
let reloginShowing = false

const request = config => {
  // 是否需要设置 token
  const isToken = (config.headers || {}).isToken === false
  config.header = config.header || {}
  if (getToken() && !isToken) {
    config.header['Authorization'] = 'Bearer ' + getToken()
    config.header['Tms-Token'] = getToken()
  }
  // get请求映射params参数
  if (config.params) {
    let url = config.url + '?' + tansParams(config.params)
    url = url.slice(0, -1)
    config.url = url
  }
  return new Promise((resolve, reject) => {
    uni.request({
        method: (config.method || 'get').toLowerCase(),
        timeout: config.timeout || timeout,
        url: config.baseUrl || baseUrl + config.url,
        data: config.data,
        header: config.header,
        dataType: 'json'
      }).then(response => {
        let [error, res] = response
        if (error || !res) {
          toast('后端接口连接异常')
          reject(new Error('后端接口连接异常'))
          return
        }
        const body = res.data && typeof res.data === 'object' ? res.data : {}
        const code = body.code !== undefined ? body.code : (res.statusCode || 200)
        const msg = errorCode[code] || body.msg || errorCode['default']
        if (code === 401) {
          if (!reloginShowing) {
            reloginShowing = true
            showConfirm('登录状态已过期，请重新登录').then(r => {
              reloginShowing = false
              if (r.confirm) {
                store.dispatch('LogOut').then(() => {
                  uni.reLaunch({ url: '/pages/login' })
                })
              }
            }).catch(() => { reloginShowing = false })
          }
          reject(new Error('登录状态已过期，请重新登录'))
          return
        }
        if (code !== 200) {
          if (!config.silent) toast(msg || '请求失败')
          reject(Object.assign(new Error(msg || '请求失败'), { code: code }))
          return
        }
        resolve(body)
      })
      .catch(err => {
        let message = (err && err.message) || '网络异常'
        if (message === 'Network Error') {
          message = '后端接口连接异常'
        } else if (message.includes('timeout')) {
          message = '系统接口请求超时'
        }
        if (!config.silent) toast(message)
        reject(err instanceof Error ? err : new Error(message))
      })
  })
}

export default request
