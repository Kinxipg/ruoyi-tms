<template>
  <view class="page">
    <!-- 审核状态提示卡 -->
    <view v-if="existing" class="status-banner" :class="'ab-' + existing.auditStatus">
      <view class="sb-title">{{ bannerTitle }}</view>
      <view class="sb-desc" v-if="existing.auditStatus === '0'">回单已提交，请耐心等待管理员审核，审核通过前无法重复提交。</view>
      <view class="sb-desc" v-else-if="existing.auditStatus === '1'">回单已审核通过，无需重复提交。</view>
      <view class="sb-desc reject" v-else>驳回原因：{{ existing.auditRemark || '未填写具体原因，请联系管理员' }}</view>
    </view>

    <view class="card">
      <view class="row"><text class="k">运单号</text><text class="v">{{ s.shipmentNo }}</text></view>
      <view class="row"><text class="k">计划总重量</text><text class="v">{{ compareWeight }} 吨</text></view>

      <view class="field">
        <text class="label">签收数量（吨）<text class="star">*</text></text>
        <input class="input" type="digit" :disabled="locked" v-model="form.signQty" placeholder="请输入签收数量" @input="onQtyInput" />
      </view>

      <view class="field">
        <text class="label">公司磅单号</text>
        <input class="input" :disabled="locked" v-model="form.companyPodNo" placeholder="选填，请输入公司磅单号" maxlength="50" />
      </view>

      <view class="field">
        <text class="label">签收单照片<text class="star">*</text></text>
        <view class="img-box">
          <block v-if="form.signPhoto || local.signPhoto">
            <image :src="previewOf('signPhoto')" mode="aspectFill" class="img" @click="preview('signPhoto')" />
            <view v-if="!locked" class="btn-mini" @click="choose('signPhoto')">更换照片</view>
          </block>
          <view v-else class="uploader" @click="choose('signPhoto')">
            <text class="plus">+</text><text>上传签收单照片</text>
          </view>
        </view>
      </view>

      <view class="field">
        <text class="label">复磅单照片<text v-if="reweightRequired" class="star">*</text><text class="muted">（条件必填）</text></text>
        <view class="hint-text">签收数量与计划总重量不一致时需上传复磅单照片；两者一致时可不传。</view>
        <view class="img-box">
          <block v-if="form.reweightPhoto || local.reweightPhoto">
            <image :src="previewOf('reweightPhoto')" mode="aspectFill" class="img" @click="preview('reweightPhoto')" />
            <view v-if="!locked" class="btn-mini" @click="choose('reweightPhoto')">更换照片</view>
          </block>
          <view v-else class="uploader" @click="choose('reweightPhoto')">
            <text class="plus">+</text><text>上传复磅单照片</text>
          </view>
        </view>
      </view>

      <view class="field">
        <text class="label">备注</text>
        <textarea class="textarea" :disabled="locked" v-model="form.remark" placeholder="选填，补充说明" maxlength="200" />
      </view>
    </view>

    <button class="submit" :class="{ disabled: locked || submitting }" :disabled="locked || submitting" @click="submit">{{ submitLabel }}</button>
  </view>
</template>

<script>
import { getShipment, submitPodByUrl, uploadImage, fullUrl } from '@/api/tms'

