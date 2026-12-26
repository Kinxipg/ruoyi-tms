<template>
  <view class="page">
    <scroll-view scroll-y class="body">
      <!-- 状态横幅 -->
      <view class="banner" :class="'bg-' + shipment.status">
        <view class="banner-top">
          <text class="banner-no">{{ shipment.shipmentNo }}</text>
          <text class="banner-status">{{ statusText(shipment.status) }}</text>
        </view>
        <view class="banner-sub">
          <text>{{ transportText(shipment.transportType, '整车') }}</text>
          <text class="dot">·</text>
          <text>计划 {{ shipment.planShipQty || 0 }} 吨</text>
          <text class="dot">·</text>
          <text>{{ carrierName || '' }}</text>
        </view>
      </view>

      <!-- 运单信息 -->
      <view class="card">
        <view class="card-title">
          <text class="bar"></text>
          <text>运单信息</text>
        </view>
        <view class="row">
          <text class="k">运单号</text>
          <text class="v">{{ shipment.shipmentNo }}</text>
        </view>
        <view class="row">
          <text class="k">运输类型</text>
          <text class="v">{{ transportText(shipment.transportType) }}</text>
        </view>
        <view class="row">
          <text class="k">计划总数量</text>
          <text class="v">{{ shipment.planShipQty || 0 }} 吨</text>
        </view>
        <view class="row">
          <text class="k">计划总重量</text>
          <text class="v">{{ shipment.planTotalWeight || shipment.planShipQty || 0 }} 吨</text>
        </view>
        <view class="row">
          <text class="k">发货时间</text>
          <text class="v">{{ shipment.shipTime || '—' }}</text>
        </view>
        <view class="row">
          <text class="k">签收数量</text>
          <text class="v">{{ shipment.signQty || '-' }}</text>
        </view>
        <view class="row">
          <text class="k">签收时间</text>
          <text class="v">{{ shipment.signTime || '-' }}</text>
        </view>
        <view class="row">
          <text class="k">创建时间</text>
          <text class="v">{{ shipment.createTime || '-' }}</text>
        </view>
      </view>

      <!-- 派车信息 -->
      <view class="card">
        <view class="card-title">
          <text class="bar"></text>
          <text>派车信息</text>
        </view>
        <view v-if="shipment.driverId">
          <view class="row">
            <text class="k">司机姓名</text>
            <text class="v">{{ shipment.driverName || '-' }}</text>
          </view>
          <view class="row">
            <text class="k">司机电话</text>
            <text class="v">{{ shipment.driverPhone || '-' }}</text>
          </view>
          <view class="row">
            <text class="k">车辆牌照</text>
            <text class="v">{{ shipment.plateNo || '-' }}</text>
          </view>
          <view class="row">
            <text class="k">车辆类型</text>
            <text class="v">{{ shipment.vehicleType || '-' }}</text>
          </view>
        </view>
        <view v-else class="placeholder">尚未录入派车信息</view>
      </view>

      <!-- 配载明细 -->
      <view class="card">
        <view class="card-title">
          <text class="bar"></text>
          <text>配载明细</text>
          <text class="count">共 {{ loadList.length }} 条</text>
        </view>
        <view v-for="(load, i) in loadList" :key="i" class="load">
          <view class="load-head">
            <text class="load-goods">{{ load.goodsName }}</text>
            <text class="load-qty">{{ load.loadQty }} {{ load.unit || '吨' }}</text>
          </view>
          <view class="load-sub">
            <text>订单号：{{ load.orderNo || '-' }}</text>
            <text v-if="load.packageType">包装：{{ load.packageType }}</text>
          </view>
        </view>
        <view v-if="loadList.length === 0" class="placeholder">无配载明细</view>
      </view>

      <!-- 回单信息 -->
      <view class="card" v-if="pod">
        <view class="card-title">
          <text class="bar"></text>
          <text>签收回单</text>
          <text class="audit" :class="'au-' + pod.auditStatus">{{ auditText(pod.auditStatus) }}</text>
        </view>
        <view class="row">
          <text class="k">签收数量</text>
          <text class="v">{{ pod.signQty }} 吨</text>
        </view>
        <view class="row">
          <text class="k">公司磅单号</text>
          <text class="v">{{ pod.companyPodNo || '-' }}</text>
        </view>
        <view class="row">
          <text class="k">提交时间</text>
          <text class="v">{{ pod.submitTime || '-' }}</text>
        </view>
        <view class="row" v-if="pod.auditTime">
          <text class="k">审核时间</text>
          <text class="v">{{ pod.auditTime }}</text>
        </view>
        <view class="row" v-if="pod.auditBy">
          <text class="k">审核人</text>
          <text class="v">{{ pod.auditBy }}</text>
        </view>
        <view class="remark" v-if="pod.auditRemark">
          <text class="remark-label">审核意见</text>
          <text class="remark-text" :class="{ danger: pod.auditStatus === '2' }">{{ pod.auditRemark }}</text>
        </view>
        <view class="photos">
          <view class="photo">
            <text class="photo-label">签收单</text>
            <image v-if="pod.signPhoto" class="photo-img" :src="fullUrl(pod.signPhoto)" mode="aspectFill"
              @click="preview(pod.signPhoto)"></image>
            <view v-else class="photo-none">未上传</view>
          </view>
          <view class="photo">
            <text class="photo-label">复磅单</text>
            <image v-if="pod.reweightPhoto" class="photo-img" :src="fullUrl(pod.reweightPhoto)" mode="aspectFill"
              @click="preview(pod.reweightPhoto)"></image>
            <view v-else class="photo-none">未上传</view>
          </view>
        </view>
      </view>

      <!-- 流转记录（与管理端同一数据源：tms_shipment_log） -->
      <view class="card" v-if="timeline.length">
        <view class="card-title">
          <text class="bar"></text>
          <text>流转记录</text>
          <text class="card-count">{{ timeline.length }} 条</text>
        </view>
        <view class="tl-item" v-for="(item, idx) in timeline" :key="item.logId || idx">
          <view class="tl-rail">
            <view class="tl-dot" :class="'tl-' + (item.action || 'other')"></view>
            <view class="tl-line" v-if="idx < timeline.length - 1"></view>
          </view>
          <view class="tl-body">
            <view class="tl-head">
              <text class="tl-action">{{ actionText(item.action) }}</text>
              <text class="tl-status">{{ flowText(item) }}</text>
            </view>
            <view class="tl-content">{{ item.content || '-' }}</view>
            <view class="tl-meta">{{ item.operator || '-' }} · {{ item.createTime }}</view>
          </view>
        </view>
      </view>

      <view class="gap"></view>
    </scroll-view>

    <!-- 底部操作 -->
    <view class="actions" v-if="showActions">
      <button v-if="canAccept" class="btn ghost" @click="doAccept">接单</button>
      <button v-if="has('assign')" class="btn ghost" @click="go('/pages/shipment/assign?shipmentId=' + shipment.shipmentId)">派车信息录入</button>
      <button v-if="has('pickup')" class="btn primary" @click="go('/pages/shipment/pickup?shipmentId=' + shipment.shipmentId)">提货确认</button>
      <button v-if="has('pod')" class="btn primary" @click="go('/pages/shipment/pod?shipmentId=' + shipment.shipmentId)">签收回单上传</button>
    </view>
  </view>
