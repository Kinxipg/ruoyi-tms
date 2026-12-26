<template>
  <view class="page">
    <view class="card">
      <view class="field">
        <text class="label">原密码 <text class="req">*</text></text>
        <input class="input" password v-model="form.oldPassword" placeholder="请输入原密码" placeholder-class="ph" maxlength="20" />
      </view>
      <view class="field">
        <text class="label">新密码 <text class="req">*</text></text>
        <input class="input" password v-model="form.newPassword" placeholder="6-20 位字符" placeholder-class="ph" maxlength="20" />
      </view>
      <view class="field">
        <text class="label">确认新密码 <text class="req">*</text></text>
        <input class="input" password v-model="form.confirmPassword" placeholder="请再次输入新密码" placeholder-class="ph" maxlength="20" />
      </view>
    </view>

    <button class="btn primary" :loading="submitting" :disabled="submitting" @click="submit">确认修改</button>
    <view class="note">修改成功后需要重新登录</view>
  </view>
</template>

<script>
import { updatePwd } from '@/api/tms'

export default {
  data() {
    return {
      form: {
        oldPassword: '',
        newPassword: '',
        confirmPassword: ''
      },
      submitting: false
    }
  },
  methods: {
    submit() {
      if (!this.form.oldPassword) {
        uni.showToast({ title: '请输入原密码', icon: 'none' })
        return
      }
      if (!this.form.newPassword || this.form.newPassword.length < 6 || this.form.newPassword.length > 20) {
        uni.showToast({ title: '新密码长度需为 6-20 位', icon: 'none' })
        return
      }
      if (this.form.newPassword !== this.form.confirmPassword) {
        uni.showToast({ title: '两次输入的新密码不一致', icon: 'none' })
        return
      }
      this.submitting = true
      updatePwd({
        oldPassword: this.form.oldPassword,
        newPassword: this.form.newPassword
      }).then(() => {
        this.submitting = false
        uni.showToast({ title: '修改成功，请重新登录', icon: 'none' })
        setTimeout(() => {
          this.$store.dispatch('LogOut').then(() => {
            uni.reLaunch({ url: '/pages/login' })
          })
        }, 900)
      }).catch(() => {
        this.submitting = false
      })
    }
  }
}
</script>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  background: #f1f5fa;
  padding-top: 24rpx;
  box-sizing: border-box;
}
.card {
  margin: 0 24rpx;
  background: #ffffff;
  border-radius: 20rpx;
  padding: 10rpx 26rpx 26rpx;
}
.field {
  padding-top: 26rpx;
}
.label {
  display: block;
  font-size: 26rpx;
  color: #33465f;
  margin-bottom: 14rpx;
}
.req {
  color: #d94a4a;
}
.input {
  height: 84rpx;
  background: #f5f9ff;
  border-radius: 14rpx;
  padding: 0 24rpx;
  font-size: 28rpx;
  color: #172b46;
}
.ph {
  color: #9aa9bc;
}
.btn {
  margin: 34rpx 24rpx 0;
  height: 88rpx;
  line-height: 88rpx;
  border-radius: 44rpx;
  font-size: 30rpx;
}
.btn::after {
  border: none;
}
.primary {
  background: linear-gradient(135deg, #2f63d9 0%, #2450b3 100%);
  color: #ffffff;
}
.note {
  margin-top: 22rpx;
  text-align: center;
  font-size: 22rpx;
  color: #9aa9bc;
}
</style>
