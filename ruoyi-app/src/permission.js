import { getToken } from '@/utils/auth'

const loginPage = "/pages/login"

// 白名单：首页/工作台/我的支持游客浏览（我的页未登录显示“点击登录”），业务操作时再引导登录
const whiteList = [
  '/pages/login',
  '/pages/common/webview/index',
  '/pages/common/textview/index',
  '/pages/index',
  '/pages/work/index',
  '/pages/mine/index',
  '/pages/mine/faq',
  '/pages/mine/about'
]

function checkWhite(url) {
  const path = (url || '').split('?')[0]
  return whiteList.indexOf(path) !== -1
}

let list = ["navigateTo", "redirectTo", "reLaunch", "switchTab"]
list.forEach(item => {
  uni.addInterceptor(item, {
    invoke(to) {
      if (getToken()) {
        if (to.url === loginPage || to.url === '/') {
          uni.reLaunch({ url: '/pages/index' })
          return false
        }
        return true
      } else {
        if (checkWhite(to.url)) {
          return true
        }
        uni.reLaunch({ url: loginPage })
        return false
      }
    },
    fail(err) {
      console.log(err)
    }
  })
})