</template>

<script>
import { getShipment, getShipmentTimeline, acceptShipment, fullUrl } from '@/api/tms'

const STATUS_TEXT = { '10': '待接单', '20': '待提货', '30': '运输中', '40': '已签收' }

export default {
  data() {
    return {
      shipmentId: null,
      shipment: {},
      carrierName: '',
      loadList: [],
      pod: null,
      actions: [],
      timeline: []
    }
  },
  computed: {
    canAccept() {
      return this.shipment.status === '10'
    },
    showActions() {
      return this.canAccept || this.actions.length > 0
    }
  },
  onLoad(options) {
    this.shipmentId = options.shipmentId
  },
  onShow() {
    if (this.shipmentId) {
      this.getDetail()
    }
  },
  methods: {
    fullUrl,
    transportText(value, fallback) {
      return { '1': '整车', '2': '零担', '3': '拼车' }[value] || value || fallback || '-'
    },
    statusText(status) {
      return STATUS_TEXT[status] || '未知'
    },
    auditText(status) {
      return { '0': '待审核', '1': '审核通过', '2': '已驳回' }[status] || '未知'
    },
    has(action) {
      return this.actions.indexOf(action) !== -1
    },
    actionText(action) {
      const map = {
        create: '创建运单', accept: '承运商接单', assign: '录入派车信息',
        pickup: '提货确认', pod: '提交回单', pod_audit: '回单审核'
      }
      return map[action] || action || '-'
    },
    flowText(item) {
      const from = item.fromStatus ? this.statusText(item.fromStatus) : '创建'
      const to = item.toStatus ? this.statusText(item.toStatus) : '-'
      return from + ' → ' + to
    },
    getTimeline() {
      getShipmentTimeline(this.shipmentId).then(res => {
        this.timeline = res.data || []
      }).catch(() => {
        this.timeline = []
      })
    },
    getDetail() {
      uni.showLoading({ title: '加载中' })
      getShipment(this.shipmentId).then(res => {
        const data = res.data || {}
        this.shipment = data.shipment || {}
        this.carrierName = data.carrierName || ''
        this.loadList = data.loadList || []
        this.pod = data.pod || null
        this.actions = data.actions || []
        this.getTimeline()
        uni.hideLoading()
      }).catch(() => {
        uni.hideLoading()
      })
    },
    preview(url) {
      uni.previewImage({ urls: [this.fullUrl(url)] })
    },
    go(url) {
      uni.navigateTo({ url })
    },
    doAccept() {
      uni.showModal({
        title: '接单确认',
        content: '确认接单？接单后请及时录入派车信息并安排提货。',
        success: (r) => {
          if (!r.confirm) return
          acceptShipment(this.shipmentId).then(() => {
            uni.showToast({ title: '接单成功', icon: 'success' })
            this.getDetail()
          }).catch(() => {})
        }
      })
    }
  }
}
</script>

