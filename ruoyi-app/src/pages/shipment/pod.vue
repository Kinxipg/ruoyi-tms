<template>
  <view class="page">
    <scroll-view scroll-y class="body">
      <view class="head">
        <text class="head-no">{{ shipment.shipmentNo || '' }}</text>
        <text class="head-sub">计划总量 {{ shipment.planShipQty || 0 }} 吨 · {{ shipment.driverName || '-' }} / {{ shipment.plateNo || '-' }}</text>
      </view>

      <!-- 回单状态提示 -->
      <view v-if="existing" class="banner" :class="'b-' + existing.auditStatus">
        <text class="banner-title">{{ auditTitle }}</text>
        <text class="banner-text" v-if="existing.auditStatus === '2'">驳回原因：{{ existing.auditRemark || '（未填写）' }}</text>
        <text class="banner-text" v-else-if="existing.auditStatus === '0'">回单已于 {{ existing.submitTime }} 提交，请等待管理员审核，审核通过后运单自动变为已签收。</text>
        <text class="banner-text" v-else>审核时间 {{ existing.auditTime || '-' }}，审核意见：{{ existing.auditRemark || '无' }}</text>
      </view>

      <view class="card">
        <view class="field">
          <text class="label">签收数量（吨） <text class="req">*</text></text>
          <input class="input" type="digit" v-model="form.signQty" placeholder="请输入实际签收数量"
            placeholder-class="ph" :disabled="locked" />
          <text class="hint">不得大于计划总量 {{ shipment.planShipQty || 0 }} 吨</text>
        </view>

        <view class="field">
          <text class="label">公司磅单号</text>
          <input class="input" v-model="form.companyPodNo" placeholder="选填，例如 GS-20261130-1001" placeholder-class="ph"
            :disabled="locked" maxlength="40" />
        </view>

        <view class="field">
          <text class="label">签收单照片 <text class="req">*</text></text>
          <view class="uploader">
            <view v-if="form.signPhoto" class="upload-item">
              <image class="upload-img" :src="fullUrl(form.signPhoto)" mode="aspectFill" @click="preview(form.signPhoto)"></image>
              <view v-if="!locked" class="upload-del" @click="form.signPhoto = ''">×</view>
            </view>
            <view v-else class="upload-add" @click="choose('sign')">
              <text class="upload-plus">+</text>
              <text class="upload-tip">拍照/选图</text>
            </view>
          </view>
        </view>

        <view class="field">
          <text class="label">复磅单照片 <text class="req">*</text></text>
          <view class="uploader">
            <view v-if="form.reweightPhoto" class="upload-item">
              <image class="upload-img" :src="fullUrl(form.reweightPhoto)" mode="aspectFill" @click="preview(form.reweightPhoto)"></image>
              <view v-if="!locked" class="upload-del" @click="form.reweightPhoto = ''">×</view>
            </view>
            <view v-else class="upload-add" @click="choose('reweight')">
              <text class="upload-plus">+</text>
              <text class="upload-tip">拍照/选图</text>
            </view>
          </view>
        </view>

        <view class="field">
          <text class="label">备注</text>
          <textarea class="textarea" v-model="form.remark" placeholder="选填，如数量差异说明" placeholder-class="ph"
            :disabled="locked" maxlength="200"></textarea>
        </view>
      </view>

      <view class="gap"></view>
    </scroll-view>

    <view class="footer">
      <button class="btn primary" :loading="submitting" :disabled="locked || submitting" @click="submit">
        {{ locked ? (existing && existing.auditStatus === '0' ? '回单待审核' : '回单已审核通过') : '提交回单' }}
      </button>
    </view>
  </view>
</template>

<script>
import { getShipment, submitPodByUrl, uploadImage, fullUrl } from '@/api/tms'

