import config from '@/config'
import storage from '@/utils/storage'
import constant from '@/utils/constant'
import { login, logout, getInfo } from '@/api/tms'
import { getToken, setToken, removeToken } from '@/utils/auth'

const user = {
  state: {
    token: getToken(),
    carrierId: storage.get('carrierId'),
    name: storage.get('name'),
    loginName: storage.get('loginName'),
    contactPerson: storage.get('contactPerson'),
    contactPhone: storage.get('contactPhone'),
    carrierCode: storage.get('carrierCode'),
    avatar: storage.get('avatar') || ''
  },

  mutations: {
    SET_TOKEN: (state, token) => {
      state.token = token
    },
    SET_CARRIER: (state, carrier) => {
      const c = carrier || {}
      state.carrierId = c.carrierId
      state.name = c.carrierName
      state.loginName = c.loginName
      state.contactPerson = c.contactPerson
      state.contactPhone = c.contactPhone
      state.carrierCode = c.carrierCode
      state.avatar = c.avatar || ''
      storage.set('carrierId', c.carrierId)
      storage.set('name', c.carrierName)
      storage.set('loginName', c.loginName)
      storage.set('contactPerson', c.contactPerson)
      storage.set('contactPhone', c.contactPhone)
      storage.set('carrierCode', c.carrierCode)
      storage.set('avatar', c.avatar || '')
    },
    CLEAR_USER: (state) => {
      state.token = ''
      state.carrierId = null
      state.name = ''
      state.loginName = ''
      state.contactPerson = ''
      state.contactPhone = ''
      state.carrierCode = ''
      state.avatar = ''
    }
  },

  actions: {
    Login({ commit }, userInfo) {
      return new Promise((resolve, reject) => {
        login({
          username: (userInfo.username || '').trim(),
          password: userInfo.password
        }).then(res => {
          const data = res.data || res
          setToken(data.token)
          commit('SET_TOKEN', data.token)
          commit('SET_CARRIER', {
            carrierId: data.carrierId,
            carrierName: data.carrierName,
            carrierCode: data.carrierCode,
            loginName: data.loginName,
            contactPerson: data.contactPerson,
            contactPhone: data.contactPhone
          })
          resolve(res)
        }).catch(error => {
          reject(error)
        })
      })
    },
    GetInfo({ commit }) {
      return new Promise((resolve, reject) => {
        getInfo().then(res => {
          const data = res.data || res
          commit('SET_CARRIER', data.carrier || data)
          resolve(res)
        }).catch(error => {
          reject(error)
        })
      })
    },
    LogOut({ commit }) {
      return new Promise((resolve) => {
        logout().catch(() => {}).then(() => {
          commit('CLEAR_USER')
          removeToken()
          storage.clean()
          resolve()
        })
      })
    }
  }
}

export default user
