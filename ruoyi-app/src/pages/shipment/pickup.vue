<template>
  <view class="page">
    <scroll-view scroll-y class="body">
      <view class="head">
        <text class="head-no">{{ shipment.shipmentNo || '' }}</text>
        <text class="head-sub">计划发货量 {{ shipment.planShipQty || 0 }} 吨 · 司机 {{ shipment.driverName || '-' }} / {{ shipment.plateNo || '-' }}</text>
      </view>

      <view class="card">
        <view class="field">
          <text class="label">发货时间 <text class="req">*</text></text>
          <view class="picker-row">
            <picker mode="date" :value="dateValue" @change="onDateChange">
              <view class="picker half">
                <text class="picker-text">{{ dateValue }}</text>
                <text class="picker-arrow">›</text>
              </view>
            </picker>
            <picker mode="time" :value="timeValue" @change="onTimeChange">
              <view class="picker half">
                <text class="picker-text">{{ timeValue }}</text>
                <text class="picker-arrow">›</text>
              </view>
            </picker>
          </view>
          <text class="hint">默认当前时间，可按实际装车时间调整</text>
        </view>

        <view class="field">
          <text class="label">公司磅单号</text>
          <input class="input" v-model="form.companyPodNo" placeholder="选填，例如 GS-20261130-1001" placeholder-class="ph" maxlength="40" />
        </view>

        <view class="field">
          <text class="label">计划发货量</text>
          <view class="readonly">{{ shipment.planShipQty || 0 }} 吨</view>
        </view>

        <view class="field">
          <text class="label">磅单图片（选填）</text>
          <view class="uploader">
            <view v-if="form.pickupPhoto" class="upload-item">
              <image class="upload-img" :src="fullUrl(form.pickupPhoto)" mode="aspectFill" @click="preview"></image>
              <view class="upload-del" @click="form.pickupPhoto = ''">×</view>
            </view>
            <view v-else class="upload-add" @click="chooseImage">
              <text class="upload-plus">+</text>
              <text class="upload-tip">上传磅单</text>
            </view>
          </view>
        </view>
      </view>

      <view class="note">
        <text class="note-title">提货确认说明</text>
        <text class="note-line">1. 确认提货后运单状态变更为「运输中」；</text>
        <text class="note-line">2. 发货时间将作为运单的提货时间记录；</text>
        <text class="note-line">3. 图片上传失败不会影响状态变更，可稍后补传。</text>
      </view>

      <view class="gap"></view>
    </scroll-view>

    <view class="footer">
      <button class="btn primary" :loading="submitting" :disabled="submitting" @click="submit">确认提货</button>
    </view>
  </view>
</template>

<script>
import { getShipment, pickupShipment, uploadImage, fullUrl } from '@/api/tms'

function pad(n) {
  return n < 10 ? '0' + n : '' + n
}

export default {
  data() {
    const now = new Date()
    return {
      shipmentId: null,
      shipment: {},
      dateValue: now.getFullYear() + '-' + pad(now.getMonth() + 1) + '-' + pad(now.getDate()),
      timeValue: pad(now.getHours()) + ':' + pad(now.getMinutes()),
      form: {
        companyPodNo: '',
        pickupPhoto: ''
      },
      submitting: false,
      uploading: false
    }
  },
  onLoad(options) {
    this.shipmentId = options.shipmentId
    this.getShipment()
  },
  methods: {
    fullUrl,
    getShipment() {
      getShipment(this.shipmentId).then(res => {
        const data = res.data || {}
        this.shipment = data.shipment || {}
        if (this.shipment.companyPodNo) {
          this.form.companyPodNo = this.shipment.companyPodNo
        }
      }).catch(() => {})
    },
    onDateChange(e) {
      this.dateValue = e.detail.value
    },
    onTimeChange(e) {
      this.timeValue = e.detail.value
    },
    chooseImage() {
      uni.chooseImage({
        count: 1,
        sizeType: ['compressed'],
        sourceType: ['album', 'camera'],
        success: (res) => {
          const path = res.tempFilePaths[0]
          this.uploading = true
          uni.showLoading({ title: '上传中' })
          uploadImage(path).then(url => {
            this.form.pickupPhoto = url
            uni.hideLoading()
            uni.showToast({ title: '上传成功', icon: 'success' })
          }).catch(err => {
            uni.hideLoading()
            uni.showToast({ title: err.message || '上传失败', icon: 'none' })
          }).then(() => {
            this.uploading = false
          })
        }
      })
    },
    preview() {
      uni.previewImage({ urls: [fullUrl(this.form.pickupPhoto)] })
    },
    submit() {
      if (this.uploading) {
        uni.showToast({ title: '图片上传中，请稍候', icon: 'none' })
        return
      }
      const shipTime = this.dateValue + ' ' + this.timeValue + ':00'
      uni.showModal({
        title: '提货确认',
        content: '确认已于 ' + this.dateValue + ' ' + this.timeValue + ' 完成提货？确认后运单将进入运输中。',
        success: (r) => {
          if (!r.confirm) return
          this.submitting = true
          pickupShipment({
            shipmentId: Number(this.shipmentId),
            shipTime: shipTime,
            companyPodNo: this.form.companyPodNo || null,
            pickupPhoto: this.form.pickupPhoto || null
          }).then(() => {
            this.submitting = false
            uni.showToast({ title: '提货成功', icon: 'success' })
            setTimeout(() => uni.navigateBack(), 700)
          }).catch(() => {
            this.submitting = false
          })
        }
      })
    }
  }
}
</script>