export default {
  data() {
    return {
      shipmentId: null,
      shipment: {},
      existing: null,
      form: {
        signQty: '',
        companyPodNo: '',
        signPhoto: '',
        reweightPhoto: '',
        remark: ''
      },
      submitting: false
    }
  },
  computed: {
    locked() {
      return !!this.existing && (this.existing.auditStatus === '0' || this.existing.auditStatus === '1')
    },
    auditTitle() {
      if (!this.existing) return ''
      return { '0': '回单待审核', '1': '回单审核通过', '2': '回单被驳回，请修改后重新提交' }[this.existing.auditStatus] || ''
    }
  },
  onLoad(options) {
    this.shipmentId = options.shipmentId
    this.getDetail()
  },
  methods: {
    fullUrl,
    getDetail() {
      uni.showLoading({ title: '加载中' })
      getShipment(this.shipmentId).then(res => {
        const data = res.data || {}
        this.shipment = data.shipment || {}
        this.existing = data.pod || null
        if (this.existing) {
          this.form.signQty = this.existing.signQty != null ? String(this.existing.signQty) : ''
          this.form.companyPodNo = this.existing.companyPodNo || ''
          this.form.signPhoto = this.existing.signPhoto || ''
          this.form.reweightPhoto = this.existing.reweightPhoto || ''
          this.form.remark = this.existing.remark || ''
        } else if (this.shipment.companyPodNo) {
          this.form.companyPodNo = this.shipment.companyPodNo
        }
        uni.hideLoading()
      }).catch(() => {
        uni.hideLoading()
      })
    },
    choose(kind) {
      uni.chooseImage({
        count: 1,
        sizeType: ['compressed'],
        sourceType: ['camera', 'album'],
        success: (res) => {
          const path = res.tempFilePaths[0]
          uni.showLoading({ title: '上传中' })
          uploadImage(path).then(url => {
            if (kind === 'sign') {
              this.form.signPhoto = url
            } else {
              this.form.reweightPhoto = url
            }
            uni.hideLoading()
          }).catch(err => {
            uni.hideLoading()
            uni.showToast({ title: err.message || '上传失败', icon: 'none' })
          })
        }
      })
    },
    preview(url) {
      uni.previewImage({ urls: [fullUrl(url)] })
    },
    submit() {
      if (this.locked) return
      const qty = Number(this.form.signQty)
      if (!this.form.signQty || isNaN(qty) || qty <= 0) {
        uni.showToast({ title: '请输入签收数量', icon: 'none' })
        return
      }
      const planQty = Number(this.shipment.planShipQty || 0)
      if (planQty > 0 && qty > planQty) {
        uni.showToast({ title: '签收数量不能大于计划总量 ' + planQty, icon: 'none' })
        return
      }
      if (!this.form.signPhoto) {
        uni.showToast({ title: '请上传签收单照片', icon: 'none' })
        return
      }
      if (!this.form.reweightPhoto) {
        uni.showToast({ title: '请上传复磅单照片', icon: 'none' })
        return
      }
      this.submitting = true
      submitPodByUrl({
        shipmentId: Number(this.shipmentId),
        signQty: qty,
        companyPodNo: this.form.companyPodNo || null,
        signPhoto: this.form.signPhoto,
        reweightPhoto: this.form.reweightPhoto,
        remark: this.form.remark || null
      }).then(() => {
        this.submitting = false
        uni.showToast({ title: '上传成功，等待审核', icon: 'none' })
        setTimeout(() => uni.navigateBack(), 800)
      }).catch(() => {
        this.submitting = false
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
.banner {
  margin: 20rpx 24rpx 0;
  padding: 22rpx;
  border-radius: 16rpx;
}
.b-0 {
  background: #fdf6ec;
}
.b-1 {
  background: #eefbe9;
}
.b-2 {
  background: #fdecec;
}
.banner-title {
  display: block;
  font-size: 26rpx;
  font-weight: 600;
  color: #172b46;
  margin-bottom: 8rpx;
}
.banner-text {
  font-size: 23rpx;
  color: #7a8599;
  line-height: 36rpx;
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
.input {
  height: 84rpx;
  background: #f5f9ff;
  border-radius: 14rpx;
  padding: 0 24rpx;
  font-size: 28rpx;
  color: #172b46;
}
.textarea {
  width: 100%;
  height: 140rpx;
  background: #f5f9ff;
  border-radius: 14rpx;
  padding: 20rpx 24rpx;
  font-size: 28rpx;
  color: #172b46;
  box-sizing: border-box;
}
.ph {
  color: #9aa9bc;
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