export default {
  data() {
    return {
      shipmentId: null,
      s: {},
      existing: null,
      form: { signQty: '', companyPodNo: '', signPhoto: '', reweightPhoto: '', remark: '' },
      local: { signPhoto: '', reweightPhoto: '' },
      uploading: { signPhoto: false, reweightPhoto: false },
      submitting: false
    }
  },
  computed: {
    locked() {
      return !!(this.existing && (this.existing.auditStatus === '0' || this.existing.auditStatus === '1'))
    },
    compareWeight() {
      const ptw = Number(this.s.planTotalWeight)
      return ptw > 0 ? ptw : Number(this.s.planShipQty || 0)
    },
    reweightRequired() {
      if (this.form.signQty === '' || this.form.signQty === null) return false
      return Number(this.form.signQty) !== this.compareWeight
    },
    bannerTitle() {
      if (!this.existing) return ''
      return ({ '0': '回单审核中', '1': '回单审核已通过', '2': '回单审核未通过（已驳回）' })[this.existing.auditStatus] || '回单信息'
    },
    submitLabel() {
      if (this.submitting) return '提交中...'
      if (this.existing && this.existing.auditStatus === '0') return '审核中，暂不可提交'
      if (this.existing && this.existing.auditStatus === '1') return '回单已通过审核'
      return this.existing && this.existing.auditStatus === '2' ? '重新提交回单' : '提交回单'
    }
  },
  onLoad(options) {
    this.shipmentId = options.id || options.shipmentId
    this.load()
  },
  methods: {
    load() {
      getShipment(this.shipmentId).then(res => {
        const d = res.data || {}
        this.s = d.shipment || {}
        this.existing = d.pod || null
        if (this.existing) {
          this.form.signQty = this.existing.signQty !== undefined && this.existing.signQty !== null ? String(this.existing.signQty) : ''
          this.form.companyPodNo = this.existing.companyPodNo || ''
          this.form.signPhoto = this.existing.signPhoto || ''
          this.form.reweightPhoto = this.existing.reweightPhoto || ''
          this.form.remark = this.existing.remark || ''
        } else {
          this.form.signQty = this.compareWeight > 0 ? String(this.compareWeight) : ''
          this.form.companyPodNo = this.s.companyPodNo || ''
        }
      })
    },
    onQtyInput() {},
    previewOf(key) {
      return this.local[key] ? this.local[key] : fullUrl(this.form[key])
    },
    preview(key) {
      uni.previewImage({ urls: [this.previewOf(key)] })
    },
    choose(key) {
      if (this.locked || this.uploading[key]) return
      uni.chooseImage({
        count: 1,
        sizeType: ['compressed'],
        sourceType: ['album', 'camera'],
        success: (res) => {
          const path = res.tempFilePaths[0]
          this.local[key] = path
          this.uploading[key] = true
          uploadImage(path).then(url => {
            this.form[key] = url
            this.local[key] = ''
            this.uploading[key] = false
          }).catch(e => {
            this.uploading[key] = false
            this.local[key] = ''
            uni.showToast({ title: (e && e.message) || '图片上传失败，请重新上传', icon: 'none' })
          })
        }
      })
    },
    submit() {
      if (this.locked) {
        return uni.showToast({ title: '当前审核状态下不可重复提交', icon: 'none' })
      }
      if (this.uploading.signPhoto || this.uploading.reweightPhoto || this.local.signPhoto || this.local.reweightPhoto) {
        return uni.showToast({ title: '图片尚未上传成功，请稍候或重新上传', icon: 'none' })
      }
      if (this.submitting) return
      if (!this.form.signQty || !(Number(this.form.signQty) > 0)) {
        return uni.showToast({ title: '签收数量必须大于 0', icon: 'none' })
      }
      if (Number(this.form.signQty) > Number(this.s.planShipQty || Infinity)) {
        return uni.showToast({ title: '签收数量不能大于计划发货量 ' + this.s.planShipQty, icon: 'none' })
      }
      if (!this.form.signPhoto) {
        return uni.showToast({ title: '请上传签收单照片', icon: 'none' })
      }
      if (this.reweightRequired && !this.form.reweightPhoto) {
        return uni.showToast({ title: '签收数量与计划总重量不一致，请上传复磅单照片', icon: 'none' })
      }
      this.submitting = true
      submitPodByUrl({
        shipmentId: Number(this.shipmentId),
        signQty: Number(this.form.signQty),
        companyPodNo: this.form.companyPodNo || undefined,
        signPhoto: this.form.signPhoto,
        reweightPhoto: this.form.reweightPhoto || undefined,
        remark: this.form.remark || undefined
      }).then(() => {
        this.submitting = false
        uni.showModal({
          title: '提交成功',
          content: '回单已提交，运单状态仍为运输中，待管理员审核通过后变更为已签收。',
          showCancel: false,
          success: () => uni.navigateBack()
        })
      }).catch(e => {
        this.submitting = false
        uni.showModal({ title: '提交失败', content: (e && e.message) || '请稍后重试', showCancel: false })
      })
    }
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding: 24rpx 24rpx 60rpx; box-sizing: border-box; }
.status-banner { border-radius: 16rpx; padding: 24rpx; margin-bottom: 20rpx; }
.ab-0 { background: #fffbeb; border: 1rpx solid #fde68a; }
.ab-1 { background: #f0fdf4; border: 1rpx solid #bbf7d0; }
.ab-2 { background: #fef2f2; border: 1rpx solid #fecaca; }
.sb-title { font-size: 29rpx; font-weight: 700; color: #1e293b; }
.sb-desc { font-size: 25rpx; color: #475569; margin-top: 10rpx; line-height: 1.5; }
.sb-desc.reject { color: #b91c1c; font-weight: 600; }
.card { background: #fff; border-radius: 18rpx; padding: 28rpx; }
.row { display: flex; justify-content: space-between; font-size: 26rpx; padding: 10rpx 0; }
.k { color: #64748b; }
.v { color: #1e293b; font-weight: 600; }
.field { margin-top: 24rpx; }
.label { display: block; font-size: 27rpx; color: #334155; margin-bottom: 12rpx; font-weight: 500; }
.star { color: #ef4444; margin-left: 4rpx; }
.muted { color: #94a3b8; font-size: 23rpx; font-weight: 400; margin-left: 8rpx; }
.hint-text { font-size: 23rpx; color: #64748b; background: #f8fafc; padding: 14rpx 16rpx; border-radius: 10rpx; margin-bottom: 14rpx; line-height: 1.5; }
.input, .textarea { background: #f8fafc; border: 1rpx solid #e2e8f0; border-radius: 12rpx; padding: 20rpx; font-size: 28rpx; width: 100%; box-sizing: border-box; }
.textarea { height: 150rpx; }
.uploader { border: 2rpx dashed #cbd5e1; border-radius: 14rpx; height: 220rpx; display: flex; flex-direction: column; align-items: center; justify-content: center; color: #64748b; font-size: 25rpx; background: #f8fafc; }
.plus { font-size: 54rpx; color: #2f63d9; margin-bottom: 8rpx; }
.img { width: 100%; height: 360rpx; border-radius: 12rpx; background: #f1f5f9; }
.btn-mini { margin-top: 12rpx; text-align: center; color: #2f63d9; font-size: 25rpx; }
.submit { margin-top: 40rpx; background: #2f63d9; color: #fff; border-radius: 999rpx; font-size: 30rpx; font-weight: 600; }
.submit.disabled { background: #cbd5e1; color: #f8fafc; }
</style>
