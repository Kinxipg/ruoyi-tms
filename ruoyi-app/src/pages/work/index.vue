<template>
  <view class="page">
    <view class="banner">
      <view class="banner-title">工作台</view>
      <view class="banner-sub">运单执行、驾驶员与车辆一站式管理</view>
    </view>

    <view class="section-title">业务入口</view>
    <view class="entry-grid">
      <view class="entry-card" v-for="e in entries" :key="e.title" @click="goEntry(e.url)">
        <view class="entry-icon" :style="{ background: e.bg }">{{ e.icon }}</view>
        <view class="entry-title">{{ e.title }}</view>
        <view class="entry-desc">{{ e.desc }}</view>
      </view>
    </view>

    <view class="section-title">常用工具</view>
    <view class="tool-box">
      <view class="tool-row" @click="goPage('/pages/mine/pwd')">
        <text class="tool-name">修改密码</text>
        <text class="tool-arrow">›</text>
      </view>
      <view class="tool-row" @click="goPage('/pages/mine/faq')">
        <text class="tool-name">常见问题（承接 / 提货 / 回单说明）</text>
        <text class="tool-arrow">›</text>
      </view>
      <view class="tool-row" @click="goPage('/pages/mine/index')">
        <text class="tool-name">承运商资料与头像</text>
        <text class="tool-arrow">›</text>
      </view>
    </view>

    <view v-if="!isLogin" class="login-tip" @click="goLogin">当前为游客模式，点击登录后开始业务操作 →</view>
  </view>
</template>

<script>
import { getToken } from '@/utils/auth'

export default {
  data() {
    return {
      entries: [
        { title: '我的运单', desc: '5 大状态筛选 / 承接派车 / 提货回单', icon: '📦', bg: '#eff6ff', url: '/pages/tms/shipment/list' },
        { title: '驾驶员管理', desc: '证照信息 / 准驾车型 / 默认车辆', icon: '👤', bg: '#eef2ff', url: '/pages/tms/driver/list' },
        { title: '车辆管理', desc: '车牌车型 / 载重车长 / 保险到期', icon: '🚛', bg: '#f0f9ff', url: '/pages/tms/vehicle/list' }
      ]
    }
  },
  computed: {
    isLogin() {
      return !!getToken()
    }
  },
  methods: {
    goLogin() {
      uni.navigateTo({ url: '/pages/login' })
    },
    goEntry(url) {
      if (!this.isLogin) return this.goLogin()
      uni.navigateTo({ url })
    },
    goPage(url) {
      if (!this.isLogin && url !== '/pages/mine/faq') return this.goLogin()
      if (url === '/pages/mine/index') uni.switchTab({ url })
      else uni.navigateTo({ url })
    }
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding-bottom: 40rpx; }
.banner { background: linear-gradient(135deg, #1d4ed8, #3b82f6); padding: 44rpx 32rpx; color: #fff; }
.banner-title { font-size: 40rpx; font-weight: 700; }
.banner-sub { font-size: 25rpx; opacity: 0.88; margin-top: 12rpx; }
.section-title { font-size: 30rpx; font-weight: 600; color: #1e2a3b; margin: 32rpx 28rpx 20rpx; }
.entry-grid { display: flex; flex-wrap: wrap; justify-content: space-between; margin: 0 24rpx; }
.entry-card { width: 48%; background: #fff; border-radius: 18rpx; padding: 32rpx 22rpx; margin-bottom: 20rpx; box-sizing: border-box; box-shadow: 0 4rpx 14rpx rgba(31,56,100,0.04); }
.entry-icon { width: 84rpx; height: 84rpx; border-radius: 20rpx; display: flex; align-items: center; justify-content: center; font-size: 42rpx; margin-bottom: 20rpx; }
.entry-title { font-size: 29rpx; font-weight: 600; color: #1e2a3b; }
.entry-desc { font-size: 22rpx; color: #8a97ab; margin-top: 10rpx; line-height: 1.4; }
.tool-box { margin: 0 24rpx; background: #fff; border-radius: 18rpx; overflow: hidden; }
.tool-row { display: flex; justify-content: space-between; align-items: center; padding: 28rpx 26rpx; border-bottom: 1rpx solid #f1f5f9; }
.tool-row:last-child { border-bottom: none; }
.tool-name { font-size: 28rpx; color: #1e2a3b; }
.tool-arrow { font-size: 38rpx; color: #b6c2d4; }
.login-tip { margin: 32rpx 24rpx 0; text-align: center; color: #2f63d9; font-size: 27rpx; background: #eff6ff; border-radius: 16rpx; padding: 26rpx; }
</style>
