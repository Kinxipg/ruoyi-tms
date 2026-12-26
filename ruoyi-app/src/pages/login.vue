<template>
  <view class="login">
    <view class="bg"></view>
    <view class="brand">
      <view class="logo">TMS</view>
      <view class="title">运输管理系统</view>
      <view class="subtitle">承运商工作台</view>
    </view>

    <view class="card">
      <view class="field">
        <text class="label">承运商账号</text>
        <input class="input" v-model="form.username" placeholder="请输入登录账号" placeholder-class="ph" maxlength="30" />
      </view>
      <view class="field">
        <text class="label">登录密码</text>
        <input class="input" v-model="form.password" password placeholder="请输入登录密码" placeholder-class="ph" maxlength="30" />
      </view>

      <button class="btn" :loading="loading" :disabled="loading" @click="handleLogin">
        {{ loading ? '登录中...' : '登 录' }}
      </button>

      <view class="tip">
        <text class="tip-title">演示账号</text>
        <text class="tip-line">宁波顺达物流　carrier01 / 111111</text>
        <text class="tip-line">上海捷运物流　carrier02 / 111111</text>
      </view>
    </view>

    <view class="agreement-row">
      <text>登录即代表你已阅读并同意</text>
      <text class="agreement-link" @click="showAgreement('用户协议')">《用户协议》</text>
      <text>和</text>
      <text class="agreement-link" @click="showAgreement('隐私协议')">《隐私协议》</text>
    </view>
    <view class="footer">© 2026 TMS 运输管理系统</view>
  </view>
</template>

<script>
import { getToken } from '@/utils/auth'

export default {
  data() {
    return {
      loading: false,
      form: {
        username: '',
        password: ''
      }
    }
  },
  onLoad() {
    if (getToken()) {
      this.toHome()
    }
  },
  methods: {
    showAgreement(type) {
      const content = type === '用户协议'
        ? '1. 本工作台仅供授权承运商管理本企业运单、驾驶员与车辆档案使用。\n2. 请妥善保管登录账号，禁止转借他人或用于非授权用途。\n3. 派车、提货与回单提交须确保信息真实准确，审核结果以管理后台确认为准。'
        : '1. 我们仅在履约运输业务范围内收集和使用承运商联系人、司机及车辆信息。\n2. 身份证号、手机号等敏感信息仅在授权接口中传输并做脱敏与加密存储保护。\n3. 未经你的授权，我们不会向无关第三方提供你的个人信息，法律法规另有规定的除外。'
      uni.showModal({ title: type, content: content, showCancel: false, confirmText: '我知道了' })
    },
    toHome() {
      uni.switchTab({ url: '/pages/index' })
    },
    handleLogin() {
      if (!this.form.username) {
        uni.showToast({ title: '请输入登录账号', icon: 'none' })
        return
      }
      if (!this.form.password) {
        uni.showToast({ title: '请输入登录密码', icon: 'none' })
        return
      }
      this.loading = true
      this.$store.dispatch('Login', this.form).then(() => {
        this.loading = false
        uni.showToast({ title: '登录成功', icon: 'success' })
        setTimeout(() => this.toHome(), 300)
      }).catch(() => {
        this.loading = false
      })
    }
  }
}
</script>

<style lang="scss" scoped>
.login {
  position: relative;
  min-height: 100vh;
  background-color: #f1f5fa;
  padding: 0 48rpx;
  box-sizing: border-box;
}
.bg {
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
  height: 520rpx;
  background: linear-gradient(160deg, #2f63d9 0%, #2450b3 100%);
  border-bottom-left-radius: 60rpx;
  border-bottom-right-radius: 60rpx;
}
.brand {
  position: relative;
  padding: 140rpx 0 60rpx;
  color: #ffffff;
}
.logo {
  width: 116rpx;
  height: 116rpx;
  line-height: 116rpx;
  text-align: center;
  border-radius: 30rpx;
  background: rgba(255, 255, 255, 0.18);
  border: 2rpx solid rgba(255, 255, 255, 0.5);
  font-size: 44rpx;
  font-weight: 700;
  letter-spacing: 2rpx;
}
.title {
  margin-top: 36rpx;
  font-size: 48rpx;
  font-weight: 700;
  letter-spacing: 2rpx;
}
.subtitle {
  margin-top: 12rpx;
  font-size: 26rpx;
  opacity: 0.85;
}
.card {
  position: relative;
  background: #ffffff;
  border-radius: 24rpx;
  padding: 44rpx 40rpx 36rpx;
  box-shadow: 0 12rpx 40rpx rgba(31, 95, 180, 0.12);
}
.field {
  margin-bottom: 32rpx;
}
.label {
  display: block;
  font-size: 26rpx;
  color: #33465f;
  margin-bottom: 14rpx;
}
.input {
  height: 92rpx;
  background: #f5f9ff;
  border-radius: 14rpx;
  padding: 0 26rpx;
  font-size: 30rpx;
  color: #172b46;
}
.ph {
  color: #9aa9bc;
}
.btn {
  margin-top: 16rpx;
  height: 92rpx;
  line-height: 92rpx;
  border-radius: 14rpx;
  background: linear-gradient(135deg, #2f63d9 0%, #2450b3 100%);
  color: #ffffff;
  font-size: 32rpx;
  font-weight: 600;
  border: none;
}
.btn::after {
  border: none;
}
.tip {
  margin-top: 34rpx;
  padding: 24rpx;
  background: #f5f9ff;
  border-radius: 14rpx;
  border: 2rpx dashed #cfe0f7;
}
.tip-title {
  display: block;
  font-size: 24rpx;
  color: #2f63d9;
  font-weight: 600;
  margin-bottom: 10rpx;
}
.tip-line {
  display: block;
  font-size: 24rpx;
  color: #7a8599;
  line-height: 40rpx;
}
.agreement-row {
  margin-top: 32rpx;
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  align-items: center;
  font-size: 24rpx;
  color: #64748b;
}
.agreement-link {
  color: #2563eb;
  font-weight: 600;
}
.footer {
  position: relative;
  margin-top: 60rpx;
  text-align: center;
  font-size: 22rpx;
  color: #9aa9bc;
  padding-bottom: 40rpx;
}
</style>
