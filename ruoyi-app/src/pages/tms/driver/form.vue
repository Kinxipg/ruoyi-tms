<template>
  <view class="page">
    <scroll-view scroll-y class="body">
      <view class="card">
        <view class="field" :class="{ 'field-hl': assistantHl.driverName }">
          <text class="label">司机姓名 <text class="req">*</text></text>
          <input class="input" v-model="form.driverName" placeholder="请输入司机姓名" placeholder-class="ph" maxlength="20" />
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.phone }">
          <text class="label">手机号码 <text class="req">*</text></text>
          <input class="input" type="number" v-model="form.phone" placeholder="请输入 11 位手机号" placeholder-class="ph" maxlength="11" />
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.idCard }">
          <text class="label">身份证号 <text class="req">*</text></text>
          <input class="input" v-model="form.idCard" placeholder="请输入 18 位身份证号" placeholder-class="ph" maxlength="18" />
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.licenseNo }">
          <text class="label">驾驶证号 <text class="req">*</text></text>
          <input class="input" v-model="form.licenseNo" placeholder="请输入驾驶证号" placeholder-class="ph" maxlength="30" />
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.licenseType }">
          <text class="label">准驾车型 <text class="req">*</text></text>
          <picker mode="selector" :range="licenseTypes" :value="licenseIndex" @change="onLicenseChange">
            <view class="picker">
              <text :class="licenseIndex >= 0 ? 'picker-text' : 'picker-ph'">
                {{ licenseIndex >= 0 ? licenseTypes[licenseIndex] : '请选择准驾车型' }}
              </text>
              <text class="picker-arrow">›</text>
            </view>
          </picker>
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.defaultVehicleId }">
          <text class="label">默认车辆</text>
          <picker mode="selector" :range="vehicleLabels" :value="vehicleIndex" @change="onVehicleChange">
            <view class="picker">
              <text :class="vehicleIndex >= 0 ? 'picker-text' : 'picker-ph'">
                {{ vehicleIndex >= 0 ? vehicleLabels[vehicleIndex] : '请选择默认车辆（可选）' }}
              </text>
              <text class="picker-arrow">›</text>
            </view>
          </picker>
          <text class="hint">派车时若未指定车辆，将自动使用默认车辆</text>
        </view>
        <view class="field row-between">
          <text class="label">状态</text>
          <switch :checked="form.status === '0'" color="#2f63d9" @change="onStatusChange" />
        </view>
        <view class="field">
          <text class="label">身份证照片</text>
          <view class="uploader">
            <view v-if="form.idCardImg" class="upload-item">
              <image class="upload-img" :src="fullUrl(form.idCardImg)" mode="aspectFill" @click="previewImage('idCardImg')"></image>
              <view class="upload-del" @click="form.idCardImg = ''">×</view>
            </view>
            <view v-else class="upload-add" @click="chooseImage('idCardImg')">
              <text class="upload-plus">+</text>
              <text class="upload-tip">上传身份证照片</text>
            </view>
          </view>
        </view>
        <view class="field">
          <text class="label">驾驶证照片</text>
          <view class="uploader">
            <view v-if="form.licenseImg" class="upload-item">
              <image class="upload-img" :src="fullUrl(form.licenseImg)" mode="aspectFill" @click="previewImage('licenseImg')"></image>
              <view class="upload-del" @click="form.licenseImg = ''">×</view>
            </view>
            <view v-else class="upload-add" @click="chooseImage('licenseImg')">
              <text class="upload-plus">+</text>
              <text class="upload-tip">上传驾驶证照片</text>
            </view>
          </view>
        </view>
      </view>
      <view class="gap"></view>
    </scroll-view>

    <view class="footer">
      <button class="btn primary" :loading="submitting" :disabled="submitting" @click="submit">保存</button>
    </view>

    <!-- AI 填报助手：只回填空白字段，不代提交 -->
    <tms-assistant form-key="driver" form-title="司机信息" :form="form" :labels="assistantFieldLabels"
      placeholder="例如：新增司机张伟，手机13800138000，身份证330203199003071232，驾驶证号330203199003071232，准驾A2"
      @apply="onAssistantApply" />
  </view>
</template>

<script>
import { getDriver, addDriver, updateDriver, listVehicle, getDicts, uploadImage, fullUrl } from '@/api/tms'
import TmsAssistant from '@/components/tms-assistant/tms-assistant.vue'
import { assistantFillMixin } from '@/components/tms-assistant/assistantFill'

