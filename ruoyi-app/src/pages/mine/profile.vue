<template>
  <view class="page">
    <view class="tip">企业名称、统一信用代码等核心信息由管理端维护，以下联系方式可自行修改。</view>
    <view class="form-card">
      <view class="item">
        <text class="label">联系人</text>
        <input class="input" v-model="form.contactPerson" placeholder="请输入联系人姓名" maxlength="30" />
      </view>
      <view class="item">
        <text class="label">联系电话</text>
        <input class="input" type="number" v-model="form.contactPhone" placeholder="请输入联系电话" maxlength="20" />
      </view>
      <view class="item">
        <text class="label">邮箱</text>
        <input class="input" v-model="form.email" placeholder="请输入电子邮箱（选填）" maxlength="60" />
      </view>
      <view class="item">
        <text class="label">联系地址</text>
        <input class="input" v-model="form.address" placeholder="请输入联系地址（选填）" maxlength="100" />
      </view>
    </view>
    <view class="submit-btn" :class="{ disabled: submitting }" @click="submit">{{ submitting ? '保存中...' : '保存修改' }}</view>
  </view>
</template>

<script>
import { getProfile, updateProfile } from '@/api/tms'

export default {
  data() {
    return {
      form: { contactPerson: '', contactPhone: '', email: '', address: '' },
      submitting: false
    }
  },
  onLoad() {
    getProfile().then(res => {
      const d = res.data || {}
      this.form = { contactPerson: d.contactPerson || '', contactPhone: d.contactPhone || '', email: d.email || '', address: d.address || '' }
    })
  },
  methods: {
    submit() {
      if (this.submitting) return
      if (!this.form.contactPerson.trim()) return uni.showToast({ title: '请输入联系人姓名', icon: 'none' })
      if (!this.form.contactPhone.trim()) return uni.showToast({ title: '请输入联系电话', icon: 'none' })
      if (!/^1[3-9]\d{9}$/.test(this.form.contactPhone) && !/^0\d{2,3}-?\d{7,8}$/.test(this.form.contactPhone)) {
        return uni.showToast({ title: '请输入正确的手机号或座机号', icon: 'none' })
      }
      if (this.form.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(this.form.email)) {
        return uni.showToast({ title: '邮箱格式不正确', icon: 'none' })
      }
      this.submitting = true
      updateProfile(this.form).then(() => {
        this.submitting = false
        uni.showToast({ title: '资料修改成功', icon: 'success' })
        setTimeout(() => uni.navigateBack(), 900)
      }).catch(e => {
        this.submitting = false
        if (e && e.message) uni.showToast({ title: e.message, icon: 'none' })
      })
    }
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding: 24rpx; box-sizing: border-box; }
.tip { background: #eff6ff; color: #2563eb; font-size: 24rpx; padding: 22rpx; border-radius: 14rpx; line-height: 1.5; margin-bottom: 24rpx; }
.form-card { background: #fff; border-radius: 18rpx; overflow: hidden; }
.item { padding: 26rpx 24rpx; border-bottom: 1rpx solid #f1f5f9; }
.item:last-child { border-bottom: none; }
.label { display: block; font-size: 26rpx; color: #475569; margin-bottom: 14rpx; }
.input { font-size: 30rpx; color: #1e2a3b; }
.submit-btn { margin-top: 40rpx; background: #2f63d9; color: #fff; text-align: center; padding: 28rpx; border-radius: 16rpx; font-size: 30rpx; font-weight: 600; }
.submit-btn.disabled { opacity: 0.6; }
</style>
