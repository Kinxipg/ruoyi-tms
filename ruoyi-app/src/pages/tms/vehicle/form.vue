<template>
  <view class="page">
    <scroll-view scroll-y class="body">
      <view class="card">
        <view class="field" :class="{ 'field-hl': assistantHl.plateNo }">
          <text class="label">车牌号码 <text class="req">*</text></text>
          <input class="input" v-model="form.plateNo" placeholder="例如 浙B12345 / 浙BD12345" placeholder-class="ph" maxlength="8" />
          <text class="hint">支持新能源 8 位号牌，保存时自动转大写</text>
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.plateType }">
          <text class="label">号牌类型</text>
          <picker mode="selector" :range="plateTypes" :value="plateIndex" @change="onPlateTypeChange">
            <view class="picker">
              <text :class="plateIndex >= 0 ? 'picker-text' : 'picker-ph'">
                {{ plateIndex >= 0 ? plateTypes[plateIndex] : '不选择则按号牌自动识别' }}
              </text>
              <text class="picker-arrow">›</text>
            </view>
          </picker>
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.vehicleType }">
          <text class="label">车辆类型</text>
          <input class="input" v-model="form.vehicleType" placeholder="例如 重型罐式货车" placeholder-class="ph" maxlength="30" />
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.lengthM }">
          <text class="label">车长（米）</text>
          <input class="input" type="digit" v-model="form.lengthM" placeholder="例如 13.5" placeholder-class="ph" />
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.loadTon }">
          <text class="label">核定载重（吨） <text class="req">*</text></text>
          <input class="input" type="digit" v-model="form.loadTon" placeholder="例如 30" placeholder-class="ph" />
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.ownerName }">
          <text class="label">车主名称</text>
          <input class="input" v-model="form.ownerName" placeholder="选填，个人或单位名称" placeholder-class="ph" maxlength="40" />
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.roadTransportNo }">
          <text class="label">道路运输证号</text>
          <input class="input" v-model="form.roadTransportNo" placeholder="选填" placeholder-class="ph" maxlength="40" />
        </view>
        <view class="field" :class="{ 'field-hl': assistantHl.insuranceExpire }">
          <text class="label">保险到期日</text>
          <picker mode="date" :value="form.insuranceExpire" @change="e => form.insuranceExpire = e.detail.value">
            <view class="picker">
              <text :class="form.insuranceExpire ? 'picker-text' : 'picker-ph'">{{ form.insuranceExpire || '请选择保险到期日（选填）' }}</text>
              <text class="picker-arrow" v-if="form.insuranceExpire" @click.stop="form.insuranceExpire = ''">✕</text>
              <text class="picker-arrow" v-else>›</text>
            </view>
          </picker>
        </view>
        <view class="field row-between">
          <text class="label">状态</text>
          <switch :checked="form.status === '0'" color="#2f63d9" @change="onStatusChange" />
        </view>
      </view>
      <view class="gap"></view>
    </scroll-view>

    <view class="footer">
      <button class="btn primary" :loading="submitting" :disabled="submitting" @click="submit">保存</button>
    </view>

    <!-- AI 填报助手：只回填空白字段，不代提交 -->
    <tms-assistant form-key="vehicle" form-title="车辆信息" :form="form" :labels="assistantFieldLabels"
      placeholder="例如：新增车辆，车牌浙B12345，重型半挂牵引车，载重30吨，车长13.5米，车主宁波顺达物流有限公司"
      @apply="onAssistantApply" />
  </view>
</template>

<script>
import { getVehicle, addVehicle, updateVehicle, getDicts } from '@/api/tms'
import TmsAssistant from '@/components/tms-assistant/tms-assistant.vue'
import { assistantFillMixin } from '@/components/tms-assistant/assistantFill'