export default {
  components: { TmsAssistant },
  mixins: [
    assistantFillMixin({
      labels: {
        driverName: '司机姓名',
        phone: '手机号码',
        idCard: '身份证号',
        licenseNo: '驾驶证号',
        licenseType: '准驾车型',
        defaultVehicleId: '默认车辆'
      }
    })
  ],
  data() {
    return {
      // AI 助手用的字段中文名映射
      assistantFieldLabels: {
        driverName: '司机姓名',
        phone: '手机号码',
        idCard: '身份证号',
        licenseNo: '驾驶证号',
        licenseType: '准驾车型',
        defaultVehicleId: '默认车辆',
        status: '状态'
      },
      driverId: null,
      form: {
        driverName: '',
        phone: '',
        idCard: '',
        idCardImg: '',
        licenseNo: '',
        licenseImg: '',
        licenseType: '',
        defaultVehicleId: null,
        status: '0'
      },
      licenseTypes: ['A1', 'A2', 'B2', 'C1'],
      licenseIndex: -1,
      vehicleList: [],
      vehicleIndex: -1,
      submitting: false,
      uploading: false
    }
  },
  computed: {
    vehicleLabels() {
      return this.vehicleList.map(v => v.plateNo)
    }
  },
  onLoad(options) {
    this.driverId = options.driverId || null
    this.getDict()
    this.getVehicles()
    if (this.driverId) {
      this.getDetail()
    }
  },
  methods: {
    fullUrl,
    getDict() {
      getDicts('tms_license_type').then(res => {
        const rows = res.data || []
        if (rows && rows.length) {
          this.licenseTypes = rows.map(r => r.dictLabel)
          this.syncLicenseIndex()
        }
      }).catch(() => {})
    },
    syncLicenseIndex() {
      if (!this.form.licenseType) return
      const idx = this.licenseTypes.indexOf(this.form.licenseType)
      this.licenseIndex = idx
    },
    getVehicles() {
      listVehicle({ status: '0' }).then(res => {
        this.vehicleList = res.data || res.rows || []
        if (this.form.defaultVehicleId) {
          this.vehicleIndex = this.vehicleList.findIndex(v => v.vehicleId === this.form.defaultVehicleId)
        }
      }).catch(() => {})
    },
    getDetail() {
      uni.showLoading({ title: '加载中' })
      getDriver(this.driverId).then(res => {
        const d = res.data || {}
        this.form = {
          driverName: d.driverName || '',
          phone: d.phone || '',
          idCard: d.idCard || '',
          idCardImg: d.idCardImg || '',
          licenseNo: d.licenseNo || '',
          licenseImg: d.licenseImg || '',
          licenseType: d.licenseType || '',
          defaultVehicleId: d.defaultVehicleId || null,
          status: d.status || '0'
        }
        this.syncLicenseIndex()
        if (this.form.defaultVehicleId) {
          this.vehicleIndex = this.vehicleList.findIndex(v => v.vehicleId === this.form.defaultVehicleId)
        }
        uni.hideLoading()
      }).catch(() => {
        uni.hideLoading()
      })
    },
    // AI 助手回调：只填空 + 2 秒高亮，绝不触发保存
    onAssistantApply(values) {
      this.assistantApply(values)
    },
    assistantAfterApply() {
      // picker 的值不在表单里，回填后同步索引，保证选择器显示正确
      this.syncLicenseIndex()
      if (this.form.defaultVehicleId && this.vehicleList.length) {
        this.vehicleIndex = this.vehicleList.findIndex(v => v.vehicleId === this.form.defaultVehicleId)
      }
    },
    onLicenseChange(e) {
      this.licenseIndex = Number(e.detail.value)
      this.form.licenseType = this.licenseTypes[this.licenseIndex]
    },
    onVehicleChange(e) {
      this.vehicleIndex = Number(e.detail.value)
      this.form.defaultVehicleId = this.vehicleList[this.vehicleIndex].vehicleId
    },
    onStatusChange(e) {
      this.form.status = e.detail.value ? '0' : '1'
    },
    chooseImage(field) {
      if (this.uploading) return
      uni.chooseImage({
        count: 1,
        sizeType: ['compressed'],
        sourceType: ['album', 'camera'],
        success: (res) => {
          const path = res.tempFilePaths[0]
          this.uploading = true
          uni.showLoading({ title: '上传中' })
          uploadImage(path).then(url => {
            this.form[field] = url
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
    previewImage(field) {
      if (!this.form[field]) return
      uni.previewImage({ urls: [fullUrl(this.form[field])] })
    },
    validate() {
      if (!this.form.driverName) return '请输入司机姓名'
      if (!/^1[3-9]\d{9}$/.test(this.form.phone)) return '请输入正确的手机号码'
      if (!/^\d{17}[\dXx]$/.test(this.form.idCard)) return '请输入正确的 18 位身份证号'
      if (!this.form.licenseNo) return '请输入驾驶证号'
      if (!this.form.licenseType) return '请选择准驾车型'
      return ''
    },
    submit() {
      if (this.uploading) {
        uni.showToast({ title: '图片上传中，请稍候', icon: 'none' })
        return
      }
      const err = this.validate()
      if (err) {
        uni.showToast({ title: err, icon: 'none' })
        return
      }
      this.submitting = true
      const data = Object.assign({}, this.form)
      if (this.driverId) {
        data.driverId = Number(this.driverId)
        updateDriver(data).then(() => this.afterSave()).catch(() => { this.submitting = false })
      } else {
        addDriver(data).then(() => this.afterSave()).catch(() => { this.submitting = false })
      }
    },
    afterSave() {
      this.submitting = false
      uni.showToast({ title: '保存成功', icon: 'success' })
      setTimeout(() => uni.navigateBack(), 600)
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
.card {
  margin: 0 24rpx;
  background: #ffffff;
  border-radius: 20rpx;
  padding: 10rpx 26rpx 26rpx;
}
.field {
  padding-top: 26rpx;
}
.row-between {
  display: flex;
  align-items: center;
  justify-content: space-between;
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
  transition: box-shadow 0.25s ease, background-color 0.25s ease;
}
.ph {
  color: #9aa9bc;
}
.picker {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 84rpx;
  background: #f5f9ff;
  border-radius: 14rpx;
  padding: 0 24rpx;
  transition: box-shadow 0.25s ease, background-color 0.25s ease;
}
.picker-text {
  font-size: 28rpx;
  color: #172b46;
}
.picker-ph {
  font-size: 28rpx;
  color: #9aa9bc;
}
.picker-arrow {
  font-size: 32rpx;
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
/* AI 回填高亮：约 2 秒描边后自动消失 */
.field-hl {
  .input,
  .picker {
    background: #eef6ff;
    box-shadow: inset 0 0 0 2rpx #2f63d9;
  }
}
.gap {
  height: 30rpx;
}
</style>
