<template>
  <view class="page">
    <view class="card">
      <view class="card-title">提货确认</view>
      <view class="row"><text class="k">运单号</text><text class="v">{{ s.shipmentNo }}</text></view>
      <view class="row"><text class="k">车牌号 / 司机</text><text class="v">{{ s.plateNo || '-' }} · {{ s.driverName || '-' }}</text></view>
      <view class="row"><text class="k">计划总重量</text><text class="v">{{ planTotalWeight }} 吨</text></view>

      <view class="field">
        <text class="label">计划发货量（吨）<text class="muted">（选填，须大于 0）</text></text>
        <input class="input" type="digit" v-model="form.planShipQty" placeholder="默认取运单计划总重量" />
      </view>

      <view class="field">
        <text class="label">发货时间</text>
        <view class="date-row">
          <picker mode="date" :value="shipDate" @change="e => shipDate = e.detail.value">
            <view class="picker-box">{{ shipDate }} ▾</view>
          </picker>
          <picker mode="time" :value="shipTimePart" @change="e => shipTimePart = e.detail.value">
            <view class="picker-box">{{ shipTimePart }} ▾</view>
          </picker>
        </view>
      </view>

      <view class="field">
        <text class="label">公司磅单号（选填）</text>
        <input class="input" v-model="form.companyPodNo" placeholder="请输入公司磅单号" maxlength="50" />
      </view>

      <view class="field">
        <text class="label">磅单图片（必传，上传失败将中止提货）</text>
        <view class="upload-area">
          <view v-if="previewSrc" class="img-wrap">
            <image :src="previewSrc" mode="aspectFill" class="preview" @click="previewImg" />
            <view class="re-upload" @click="choosePhoto">重新选择</view>
          </view>
          <view v-else class="upload-btn" @click="choosePhoto">
            <text class="plus">+</text>
            <text>{{ uploading ? '上传中...' : '上传磅单图片' }}</text>
          </view>
        </view>
      </view>
    </view>

    <view class="submit-btn" :class="{ disabled: submitting || uploading }" @click="submit">{{ submitting ? '提交中...' : '确认提货' }}</view>
  </view>
</template>

<script>
import { getShipment, pickupShipment, uploadImage, fullUrl } from '@/api/tms'