export default {
  components: { TmsAssistant },
  mixins: [
    assistantFillMixin({
      labels: {
        plateNo: '车牌号码',
        plateType: '号牌类型',
        vehicleType: '车辆类型',
        lengthM: '车长（米）',
        loadTon: '核定载重（吨）',
        ownerName: '车主名称',
        roadTransportNo: '道路运输证号',
        insuranceExpire: '保险到期日'
      },
      // 数值字段（lengthM/loadTon）统一转成字符串，避免 input 绑定的类型问题
      normalize(prop, value) {
        if (prop === 'lengthM' || prop === 'loadTon') {
          return value === null || value === undefined ? '' : String(value)
        }
        return value
      }
    })
  ],
  data() {
    return {
      // AI 助手用的字段中文名映射
      assistantFieldLabels: {
        plateNo: '车牌号码',
        plateType: '号牌类型',
        vehicleType: '车辆类型',
        lengthM: '车长（米）',
        loadTon: '核定载重（吨）',
        ownerName: '车主名称',
        roadTransportNo: '道路运输证号',
        insuranceExpire: '保险到期日',
        status: '状态'
      },
      vehicleId: null,
      form: {
        plateNo: '',
        plateType: '',
        vehicleType: '',
        lengthM: '',
        loadTon: '',
        ownerName: '',
        roadTransportNo: '',
        insuranceExpire: '',
        status: '0'
      },
      plateTypes: ['蓝牌', '黄牌', '新能源'],
      plateIndex: -1,
      submitting: false
    }
  },
  onLoad(options) {
    this.vehicleId = options.vehicleId || null
    this.getDict()
    if (this.vehicleId) {
      this.getDetail()
    }
  },
  methods: {
    getDict() {
      getDicts('tms_plate_type').then(res => {
        const rows = res.data || []
        if (rows && rows.length) {
          this.plateTypes = rows.map(r => r.dictLabel)
          this.syncPlateIndex()
        }
      }).catch(() => {})
    },
    syncPlateIndex() {
      if (!this.form.plateType) return
      const idx = this.plateTypes.indexOf(this.form.plateType)
      this.plateIndex = idx
    },
    getDetail() {
      uni.showLoading({ title: '加载中' })
      getVehicle(this.vehicleId).then(res => {
        const v = res.data || {}
        this.form = {
          plateNo: v.plateNo || '',
          plateType: v.plateType || '',
          vehicleType: v.vehicleType || '',
          lengthM: v.lengthM != null ? String(v.lengthM) : '',
          loadTon: v.loadTon != null ? String(v.loadTon) : '',
          ownerName: v.ownerName || '',
          roadTransportNo: v.roadTransportNo || '',
          insuranceExpire: v.insuranceExpire ? String(v.insuranceExpire).slice(0, 10) : '',
          status: v.status || '0'
        }
        this.syncPlateIndex()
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
      // plateType 是 picker 选中值，回填后同步索引，保证选择器显示正确
      this.syncPlateIndex()
    },
    onPlateTypeChange(e) {
      this.plateIndex = Number(e.detail.value)
      this.form.plateType = this.plateTypes[this.plateIndex]
    },
    onStatusChange(e) {
      this.form.status = e.detail.value ? '0' : '1'
    },
    submit() {
      const plate = (this.form.plateNo || '').toUpperCase().replace(/\s/g, '')
      if (!plate) {
        uni.showToast({ title: '请输入车牌号码', icon: 'none' })
        return
      }
      if (plate.length < 7 || plate.length > 8) {
        uni.showToast({ title: '车牌号应为 7 位或 8 位（新能源）', icon: 'none' })
        return
      }
      const ton = Number(this.form.loadTon)
      if (!this.form.loadTon || isNaN(ton) || ton <= 0) {
        uni.showToast({ title: '请输入正确的核定载重', icon: 'none' })
        return
      }
      this.submitting = true
      const data = Object.assign({}, this.form, { plateNo: plate })
      if (!data.insuranceExpire) delete data.insuranceExpire
      if (this.vehicleId) {
        data.vehicleId = Number(this.vehicleId)
        updateVehicle(data).then(() => this.afterSave()).catch(() => { this.submitting = false })
      } else {
        addVehicle(data).then(() => this.afterSave()).catch(() => { this.submitting = false })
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
