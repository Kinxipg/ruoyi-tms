<template>
  <view class="page">
    <view class="card" v-for="(item, idx) in faqs" :key="idx">
      <view class="q" @click="toggle(idx)">
        <text>{{ item.q }}</text>
        <text class="arr">{{ openIdx === idx ? '−' : '+' }}</text>
      </view>
      <view class="a" v-if="openIdx === idx">{{ item.a }}</view>
    </view>
  </view>
</template>

<script>
export default {
  data() {
    return {
      openIdx: 0,
      faqs: [
        { q: '运单「确认承接」是做什么的？', a: '在运单状态为「待提货/派车」时点击确认承接，表示承运商已确认接收该运单任务（服务端幂等处理，重复点击不会产生异常）。' },
        { q: '如何派车和提货？', a: '在运单详情页先点击「派车信息录入」选择启用状态的司机（默认车辆会自动带出，可更换启用车辆）提交；再点击「提货确认」填写发货时间、计划发货量并上传磅单图片。' },
        { q: '提货确认时图片上传失败怎么办？', a: '提货要求先上传磅单图片拿到地址后再提交状态变更，若图片上传失败本次提货确认会自动中止，不会修改运单状态，请检查网络后重试。' },
        { q: '什么情况下必须上传复磅单照片？', a: '当签收数量与运单计划总重量不一致时（无计划总重量则对比计划发货量），复磅单照片为必传项；两者一致时可不传。' },
        { q: '回单被驳回或一直在审核中怎么办？', a: '回单「待审核」与「审核通过」状态下不能重复提交；若审核状态为「审核未通过」，详情页和上传页会展示驳回原因（auditRemark），修改后可点击「重新提交回单」再次提交，后台审核通过运单才会变为已签收。' },
        { q: '修改密码后为什么需要重新登录？', a: '出于账号安全考虑，修改密码成功后当前承运商的所有登录令牌立即失效，请使用新密码重新登录。' }
      ]
    }
  },
  methods: {
    toggle(i) { this.openIdx = this.openIdx === i ? -1 : i }
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding: 24rpx; box-sizing: border-box; }
.card { background: #fff; border-radius: 16rpx; margin-bottom: 18rpx; padding: 0 24rpx; overflow: hidden; }
.q { display: flex; justify-content: space-between; align-items: center; padding: 28rpx 0; font-size: 28rpx; font-weight: 600; color: #1e2a3b; }
.arr { font-size: 36rpx; color: #2f63d9; margin-left: 20rpx; }
.a { padding: 0 0 26rpx; font-size: 26rpx; color: #64748b; line-height: 1.65; }
</style>
