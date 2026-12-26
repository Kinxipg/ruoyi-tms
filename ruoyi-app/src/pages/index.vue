<template>
  <view class="page">
    <view class="hero">
      <view class="hero-top">
        <view>
          <view class="hero-title">{{ isLogin ? (name || '承运商') : 'TMS 运输协同平台' }}</view>
          <view class="hero-sub">{{ isLogin ? '欢迎使用承运商移动工作台' : '登录后可查看运单、司机与车辆管理' }}</view>
        </view>
        <view class="hero-badge" @click="goLoginOrMine">{{ isLogin ? '已登录' : '点击登录' }}</view>
      </view>
    </view>

    <view class="stat-grid">
      <view class="stat-card" v-for="s in stats" :key="s.label" @click="openList(s.value)">
        <view class="stat-num" :style="{ color: s.color }">{{ s.count }}</view>
        <view class="stat-label">{{ s.label }}</view>
      </view>
    </view>

    <view class="section-title">常用功能</view>
    <view class="entry-list">
      <view class="entry-card" v-for="e in entries" :key="e.title" @click="goEntry(e.url)">
        <view class="entry-icon" :style="{ background: e.bg }">{{ e.icon }}</view>
        <view class="entry-body">
          <view class="entry-title">{{ e.title }}</view>
          <view class="entry-desc">{{ e.desc }}</view>
        </view>
        <view class="entry-arrow">›</view>
      </view>
    </view>

    <view class="section-title">最新运单</view>
    <view v-if="recent.length === 0" class="empty-box">
      <text>{{ isLogin ? '暂无运单，前往工作台查看全部' : '登录后即可查看您的最新运单' }}</text>
      <view class="login-btn" v-if="!isLogin" @click="goLogin">立即登录</view>
    </view>
    <view v-for="item in recent" :key="item.shipmentId" class="ship-card" @click="openDetail(item.shipmentId)">
      <view class="ship-head">
        <text class="ship-no">{{ item.shipmentNo }}</text>
        <text class="ship-status">{{ statusText(item.status) }}</text>
      </view>
      <view class="ship-route" v-if="item.originAddress || item.destAddress">{{ item.originAddress || '-' }} → {{ item.destAddress || '-' }}</view>
      <view class="ship-meta">计划总重量 {{ (Number(item.planTotalWeight) > 0 ? item.planTotalWeight : item.planShipQty) || '-' }} 吨 · {{ item.transportType || '整车' }}</view>
    </view>
  </view>
</template>

<script>
import { getToken } from '@/utils/auth'
import { listShipment } from '@/api/tms'

