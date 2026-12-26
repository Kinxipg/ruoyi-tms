<template>
  <view class="page">
    <scroll-view scroll-y class="body">
      <view class="tip-card">
        <text class="tip-title">运单 {{ shipment.shipmentNo || '' }}</text>
        <text class="tip-text">请选择本承运商的司机与车辆，司机与车辆信息将以当时快照写入运单，后续修改不影响历史运单。</text>
      </view>

      <view class="card">
        <view class="field">
          <text class="label">选择司机 <text class="req">*</text></text>
          <picker mode="selector" :range="driverNames" :value="driverIndex" @change="onDriverChange">
            <view class="picker">
              <text :class="driverIndex >= 0 ? 'picker-text' : 'picker-ph'">
                {{ driverIndex >= 0 ? driverNames[driverIndex] : '请选择司机' }}
              </text>
              <text class="picker-arrow">›</text>
            </view>
          </picker>
          <view v-if="currentDriver" class="sub">
            <text>电话：{{ currentDriver.phone || '-' }}</text>
            <text>准驾车型：{{ currentDriver.licenseType || '-' }}</text>
          </view>
        </view>

        <view class="field">
          <text class="label">选择车辆 <text class="req">*</text></text>
          <picker mode="selector" :range="vehicleLabels" :value="vehicleIndex" @change="onVehicleChange">
            <view class="picker">
              <text :class="vehicleIndex >= 0 ? 'picker-text' : 'picker-ph'">
                {{ vehicleIndex >= 0 ? vehicleLabels[vehicleIndex] : '请选择车辆' }}
              </text>
              <text class="picker-arrow">›</text>
            </view>
          </picker>
          <view v-if="currentVehicle" class="sub">
            <text>车型：{{ currentVehicle.vehicleType || '-' }}</text>
            <text>载重：{{ currentVehicle.loadTon || '-' }} 吨</text>
          </view>
        </view>
      </view>

      <view v-if="driverList.length === 0 || vehicleList.length === 0" class="warn">
        <text>当前承运商还没有可用的司机或车辆，请先到「司机」「车辆」页签新增。</text>
      </view>

      <view class="gap"></view>
    </scroll-view>

    <view class="footer">
      <button class="btn primary" :loading="submitting" :disabled="submitting" @click="submit">保存派车信息</button>
    </view>
  </view>
</template>

<script>
import { getShipment, listDriver, listVehicle, assignShipment } from '@/api/tms'

export default {
  data() {
    return {
      shipmentId: null,
      shipment: {},
      driverList: [],
      vehicleList: [],
      driverIndex: -1,
      vehicleIndex: -1,
      submitting: false
    }
  },
  computed: {
    driverNames() {
      return this.driverList.map(d => d.driverName + '（' + (d.phone || '-') + '）')
    },
    vehicleLabels() {
      return this.vehicleList.map(v => v.plateNo + '（' + (v.vehicleType || '车型未填') + '）')
    },
    currentDriver() {
      return this.driverIndex >= 0 ? this.driverList[this.driverIndex] : null
    },
    currentVehicle() {
      return this.vehicleIndex >= 0 ? this.vehicleList[this.vehicleIndex] : null
    }
  },
  onLoad(options) {
    this.shipmentId = options.shipmentId
    this.getShipment()
    this.getDrivers()
    this.getVehicles()
  },
  methods: {
    getShipment() {
      getShipment(this.shipmentId).then(res => {
        this.shipment = (res.data || {}).shipment || {}
      }).catch(() => {})
    },
    getDrivers() {
      listDriver({ status: '0' }).then(res => {
        const rows = res.data || res.rows || []
        this.driverList = rows
        // 运单已有司机则回显
        if (this.shipment.driverId) {
          const idx = rows.findIndex(d => d.driverId === this.shipment.driverId)
          if (idx > -1) this.driverIndex = idx
        }
      }).catch(() => {})
    },
    getVehicles() {
      listVehicle({ status: '0' }).then(res => {
        const rows = res.data || res.rows || []
        this.vehicleList = rows
        if (this.shipment.vehicleId) {
          const idx = rows.findIndex(v => v.vehicleId === this.shipment.vehicleId)
          if (idx > -1) this.vehicleIndex = idx
        }
      }).catch(() => {})
    },
    onDriverChange(e) {
      const index = Number(e.detail.value)
      this.driverIndex = index
      const driver = this.driverList[index]
      if (driver && driver.defaultVehicleId) {
        const vi = this.vehicleList.findIndex(v => v.vehicleId === driver.defaultVehicleId)
        if (vi > -1) this.vehicleIndex = vi
      }
    },
    onVehicleChange(e) {
      this.vehicleIndex = Number(e.detail.value)
    },
    submit() {
      if (this.driverIndex < 0) {
        uni.showToast({ title: '请选择司机', icon: 'none' })
        return
      }
      if (this.vehicleIndex < 0) {
        uni.showToast({ title: '请选择车辆', icon: 'none' })
        return
      }
      this.submitting = true
      assignShipment({
        shipmentId: Number(this.shipmentId),
        driverId: this.currentDriver.driverId,
        vehicleId: this.currentVehicle.vehicleId
      }).then(() => {
        this.submitting = false
        uni.showToast({ title: '派车成功', icon: 'success' })
        setTimeout(() => uni.navigateBack(), 600)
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
.tip-card {
  margin: 0 24rpx;
  padding: 24rpx;
  background: #eef4fd;
  border-radius: 16rpx;
}
.tip-title {
  display: block;
  font-size: 28rpx;
  font-weight: 600;
  color: #2450b3;
  margin-bottom: 10rpx;
}
.tip-text {
  font-size: 24rpx;
  color: #5b7ba6;
  line-height: 38rpx;
}
.card {
  margin: 20rpx 24rpx 0;
  background: #ffffff;
  border-radius: 20rpx;
  padding: 10rpx 26rpx 26rpx;
}
.field {
  padding-top: 24rpx;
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
.picker {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 88rpx;
  background: #f5f9ff;
  border-radius: 14rpx;
  padding: 0 24rpx;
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
  font-size: 34rpx;
  color: #9aa9bc;
}
.sub {
  display: flex;
  justify-content: space-between;
  margin-top: 12rpx;
  font-size: 22rpx;
  color: #7c8ca4;
}
.warn {
  margin: 20rpx 24rpx 0;
  padding: 22rpx;
  background: #fdf6ec;
  border-radius: 16rpx;
  font-size: 24rpx;
  color: #b08020;
  line-height: 36rpx;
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
