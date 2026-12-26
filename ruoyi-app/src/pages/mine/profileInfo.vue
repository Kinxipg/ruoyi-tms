<template>
  <view class="page">
    <view class="card">
      <view class="row" v-for="r in rows" :key="r.label">
        <text class="k">{{ r.label }}</text>
        <text class="v">{{ r.value || '-' }}</text>
      </view>
    </view>
  </view>
</template>

<script>
import { getInfo, getProfile } from '@/api/tms'

export default {
  data() {
    return { info: {}, profile: {} }
  },
  computed: {
    rows() {
      const p = Object.assign({}, this.profile, this.info)
      return [
        { label: '承运商名称', value: p.carrierName },
        { label: '承运商编码', value: p.carrierCode },
        { label: '登录账号', value: p.loginName },
        { label: '统一社会信用代码', value: p.creditCode },
        { label: '法定代表人', value: p.legalPerson },
        { label: '联系人', value: p.contactPerson },
        { label: '联系电话', value: p.contactPhone },
        { label: '电子邮箱', value: p.email },
        { label: '联系地址', value: p.address },
        { label: '合同开始日期', value: p.contractStartDate || p.contractStart },
        { label: '合同结束日期', value: p.contractEndDate || p.contractEnd },
        { label: '合作状态', value: p.status === '0' ? '正常合作' : (p.status === '1' ? '停用' : '-') }
      ]
    }
  },
  onLoad() {
    getInfo().then(res => {
      const d = res.data || {}
      this.info = d.carrier || d || {}
    }).catch(() => {})
    getProfile().then(res => { this.profile = res.data || {} }).catch(() => {})
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding: 24rpx; box-sizing: border-box; }
.card { background: #fff; border-radius: 18rpx; padding: 8rpx 24rpx; }
.row { display: flex; justify-content: space-between; padding: 26rpx 0; border-bottom: 1rpx solid #f1f5f9; }
.row:last-child { border-bottom: none; }
.k { font-size: 27rpx; color: #64748b; flex-shrink: 0; margin-right: 20rpx; }
.v { font-size: 27rpx; color: #1e2a3b; text-align: right; flex: 1; word-break: break-all; }
</style>