export default {
  data() {
    return {
      counts: { '10': 0, '20': 0, '30': 0, '40': 0 },
      recent: [],
      stats: [
        { label: '待接单', value: '10', count: 0, color: '#f59e0b' },
        { label: '待提货/派车', value: '20', count: 0, color: '#2563eb' },
        { label: '运输中', value: '30', count: 0, color: '#7c3aed' },
        { label: '已签收', value: '40', count: 0, color: '#16a34a' }
      ],
      entries: [
        { title: '我的运单', desc: '承接、派车、提货与回单上传', icon: '单', bg: 'linear-gradient(135deg,#3b82f6,#2563eb)', url: '/pages/tms/shipment/list' },
        { title: '驾驶员管理', desc: '维护司机证照与默认车辆', icon: '驾', bg: 'linear-gradient(135deg,#6366f1,#4f46e5)', url: '/pages/tms/driver/list' },
        { title: '车辆管理', desc: '维护车辆信息与保险到期日', icon: '车', bg: 'linear-gradient(135deg,#0ea5e9,#0284c7)', url: '/pages/tms/vehicle/list' }
      ]
    }
  },
  computed: {
    isLogin() {
      return !!getToken()
    },
    name() {
      return this.$store.state.user.name
    }
  },
  onShow() {
    if (this.isLogin) this.loadData()
  },
  onPullDownRefresh() {
    if (this.isLogin) this.loadData(true)
    else uni.stopPullDownRefresh()
  },
  methods: {
    statusText(s) {
      return ({ '10': '待接单', '20': '待提货/派车', '30': '运输中', '40': '已签收' })[s] || s || '-'
    },
    loadData(stopPull) {
      const finish = () => { if (stopPull) uni.stopPullDownRefresh() }
      listShipment({ pageNum: 1, pageSize: 3 }).then(res => {
        this.recent = res.rows || []
        finish()
      }).catch(finish)
      this.stats.forEach(s => {
        listShipment({ status: s.value, pageNum: 1, pageSize: 1 }, { silent: true }).then(res => {
          s.count = Number(res.total || 0)
        }).catch(() => {})
      })
    },
    openList(status) {
      this.goEntry('/pages/tms/shipment/list' + (status ? '?status=' + status : ''))
    },
    openDetail(id) {
      if (!this.isLogin) return this.goLogin()
      uni.navigateTo({ url: '/pages/tms/shipment/detail?id=' + id })
    },
    goEntry(url) {
      if (!this.isLogin) return this.goLogin()
      uni.navigateTo({ url })
    },
    goLogin() {
      uni.navigateTo({ url: '/pages/login' })
    },
    goLoginOrMine() {
      if (this.isLogin) uni.switchTab({ url: '/pages/mine/index' })
      else this.goLogin()
    }
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding-bottom: 40rpx; }
.hero { background: linear-gradient(135deg, #2f63d9, #4f8cff); padding: 40rpx 32rpx 90rpx; color: #fff; }
.hero-top { display: flex; align-items: center; justify-content: space-between; }
.hero-title { font-size: 38rpx; font-weight: 700; }
.hero-sub { font-size: 25rpx; opacity: 0.9; margin-top: 12rpx; }
.hero-badge { background: rgba(255,255,255,0.2); border: 1rpx solid rgba(255,255,255,0.45); padding: 10rpx 26rpx; border-radius: 999rpx; font-size: 25rpx; }
.stat-grid { display: flex; margin: -56rpx 24rpx 10rpx; background: #fff; border-radius: 20rpx; padding: 28rpx 0; box-shadow: 0 8rpx 24rpx rgba(31,56,100,0.06); }
.stat-card { flex: 1; text-align: center; border-right: 1rpx solid #eef2f8; }
.stat-card:last-child { border-right: none; }
.stat-num { font-size: 40rpx; font-weight: 700; }
.stat-label { font-size: 24rpx; color: #6b7a90; margin-top: 8rpx; }
.section-title { font-size: 30rpx; font-weight: 600; color: #1e2a3b; margin: 32rpx 28rpx 20rpx; }
.entry-list { margin: 0 24rpx; }
.entry-card { display: flex; align-items: center; background: #fff; border-radius: 18rpx; padding: 28rpx 24rpx; margin-bottom: 18rpx; box-shadow: 0 4rpx 14rpx rgba(31,56,100,0.04); }
.entry-icon { width: 88rpx; height: 88rpx; border-radius: 20rpx; display: flex; align-items: center; justify-content: center; color: #fff; font-size: 36rpx; font-weight: 700; margin-right: 24rpx; }
.entry-body { flex: 1; }
.entry-title { font-size: 30rpx; font-weight: 600; color: #1e2a3b; }
.entry-desc { font-size: 24rpx; color: #8a97ab; margin-top: 8rpx; }
.entry-arrow { font-size: 40rpx; color: #b6c2d4; }
.empty-box { margin: 0 24rpx; background: #fff; border-radius: 18rpx; padding: 50rpx 24rpx; text-align: center; color: #8a97ab; font-size: 26rpx; }
.login-btn { display: inline-block; margin-top: 24rpx; background: #2f63d9; color: #fff; padding: 14rpx 56rpx; border-radius: 999rpx; font-size: 26rpx; }
.ship-card { margin: 0 24rpx 18rpx; background: #fff; border-radius: 18rpx; padding: 24rpx; }
.ship-head { display: flex; justify-content: space-between; align-items: center; }
.ship-no { font-weight: 600; font-size: 29rpx; color: #1e2a3b; }
.ship-status { font-size: 23rpx; color: #2563eb; background: #eff6ff; padding: 4rpx 14rpx; border-radius: 8rpx; }
.ship-route { font-size: 25rpx; color: #475569; margin-top: 14rpx; }
.ship-meta { font-size: 24rpx; color: #8a97ab; margin-top: 10rpx; }
</style>
