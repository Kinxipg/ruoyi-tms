<template>
  <view class="page">
    <view class="profile-card" @click="!isLogin && goLogin()">
      <view class="avatar-wrap" @click.stop="changeAvatar">
        <image v-if="avatarUrl" :src="avatarUrl" class="avatar-img" mode="aspectFill" />
        <view v-else class="avatar-text">{{ avatarInitial }}</view>
        <view v-if="isLogin" class="avatar-mask">更换</view>
      </view>
      <view class="profile-info">
        <view class="name" v-if="isLogin">{{ carrierName }}</view>
        <view class="name login-link" v-else>点击登录</view>
        <view class="sub" v-if="isLogin">登录账号：{{ loginName }} · {{ profile.contactPhone || profile.contactPhone }}</view>
        <view class="sub" v-else>登录后管理头像、资料、运单与车辆</view>
      </view>
    </view>

    <view class="menu-group">
      <view class="menu-row" v-if="isLogin" @click="changeAvatar">
        <text class="menu-icon">🖼</text>
        <text class="menu-label">修改头像</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-row" @click="goAuth('/pages/mine/profile')">
        <text class="menu-icon">✏️</text>
        <text class="menu-label">编辑资料</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-row" @click="goAuth('/pages/mine/profileInfo')">
        <text class="menu-icon">👤</text>
        <text class="menu-label">个人信息</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-row" @click="goAuth('/pages/mine/pwd')">
        <text class="menu-icon">🔒</text>
        <text class="menu-label">修改密码</text>
        <text class="menu-arrow">›</text>
      </view>
    </view>

    <view class="menu-group">
      <view class="menu-row" @click="goPage('/pages/mine/faq')">
        <text class="menu-icon">❓</text>
        <text class="menu-label">常见问题</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-row" @click="goPage('/pages/mine/about')">
        <text class="menu-icon">ℹ️</text>
        <text class="menu-label">关于我们</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-row" @click="goPage('/pages/mine/settings')">
        <text class="menu-icon">⚙️</text>
        <text class="menu-label">应用设置</text>
        <text class="menu-arrow">›</text>
      </view>
    </view>

    <view v-if="isLogin" class="logout-btn" @click="logout">退出登录</view>
  </view>
</template>

<script>
import { getToken } from '@/utils/auth'
import { getProfile, uploadAvatar, fullUrl } from '@/api/tms'

export default {
  data() {
    return {
      profile: {},
      avatarUrl: ''
    }
  },
  computed: {
    isLogin() {
      return !!getToken()
    },
    carrierName() {
      return this.profile.carrierName || this.$store.state.user.name || '承运商'
    },
    loginName() {
      return this.profile.loginName || this.$store.state.user.loginName || '-'
    },
    avatarInitial() {
      return (this.carrierName || '运').charAt(0)
    }
  },
  onShow() {
    if (this.isLogin) this.loadProfile()
    else this.avatarUrl = ''
  },
  methods: {
    loadProfile() {
      getProfile().then(res => {
        this.profile = res.data || {}
        this.avatarUrl = this.profile.avatar ? fullUrl(this.profile.avatar) : ''
        this.$store.commit('SET_CARRIER', this.profile)
      }).catch(() => {})
    },
    goLogin() {
      uni.navigateTo({ url: '/pages/login' })
    },
    goAuth(url) {
      if (!this.isLogin) return this.goLogin()
      uni.navigateTo({ url })
    },
    goPage(url) {
      uni.navigateTo({ url })
    },
    changeAvatar() {
      if (!this.isLogin) return this.goLogin()
      uni.chooseImage({
        count: 1,
        sizeType: ['compressed'],
        sourceType: ['album', 'camera'],
        success: (res) => {
          const filePath = res.tempFilePaths[0]
          uni.showLoading({ title: '上传头像中' })
          uploadAvatar(filePath).then(url => {
            uni.hideLoading()
            uni.showToast({ title: '头像修改成功', icon: 'success' })
            this.profile.avatar = url
            this.avatarUrl = fullUrl(url)
            this.$store.commit('SET_CARRIER', Object.assign({}, this.profile, { avatar: url }))
          }).catch(err => {
            uni.hideLoading()
            uni.showToast({ title: (err && err.message) || '头像上传失败', icon: 'none' })
          })
        }
      })
    },
    logout() {
      uni.showModal({
        title: '退出登录',
        content: '确定退出当前承运商账号吗？',
        success: (r) => {
          if (!r.confirm) return
          this.$store.dispatch('LogOut').then(() => {
            this.profile = {}
            this.avatarUrl = ''
            uni.showToast({ title: '已退出登录', icon: 'none' })
          })
        }
      })
    }
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding-bottom: 40rpx; }
.profile-card { display: flex; align-items: center; background: linear-gradient(135deg, #2f63d9, #4f8cff); padding: 50rpx 32rpx 60rpx; color: #fff; }
.avatar-wrap { position: relative; width: 128rpx; height: 128rpx; border-radius: 50%; overflow: hidden; margin-right: 28rpx; background: rgba(255,255,255,0.22); }
.avatar-img { width: 128rpx; height: 128rpx; border-radius: 50%; }
.avatar-text { width: 128rpx; height: 128rpx; line-height: 128rpx; text-align: center; font-size: 52rpx; font-weight: 700; }
.avatar-mask { position: absolute; bottom: 0; left: 0; right: 0; background: rgba(0,0,0,0.32); text-align: center; font-size: 20rpx; padding: 4rpx 0; }
.profile-info { flex: 1; }
.name { font-size: 38rpx; font-weight: 700; }
.login-link { text-decoration: underline; }
.sub { font-size: 24rpx; opacity: 0.88; margin-top: 12rpx; }
.menu-group { margin: 24rpx 24rpx 0; background: #fff; border-radius: 18rpx; overflow: hidden; }
.menu-row { display: flex; align-items: center; padding: 28rpx 24rpx; border-bottom: 1rpx solid #f1f5f9; }
.menu-row:last-child { border-bottom: none; }
.menu-icon { width: 48rpx; font-size: 32rpx; margin-right: 18rpx; }
.menu-label { flex: 1; font-size: 28rpx; color: #1e2a3b; }
.menu-arrow { font-size: 38rpx; color: #b6c2d4; }
.logout-btn { margin: 36rpx 24rpx 0; background: #fff; color: #ef4444; text-align: center; padding: 28rpx; border-radius: 18rpx; font-size: 29rpx; font-weight: 600; }
</style>