<style lang="scss" scoped>
.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 44px);
  background: #f1f5fa;
}
.body {
  flex: 1;
  padding-top: 20rpx;
  box-sizing: border-box;
}
.head {
  margin: 0 24rpx;
  padding: 26rpx;
  border-radius: 18rpx;
  background: linear-gradient(135deg, #2f63d9 0%, #2450b3 100%);
  color: #ffffff;
}
.head-no {
  display: block;
  font-size: 32rpx;
  font-weight: 600;
}
.head-sub {
  display: block;
  margin-top: 12rpx;
  font-size: 24rpx;
  opacity: 0.9;
}
.card {
  margin: 20rpx 24rpx 0;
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
.picker-row {
  display: flex;
  justify-content: space-between;
}
.half {
  width: 316rpx;
}
.picker {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 84rpx;
  background: #f5f9ff;
  border-radius: 14rpx;
  padding: 0 22rpx;
}
.picker-text {
  font-size: 28rpx;
  color: #172b46;
}
.picker-arrow {
  font-size: 32rpx;
  color: #9aa9bc;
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
.readonly {
  height: 84rpx;
  line-height: 84rpx;
  background: #f5f9ff;
  border-radius: 14rpx;
  padding: 0 24rpx;
  font-size: 28rpx;
  color: #7c8ca4;
}
.hint {
  display: block;
  margin-top: 10rpx;
  font-size: 22rpx;
  color: #9aa9bc;
}
.uploader {
  display: flex;
}
.upload-add {
  width: 200rpx;
  height: 200rpx;
  border-radius: 14rpx;
  background: #f5f9ff;
  border: 2rpx dashed #d6dbe4;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}
.upload-plus {
  font-size: 52rpx;
  color: #9aa9bc;
  line-height: 56rpx;
}
.upload-tip {
  font-size: 22rpx;
  color: #9aa9bc;
}
.upload-item {
  position: relative;
  width: 200rpx;
  height: 200rpx;
}
.upload-img {
  width: 200rpx;
  height: 200rpx;
  border-radius: 14rpx;
  background: #f5f9ff;
}
.upload-del {
  position: absolute;
  top: -12rpx;
  right: -12rpx;
  width: 40rpx;
  height: 40rpx;
  line-height: 36rpx;
  text-align: center;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.55);
  color: #ffffff;
  font-size: 28rpx;
}
.note {
  margin: 20rpx 24rpx 0;
  padding: 24rpx;
  background: #ffffff;
  border-radius: 18rpx;
}
.note-title {
  display: block;
  font-size: 26rpx;
  font-weight: 600;
  color: #172b46;
  margin-bottom: 12rpx;
}
.note-line {
  display: block;
  font-size: 23rpx;
  color: #7c8ca4;
  line-height: 38rpx;
}
.footer {
  padding: 20rpx 24rpx;
  background: #ffffff;
  box-shadow: 0 -2rpx 12rpx rgba(0, 0, 0, 0.05);
}
.btn {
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
.gap {
  height: 30rpx;
}
</style>