<style lang="scss" scoped>
.card-count {
  margin-left: 12rpx;
  font-size: 22rpx;
  color: #a8abb2;
  font-weight: 400;
}
.tl-item {
  display: flex;
  padding: 8rpx 0;
}
.tl-rail {
  width: 40rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
}
.tl-dot {
  width: 16rpx;
  height: 16rpx;
  border-radius: 50%;
  background: #aab7c8;
  margin-top: 12rpx;
}
.tl-dot.tl-create {
  background: #7c8ca4;
}
.tl-dot.tl-assign,
.tl-dot.tl-pickup {
  background: #409eff;
}
.tl-dot.tl-pod {
  background: #e6a23c;
}
.tl-dot.tl-pod_audit {
  background: #67c23a;
}
.tl-line {
  flex: 1;
  width: 2rpx;
  background: #e4e7ed;
  margin-top: 4rpx;
}
.tl-body {
  flex: 1;
  padding-bottom: 20rpx;
}
.tl-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.tl-action {
  font-size: 26rpx;
  color: #172b46;
  font-weight: 600;
}
.tl-status {
  font-size: 22rpx;
  color: #7c8ca4;
}
.tl-content {
  font-size: 24rpx;
  color: #33465f;
  margin-top: 6rpx;
  line-height: 1.5;
}
.tl-meta {
  font-size: 22rpx;
  color: #a8abb2;
  margin-top: 6rpx;
}
.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 44px);
  background: #f1f5fa;
}
.body {
  flex: 1;
}
.banner {
  padding: 34rpx 32rpx 40rpx;
  color: #ffffff;
}
.bg-10 {
  background: linear-gradient(135deg, #7c8ca4 0%, #6f7680 100%);
}
.bg-20 {
  background: linear-gradient(135deg, #f0a020 0%, #d98a13 100%);
}
.bg-30 {
  background: linear-gradient(135deg, #2f63d9 0%, #2450b3 100%);
}
.bg-40 {
  background: linear-gradient(135deg, #52b641 0%, #3f9331 100%);
}
.banner-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.banner-no {
  font-size: 36rpx;
  font-weight: 700;
  letter-spacing: 1rpx;
}
.banner-status {
  font-size: 24rpx;
  padding: 8rpx 22rpx;
  border-radius: 24rpx;
  background: rgba(255, 255, 255, 0.24);
}
.banner-sub {
  margin-top: 18rpx;
  font-size: 24rpx;
  opacity: 0.92;
}
.dot {
  padding: 0 10rpx;
}
.card {
  background: #ffffff;
  border-radius: 20rpx;
  margin: 20rpx 24rpx 0;
  padding: 26rpx;
  box-shadow: 0 4rpx 16rpx rgba(0, 0, 0, 0.04);
}
.card-title {
  display: flex;
  align-items: center;
  font-size: 30rpx;
  font-weight: 600;
  color: #172b46;
  padding-bottom: 18rpx;
  border-bottom: 2rpx solid #f2f4f7;
  margin-bottom: 8rpx;
}
.bar {
  width: 8rpx;
  height: 30rpx;
  border-radius: 4rpx;
  background: #2f63d9;
  margin-right: 14rpx;
}
.count {
  margin-left: auto;
  font-size: 24rpx;
  font-weight: 400;
  color: #7c8ca4;
}
.audit {
  margin-left: auto;
  font-size: 22rpx;
  font-weight: 400;
  padding: 6rpx 18rpx;
  border-radius: 20rpx;
}
.au-0 {
  color: #d98a13;
  background: #fdf6ec;
}
.au-1 {
  color: #4a9c33;
  background: #eefbe9;
}
.au-2 {
  color: #d94a4a;
  background: #fdecec;
}
.row {
  display: flex;
  justify-content: space-between;
  padding: 12rpx 0;
}
.k {
  font-size: 26rpx;
  color: #7c8ca4;
}
.v {
  font-size: 26rpx;
  color: #172b46;
  max-width: 64%;
  text-align: right;
}
.placeholder {
  padding: 24rpx 0;
  text-align: center;
  font-size: 26rpx;
  color: #9aa9bc;
}
.load {
  padding: 18rpx 0;
  border-bottom: 2rpx dashed #f0f2f5;
}
.load:last-child {
  border-bottom: none;
}
.load-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.load-goods {
  font-size: 28rpx;
  color: #172b46;
  font-weight: 500;
}
.load-qty {
  font-size: 28rpx;
  color: #2f63d9;
  font-weight: 600;
}
.load-sub {
  display: flex;
  justify-content: space-between;
  margin-top: 8rpx;
  font-size: 22rpx;
  color: #7c8ca4;
}
.remark {
  margin-top: 14rpx;
  background: #fbfbfc;
  border-radius: 12rpx;
  padding: 18rpx;
}
.remark-label {
  display: block;
  font-size: 24rpx;
  color: #7c8ca4;
  margin-bottom: 8rpx;
}
.remark-text {
  font-size: 26rpx;
  color: #33465f;
  line-height: 40rpx;
}
.danger {
  color: #d94a4a;
}
.photos {
  display: flex;
  margin-top: 20rpx;
}
.photo {
  flex: 1;
  margin-right: 20rpx;
}
.photo:last-child {
  margin-right: 0;
}
.photo-label {
  display: block;
  font-size: 24rpx;
  color: #7c8ca4;
  margin-bottom: 10rpx;
}
.photo-img {
  width: 100%;
  height: 240rpx;
  border-radius: 12rpx;
  background: #f5f9ff;
}
.photo-none {
  height: 240rpx;
  border-radius: 12rpx;
  background: #f5f9ff;
  color: #9aa9bc;
  font-size: 24rpx;
  display: flex;
  align-items: center;
  justify-content: center;
}
.actions {
  display: flex;
  padding: 20rpx 24rpx;
  background: #ffffff;
  box-shadow: 0 -2rpx 12rpx rgba(0, 0, 0, 0.05);
}
.btn {
  flex: 1;
  height: 84rpx;
  line-height: 84rpx;
  border-radius: 42rpx;
  font-size: 28rpx;
  margin: 0 8rpx;
}
.btn::after {
  border: none;
}
.primary {
  background: linear-gradient(135deg, #2f63d9 0%, #2450b3 100%);
  color: #ffffff;
}
.ghost {
  background: #eef4fd;
  color: #2f63d9;
}
.gap {
  height: 30rpx;
}
</style>
