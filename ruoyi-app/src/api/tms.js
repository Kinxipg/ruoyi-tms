import request from '@/utils/request'
import config from '@/config'
import { getToken } from '@/utils/auth'

/* ============ 登录 / 账号 ============ */
export function login(data) {
  return request({
    url: '/tms/app/login',
    method: 'post',
    headers: { isToken: false },
    data
  })
}

export function getInfo() {
  return request({ url: '/tms/app/getInfo', method: 'get' })
}

export function logout() {
  return request({ url: '/tms/app/logout', method: 'post' })
}

export function getProfile() {
  return request({ url: '/tms/app/profile', method: 'get' })
}

export function updateProfile(data) {
  return request({ url: '/tms/app/profile', method: 'put', data })
}

export function updatePwd(data) {
  return request({ url: '/tms/app/updatePwd', method: 'put', data })
}

export function getDicts(dictType) {
  return request({ url: '/tms/app/dict/' + dictType, method: 'get' })
}

/* ============ 运单 ============ */
export function listShipment(query) {
  return request({ url: '/tms/app/shipment/list', method: 'get', params: query })
}

export function getShipment(shipmentId) {
  return request({ url: '/tms/app/shipment/' + shipmentId, method: 'get' })
}

export function acceptShipment(shipmentId) {
  return request({ url: '/tms/app/shipment/accept', method: 'put', data: { shipmentId } })
}

export function assignShipment(data) {
  return request({ url: '/tms/app/shipment/assign', method: 'put', data })
}

export function pickupShipment(data) {
  return request({ url: '/tms/app/shipment/pickup', method: 'put', data })
}

// 运单流转记录（创建/接单/派车/提货/回单/审核）
export function getShipmentTimeline(shipmentId) {
  return request({ url: '/tms/app/shipment/' + shipmentId + '/timeline', method: 'get' })
}

export function getPodByShipment(shipmentId) {
  return request({ url: '/tms/app/shipment/' + shipmentId + '/pod', method: 'get' })
}

export function submitPodByUrl(data) {
  return request({ url: '/tms/app/shipment/podByUrl', method: 'post', data })
}

/* ============ 司机 ============ */
export function listDriver(query) {
  return request({ url: '/tms/app/driver/list', method: 'get', params: query })
}

export function getDriver(driverId) {
  return request({ url: '/tms/app/driver/' + driverId, method: 'get' })
}

export function addDriver(data) {
  return request({ url: '/tms/app/driver', method: 'post', data })
}

export function updateDriver(data) {
  return request({ url: '/tms/app/driver', method: 'put', data })
}

export function delDriver(driverId) {
  return request({ url: '/tms/app/driver/' + driverId, method: 'delete' })
}

/* ============ 车辆 ============ */
export function listVehicle(query) {
  return request({ url: '/tms/app/vehicle/list', method: 'get', params: query })
}

export function getVehicle(vehicleId) {
  return request({ url: '/tms/app/vehicle/' + vehicleId, method: 'get' })
}

export function addVehicle(data) {
  return request({ url: '/tms/app/vehicle', method: 'post', data })
}

export function updateVehicle(data) {
  return request({ url: '/tms/app/vehicle', method: 'put', data })
}

export function delVehicle(vehicleId) {
  return request({ url: '/tms/app/vehicle/' + vehicleId, method: 'delete' })
}

/* ============ 公共 ============ */
// 上传图片，返回相对地址（如 /profile/upload/2026/11/30/xxx.png）
export function uploadImage(filePath) {
  return new Promise((resolve, reject) => {
    uni.uploadFile({
      url: config.baseUrl + '/tms/app/common/upload',
      filePath: filePath,
      name: 'file',
      header: { Authorization: 'Bearer ' + getToken(), 'Tms-Token': getToken() },
      success: (res) => {
        let body = null
        try {
          body = JSON.parse(res.data)
        } catch (e) {
          return reject(new Error('上传失败，返回内容无法解析'))
        }
        if (body.code === 200 && body.url) {
          resolve(body.url)
        } else {
          reject(new Error(body.msg || '上传失败'))
        }
      },
      fail: () => reject(new Error('上传失败，请检查网络'))
    })
  })
}

// 修改头像（后端字段名 avatarfile，上传成功直接落库并刷新令牌）
export function uploadAvatar(filePath) {
  return new Promise((resolve, reject) => {
    uni.uploadFile({
      url: config.baseUrl + '/tms/app/avatar',
      filePath: filePath,
      name: 'avatarfile',
      header: { Authorization: 'Bearer ' + getToken(), 'Tms-Token': getToken() },
      success: (res) => {
        let body = null
        try { body = JSON.parse(res.data) } catch (e) { return reject(new Error('头像上传返回解析失败')) }
        if (body.code === 200) resolve(body.imgUrl || (body.data && body.data.imgUrl))
        else reject(new Error(body.msg || '头像上传失败'))
      },
      fail: () => reject(new Error('头像上传失败，请检查网络'))
    })
  })
}

// 拼接图片完整地址
export function fullUrl(url) {
  if (!url) return ''
  if (url.indexOf('http') === 0 || url.indexOf('data:') === 0) return url
  return config.baseUrl + url
}