export default {
  data() {
    return {
      shipmentId: null,
      s: {},
      shipDate: '',
      shipTimePart: '',
      form: { planShipQty: '', companyPodNo: '', pickupPhoto: '' },
      localPendingPath: '',
      previewSrc: '',
      uploading: false,
      submitting: false
    }
  },
  computed: {
    planTotalWeight() {
      const ptw = Number(this.s.planTotalWeight)
      return ptw > 0 ? this.s.planTotalWeight : (this.s.planShipQty || '-')
    }
  },
  onLoad(options) {
    this.shipmentId = options.id || options.shipmentId
    const now = new Date()
    this.shipDate = this.fmtDate(now)
    this.shipTimePart = this.fmtTime(now)
    getShipment(this.shipmentId).then(res => {
      this.s = (res.data && res.data.shipment) || {}
      const def = this.planTotalWeight
      this.form.planShipQty = def ? String(def) : ''
      this.form.companyPodNo = this.s.companyPodNo || ''
      if (this.s.shipTime) {
        const parts = String(this.s.shipTime).split(' ')
        this.shipDate = parts[0].replace(/\//g, '-')
        if (parts[1]) this.shipTimePart = parts[1].slice(0, 5)
      }
    })
  },
  methods: {
    fmtDate(d) {
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    },
    fmtTime(d) {
      return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
    },
    choosePhoto() {
      if (this.uploading) return
      uni.chooseImage({
        count: 1,
        sizeType: ['compressed'],
        sourceType: ['album', 'camera'],
        success: (res) => {
          const path = res.tempFilePaths[0]
          this.localPendingPath = path
          this.previewSrc = path
          this.uploadPhoto(path)
        }
      })
    },
    uploadPhoto(path) {
      this.uploading = true
      return uploadImage(path).then(url => {
        this.form.pickupPhoto = url
        this.localPendingPath = ''
        this.previewSrc = fullUrl(url)
        this.uploading = false
        return url
      }).catch(err => {
        this.uploading = false
        this.form.pickupPhoto = ''
        uni.showToast({ title: (err && err.message) || '磅单图片上传失败', icon: 'none' })
        throw err
      })
    },
    previewImg() {
      if (this.previewSrc) uni.previewImage({ urls: [this.previewSrc] })
    },
    submit() {
      if (this.submitting || this.uploading) return
      const qty = this.form.planShipQty
      if (qty !== '' && qty !== null && !(Number(qty) > 0)) {
        return uni.showToast({ title: '计划发货量须为大于 0 的数字', icon: 'none' })
      }
      if (!this.shipDate || !this.shipTimePart) {
        return uni.showToast({ title: '请选择发货时间', icon: 'none' })
      }
      const doSubmit = (photoUrl) => {
        if (!photoUrl) {
          uni.showToast({ title: '请上传磅单图片', icon: 'none' })
          return
        }
        this.submitting = true
        const data = {
          shipmentId: Number(this.shipmentId),
          shipTime: `${this.shipDate} ${this.shipTimePart}:00`,
          companyPodNo: this.form.companyPodNo || undefined,
          pickupPhoto: photoUrl
        }
        if (qty !== '' && qty !== null && qty !== undefined) data.planShipQty = Number(qty)
        pickupShipment(data).then(() => {
          this.submitting = false
          uni.showToast({ title: '提货成功', icon: 'success' })
          setTimeout(() => uni.navigateBack(), 900)
        }).catch(e => {
          this.submitting = false
          uni.showModal({ title: '提货确认失败', content: (e && e.message) || '提交失败，请稍后重试', showCancel: false })
        })
      }
      // 图片必须先上传成功拿到服务器 URL，失败立即中止，绝不调用提货接口
      if (this.localPendingPath) {
        this.uploadPhoto(this.localPendingPath).then(doSubmit).catch(() => {
          uni.showModal({ title: '图片上传失败', content: '磅单图片上传失败，本次提货已中止且运单状态未变更，请重新上传后再试。', showCancel: false })
        })
      } else {
        doSubmit(this.form.pickupPhoto)
      }
    }
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding: 24rpx; box-sizing: border-box; }
.card { background: #fff; border-radius: 18rpx; padding: 28rpx; }
.card-title { font-size: 32rpx; font-weight: 700; color: #1e293b; margin-bottom: 20rpx; }
.row { display: flex; justify-content: space-between; font-size: 26rpx; padding: 12rpx 0; }
.k { color: #64748b; }
.v { color: #1e293b; font-weight: 500; }
.field { margin-top: 26rpx; }
.label { display: block; font-size: 27rpx; color: #334155; margin-bottom: 14rpx; font-weight: 500; }
.muted { color: #94a3b8; font-size: 23rpx; font-weight: 400; }
.input { background: #f8fafc; border: 1rpx solid #e2e8f0; border-radius: 12rpx; padding: 20rpx; font-size: 28rpx; }
.date-row { display: flex; gap: 20rpx; }
.picker-box { background: #f8fafc; border: 1rpx solid #e2e8f0; border-radius: 12rpx; padding: 20rpx 34rpx; font-size: 28rpx; color: #1e293b; }
.upload-area { margin-top: 8rpx; }
.upload-btn { border: 2rpx dashed #cbd5e1; border-radius: 16rpx; height: 260rpx; display: flex; flex-direction: column; align-items: center; justify-content: center; color: #64748b; font-size: 26rpx; background: #f8fafc; }
.plus { font-size: 60rpx; color: #2f63d9; margin-bottom: 10rpx; }
.preview { width: 100%; height: 380rpx; border-radius: 14rpx; background: #f1f5f9; }
.re-upload { text-align: center; color: #2f63d9; font-size: 25rpx; margin-top: 12rpx; }
.submit-btn { margin-top: 40rpx; background: #2f63d9; color: #fff; text-align: center; padding: 28rpx; border-radius: 999rpx; font-size: 30rpx; font-weight: 600; }
.submit-btn.disabled { opacity: 0.6; }
</style>
