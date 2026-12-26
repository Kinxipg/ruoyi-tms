<template>
  <view class="page">
    <view class="hero">
      <view class="logo">TMS</view>
      <view class="title">TMS 承运商移动协同</view>
      <view class="ver">版本 v1.0.0</view>
    </view>
    <view class="card">
      <view class="p">本应用面向运输业务承运商，提供运单承接、司机派车、提货确认、签收回单上传与审核跟踪、驾驶员与车辆档案维护等移动协同能力。</view>
      <view class="row"><text>后端服务</text><text class="v">{{ baseUrl }}</text></view>
      <view class="row"><text>数据安全</text><text class="v">承运商数据严格隔离 · 令牌鉴权</text></view>
    </view>
  </view>
</template>

<script>
import config from '@/config'
export default {
  data() {
    return { baseUrl: config.baseUrl }
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding-bottom: 40rpx; }
.hero { text-align: center; padding: 70rpx 32rpx 50rpx; }
.logo { width: 140rpx; height: 140rpx; line-height: 140rpx; margin: 0 auto; border-radius: 30rpx; background: linear-gradient(135deg,#2f63d9,#4f8cff); color: #fff; font-size: 44rpx; font-weight: 700; }
.title { font-size: 34rpx; font-weight: 700; color: #1e2a3b; margin-top: 24rpx; }
.ver { font-size: 24rpx; color: #8a97ab; margin-top: 10rpx; }
.card { margin: 0 24rpx; background: #fff; border-radius: 18rpx; padding: 28rpx; }
.p { font-size: 26rpx; color: #475569; line-height: 1.7; margin-bottom: 24rpx; }
.row { display: flex; justify-content: space-between; font-size: 25rpx; color: #64748b; padding-top: 20rpx; border-top: 1rpx solid #f1f5f9; margin-top: 16rpx; }
.v { color: #1e2a3b; }
</style>
