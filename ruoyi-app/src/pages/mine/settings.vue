<template>
  <view class="page">
    <view class="card">
      <view class="row">
        <text>列表页大小（每页条数）</text>
        <picker :range="pageSizes" @change="onSizeChange">
          <view class="picker-val">{{ pageSize }} 条 ›</view>
        </picker>
      </view>
      <view class="row">
        <text>操作成功震动反馈</text>
        <switch :checked="vibrateOn" @change="e => setVibrate(e.detail.value)" color="#2f63d9" />
      </view>
    </view>
    <view class="btn danger" @click="clearCache">清除本地缓存</view>
    <view class="btn" @click="checkNet">检测后端连接</view>
  </view>
</template>

<script>
import request from '@/utils/request'

export default {
  data() {
    return {
      pageSizes: [10, 20, 50],
      pageSize: Number(uni.getStorageSync('app_page_size') || 20),
      vibrateOn: uni.getStorageSync('app_vibrate') !== false
    }
  },
  methods: {
    onSizeChange(e) {
      this.pageSize = this.pageSizes[Number(e.detail.value)]
      uni.setStorageSync('app_page_size', this.pageSize)
      uni.showToast({ title: '已保存，列表页生效', icon: 'none' })
    },
    setVibrate(v) {
      this.vibrateOn = v
      uni.setStorageSync('app_vibrate', v)
      if (v) uni.vibrateShort({})
    },
    clearCache() {
      uni.showModal({
        title: '清除本地缓存',
        content: '仅清理临时偏好缓存，不会清除登录状态，确定继续？',
        success: (r) => {
          if (r.confirm) {
            uni.removeStorageSync('app_vibrate')
            uni.showToast({ title: '缓存已清理', icon: 'success' })
          }
        }
      })
    },
    checkNet() {
      uni.showLoading({ title: '检测中' })
      request({ url: '/tms/app/profile', method: 'get', silent: true }).then(() => {
        uni.hideLoading()
        uni.showToast({ title: '后端连接正常', icon: 'success' })
      }).catch(e => {
        uni.hideLoading()
        uni.showToast({ title: (e && e.message) || '连接异常', icon: 'none' })
      })
    }
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding: 24rpx; box-sizing: border-box; }
.card { background: #fff; border-radius: 18rpx; padding: 0 24rpx; margin-bottom: 30rpx; }
.row { display: flex; justify-content: space-between; align-items: center; padding: 28rpx 0; border-bottom: 1rpx solid #f1f5f9; font-size: 28rpx; color: #1e2a3b; }
.row:last-child { border-bottom: none; }
.picker-val { color: #2f63d9; }
.btn { background: #fff; color: #2f63d9; text-align: center; padding: 26rpx; border-radius: 16rpx; font-size: 28rpx; margin-bottom: 20rpx; }
.btn.danger { color: #ef4444; }
</style>
