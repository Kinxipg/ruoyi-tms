<template>
  <view class="page">
    <view class="tip">仅可选择启用状态的司机与车辆；选中司机默认车辆后自动带出，支持更换。</view>

    <view class="section-head">
      <text class="sec-title">选择司机（{{ drivers.length }}）</text>
    </view>
    <view v-if="loading" class="empty">加载中...</view>
    <view v-else-if="!drivers.length" class="empty">暂无启用司机，请先到「驾驶员管理」新增</view>
    <view v-for="d in drivers" :key="d.driverId" class="opt-card" :class="{ active: driverId === d.driverId }" @click="selectDriver(d)">
      <view class="opt-head">
        <text class="name">{{ d.driverName }}</text>
        <text class="lic">{{ d.licenseType || '-' }}</text>
      </view>
      <view class="line">电话：{{ d.phone || '-' }}</view>
      <view class="line">身份证号：{{ d.idCard || '-' }}</view>
      <view class="line">驾驶证号：{{ d.licenseNo || '-' }}</view>
    </view>

    <view class="section-head">
      <text class="sec-title">选择车辆（启用状态）</text>
      <text class="hint">{{ vehicles.length }} 辆可选</text>
    </view>
    <view v-if="!vehicles.length" class="empty">请先选择司机或暂无启用车辆</view>
    <view v-for="v in vehicles" :key="v.vehicleId" class="opt-card" :class="{ active: vehicleId === v.vehicleId }" @click="vehicleId = v.vehicleId">
      <view class="opt-head">
        <text class="name">{{ v.plateNo }}</text>
        <text class="lic">{{ v.plateType || '-' }}</text>
      </view>
      <view class="line">{{ v.vehicleType || '-' }} · 载重 {{ v.loadTon || '-' }} 吨 · 车长 {{ v.lengthM || '-' }} 米</view>
      <view class="tag-default" v-if="defaultVehicleId === v.vehicleId">司机默认车辆</view>
    </view>

    <view class="footer">
      <button class="submit" :disabled="submitting" @click="submit">{{ submitting ? '提交中...' : '确认派车' }}</button>
    </view>
  </view>
</template>

<script>
import { listDriver, listVehicle, getVehicle, assignShipment } from '@/api/tms'

export default {
  data() {
    return {
      shipmentId: null,
      drivers: [],
      vehicles: [],
      driverId: null,
      vehicleId: null,
      defaultVehicleId: null,
      loading: true,
      submitting: false
    }
  },
  onLoad(options) {
    this.shipmentId = options.id || options.shipmentId
    this.loadDrivers()
    this.loadVehicles()
  },
  methods: {
    loadDrivers() {
      this.loading = true
      listDriver({ status: '0', pageNum: 1, pageSize: 100 }).then(res => {
        this.drivers = (res.rows || res.data || []).filter(d => d.status !== '1')
        this.loading = false
      }).catch(() => { this.loading = false })
    },
    loadVehicles() {
      listVehicle({ status: '0', pageNum: 1, pageSize: 100 }).then(res => {
        this.allVehicles = (res.rows || res.data || []).filter(v => v.status !== '1')
        this.filterVehicles()
      }).catch(() => {})
    },
    filterVehicles() {
      const all = this.allVehicles || []
      this.vehicles = this.defaultVehicleId
        ? all.slice().sort((a, b) => (a.vehicleId === this.defaultVehicleId ? -1 : (b.vehicleId === this.defaultVehicleId ? 1 : 0)))
        : all
    },
    selectDriver(d) {
      this.driverId = d.driverId
      this.defaultVehicleId = d.defaultVehicleId || null
      if (d.defaultVehicleId) {
        const found = (this.allVehicles || []).find(v => v.vehicleId === d.defaultVehicleId)
        if (found && found.status !== '1') {
          this.vehicleId = found.vehicleId
        } else {
          getVehicle(d.defaultVehicleId).then(res => {
            const v = res.data || {}
            if (v.vehicleId) {
              const list = this.allVehicles || []
              if (!list.find(x => x.vehicleId === v.vehicleId)) list.unshift(v)
              this.allVehicles = list
              if (v.status !== '1') this.vehicleId = v.vehicleId
            }
          }).catch(() => {})
        }
      } else {
        this.vehicleId = null
      }
      this.filterVehicles()
    },
    submit() {
      if (this.submitting) return
      if (!this.driverId) return uni.showToast({ title: '请选择司机', icon: 'none' })
      if (!this.vehicleId) return uni.showToast({ title: '请选择车辆', icon: 'none' })
      this.submitting = true
      assignShipment({ shipmentId: Number(this.shipmentId), driverId: this.driverId, vehicleId: this.vehicleId }).then(() => {
        this.submitting = false
        uni.showToast({ title: '派车成功', icon: 'success' })
        setTimeout(() => uni.navigateBack(), 900)
      }).catch(e => {
        this.submitting = false
        uni.showToast({ title: (e && e.message) || '派车失败', icon: 'none' })
      })
    }
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding: 20rpx 24rpx 150rpx; box-sizing: border-box; }
.tip { background: #eff6ff; color: #2563eb; font-size: 24rpx; padding: 20rpx; border-radius: 14rpx; margin-bottom: 22rpx; }
.section-head { display: flex; justify-content: space-between; align-items: center; margin: 24rpx 4rpx 16rpx; }
.sec-title { font-size: 28rpx; font-weight: 700; color: #1e293b; }
.hint { font-size: 24rpx; color: #64748b; }
.empty { text-align: center; color: #94a3b8; font-size: 26rpx; padding: 50rpx 0; }
.opt-card { background: #fff; border: 2rpx solid transparent; border-radius: 16rpx; padding: 22rpx; margin-bottom: 16rpx; position: relative; }
.opt-card.active { border-color: #2f63d9; background: #f5f8ff; }
.opt-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10rpx; }
.name { font-size: 30rpx; font-weight: 700; color: #1e293b; }
.lic { font-size: 23rpx; color: #2563eb; background: #dbeafe; padding: 4rpx 14rpx; border-radius: 8rpx; }
.line { font-size: 25rpx; color: #475569; margin-top: 6rpx; }
.tag-default { position: absolute; right: 20rpx; bottom: 18rpx; font-size: 21rpx; color: #16a34a; background: #dcfce7; padding: 3rpx 12rpx; border-radius: 8rpx; }
.footer { position: fixed; left: 0; right: 0; bottom: 0; background: #fff; padding: 20rpx 24rpx calc(20rpx + env(safe-area-inset-bottom)); border-top: 1rpx solid #e2e8f0; }
.submit { background: #2f63d9; color: #fff; border-radius: 999rpx; font-size: 30rpx; }
</style>
