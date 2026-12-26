<template>
  <view class="page" :class="{ 'has-footer': hasFooter }">
    <view v-if="loading" class="loading-tip">加载中...</view>
    <block v-else>
      <!-- 组一：运单信息 -->
      <view class="card">
        <view class="card-title"><text class="bar"></text>运单信息</view>
        <view class="row"><text class="k">运单号</text><text class="v strong">{{ s.shipmentNo }}</text></view>
        <view class="row"><text class="k">运单状态</text><text class="v status-text">{{ statusText(s.status) }}</text></view>
        <view class="row"><text class="k">内部单号</text><text class="v">{{ orderNosText }}</text></view>
        <view class="row"><text class="k">起运地</text><text class="v">{{ s.originAddress || '-' }}</text></view>
        <view class="row"><text class="k">目的地</text><text class="v">{{ s.destAddress || '-' }}</text></view>
        <view class="row"><text class="k">运输类型</text><text class="v">{{ s.transportType || '整车' }}</text></view>
        <view class="row"><text class="k">公司磅单号</text><text class="v">{{ s.companyPodNo || '-' }}</text></view>
        <view class="row"><text class="k">发货时间</text><text class="v">{{ s.shipTime || '-' }}</text></view>
        <view class="row"><text class="k">签收时间</text><text class="v">{{ s.signTime || '-' }}</text></view>
        <view class="row" v-if="s.remark"><text class="k">备注</text><text class="v">{{ s.remark }}</text></view>
      </view>

      <!-- 组二：派车信息 -->
      <view class="card">
        <view class="card-title"><text class="bar"></text>派车信息</view>
        <block v-if="s.driverName || s.plateNo">
          <view class="row"><text class="k">司机姓名</text><text class="v">{{ s.driverName || '-' }}</text></view>
          <view class="row"><text class="k">司机电话</text><text class="v link" @click="callPhone(s.driverPhone)">{{ s.driverPhone || '-' }}</text></view>
          <view class="row"><text class="k">身份证号</text><text class="v">{{ s.driverIdCard || '-' }}</text></view>
          <view class="row"><text class="k">驾驶证号</text><text class="v">{{ s.driverLicenseNo || '-' }}</text></view>
          <view class="row"><text class="k">车辆类型</text><text class="v">{{ s.vehicleType || '-' }}</text></view>
          <view class="row"><text class="k">车牌号</text><text class="v">{{ s.plateNo || '-' }}</text></view>
        </block>
        <view v-else class="empty-inline">暂未派车，可点击下方「派车信息录入」指派司机车辆</view>
      </view>

      <!-- 组三：数量信息 -->
      <view class="card">
        <view class="card-title"><text class="bar"></text>数量信息</view>
        <view class="num-grid">
          <view class="num-item">
            <view class="num-val">{{ (Number(s.planTotalWeight) > 0 ? s.planTotalWeight : s.planShipQty) || '-' }}</view>
            <view class="num-lbl">计划总重量(吨)</view>
          </view>
          <view class="num-item">
            <view class="num-val">{{ s.planShipQty || '-' }}</view>
            <view class="num-lbl">计划发货量(吨)</view>
          </view>
          <view class="num-item">
            <view class="num-val">{{ s.signQty !== null && s.signQty !== undefined ? s.signQty : '-' }}</view>
            <view class="num-lbl">签收数量(吨)</view>
          </view>
        </view>
      </view>

      <!-- 组四：货物明细 -->
      <view class="card">
        <view class="card-title"><text class="bar"></text>货物明细</view>
        <view v-if="!loadList.length" class="empty-inline">暂无配载货物明细</view>
        <view v-for="(ld, idx) in loadList" :key="idx" class="goods-card">
          <view class="goods-top">
            <text class="g-name">{{ ld.goodsName || ld.materialCode || '货物' }}</text>
            <text class="g-qty">{{ ld.loadQty }} {{ ld.unit || '吨' }}</text>
          </view>
          <view class="g-meta" v-if="ld.materialCode">物料编码：{{ ld.materialCode }}</view>
          <view class="g-meta" v-if="ld.orderNo">来源内部单号：{{ ld.orderNo }}</view>
        </view>
      </view>

      <!-- 提货磅单图片 -->
      <view class="card" v-if="s.pickupPhoto">
        <view class="card-title"><text class="bar"></text>提货磅单图片</view>
        <image :src="fullUrl(s.pickupPhoto)" mode="aspectFit" class="photo" @click="preview([s.pickupPhoto])" />
      </view>

      <!-- 回单信息 -->
      <view class="card" v-if="pod">
        <view class="card-title"><text class="bar"></text>回单审核信息</view>
        <view class="row"><text class="k">审核状态</text><text class="v" :class="'audit-' + pod.auditStatus">{{ auditText(pod.auditStatus) }}</text></view>
        <view class="row"><text class="k">公司磅单号</text><text class="v">{{ pod.companyPodNo || '-' }}</text></view>
        <view class="row"><text class="k">签收数量</text><text class="v">{{ pod.signQty }} 吨</text></view>
        <view class="reject-box" v-if="pod.auditStatus === '2'">
          <view class="reject-title">驳回原因</view>
          <view class="reject-text">{{ pod.auditRemark || '未填写具体原因，请联系管理员' }}</view>
        </view>
        <view class="audit-ok" v-if="pod.auditStatus === '1'">回单已审核通过</view>
        <view class="photos">
          <view class="photo-item" v-if="pod.signPhoto">
            <image :src="fullUrl(pod.signPhoto)" mode="aspectFill" class="thumb" @click="preview([pod.signPhoto])" />
            <text class="p-label">签收单照片</text>
          </view>
          <view class="photo-item" v-if="pod.reweightPhoto">
            <image :src="fullUrl(pod.reweightPhoto)" mode="aspectFill" class="thumb" @click="preview([pod.reweightPhoto])" />
            <text class="p-label">复磅单照片</text>
          </view>
        </view>
      </view>

      <!-- 流转记录 -->
      <view class="card">
        <view class="card-title"><text class="bar"></text>流转记录</view>
        <view v-if="!timeline.length" class="empty-inline">暂无流转记录</view>
        <view v-for="(tl, i) in timeline" :key="i" class="tl-item">
          <view class="tl-dot" :class="{ first: i === 0 }"></view>
          <view class="tl-body">
            <view class="tl-status">{{ statusText(tl.toStatus || tl.status) }}</view>
            <view class="tl-desc">{{ tl.remark || tl.actionDesc || '-' }}</view>
            <view class="tl-time">{{ tl.createTime || tl.operateTime || '' }}</view>
          </view>
        </view>
      </view>
    </block>

    <!-- 底部按状态渲染按钮 -->
    <view v-if="hasFooter" class="footer-bar">
      <block v-if="s.status === '20' || s.status === '10'">
        <button class="btn plain" size="mini" :disabled="acting" @click="doAccept">确认承接</button>
        <button class="btn mid" size="mini" @click="goAssign">派车信息录入</button>
        <button class="btn primary" size="mini" @click="goPickup">提货确认</button>
      </block>
      <block v-if="s.status === '30'">
        <button v-if="pod && pod.auditStatus === '0'" class="btn full disabled-btn" disabled>回单审核中 · 暂不可提交</button>
        <button v-else-if="pod && pod.auditStatus === '1'" class="btn full disabled-btn" disabled>回单已审核通过</button>
        <button v-else class="btn primary full" size="mini" @click="goPod">{{ pod && pod.auditStatus === '2' ? '重新提交回单' : '签收回单上传' }}</button>
      </block>
    </view>
  </view>
</template>

<script>
import { getShipment, acceptShipment, getShipmentTimeline, fullUrl } from '@/api/tms'

export default {
  data() {
    return {
      shipmentId: null,
      loading: true,
      acting: false,
      detail: {},
      timeline: []
    }
  },
  computed: {
    s() {
      return this.detail.shipment || {}
    },
    loadList() {
      return this.detail.loadList || []
    },
    pod() {
      return this.detail.pod || null
    },
    orderNosText() {
      if (this.s.orderNos) return this.s.orderNos
      const arr = []
      this.loadList.forEach(l => { if (l.orderNo && arr.indexOf(l.orderNo) === -1) arr.push(l.orderNo) })
      return arr.join(' / ') || '-'
    },
    hasFooter() {
      if (this.s.status === '20' || this.s.status === '10') return true
      if (this.s.status === '30') return true
      return false
    }
  },
  onLoad(options) {
    this.shipmentId = options.id || options.shipmentId
    this.load()
  },
  onPullDownRefresh() {
    this.load().then(() => uni.stopPullDownRefresh()).catch(() => uni.stopPullDownRefresh())
  },
  methods: {
    fullUrl,
    statusText(st) {
      return ({ '10': '待接单', '20': '待提货/派车', '30': '运输中', '40': '已签收' })[st] || st || '-'
    },
    auditText(st) {
      return ({ '0': '待审核', '1': '审核通过', '2': '审核未通过' })[st] || st || '-'
    },
    callPhone(p) {
      if (p) uni.makePhoneCall({ phoneNumber: String(p) })
    },
    load() {
      if (!this.shipmentId) return Promise.resolve()
      this.loading = true
      return getShipment(this.shipmentId).then(res => {
        this.detail = res.data || {}
        this.loading = false
        this.loadTimeline()
      }).catch(() => { this.loading = false })
    },
    loadTimeline() {
      getShipmentTimeline(this.shipmentId).then(res => {
        this.timeline = res.data || res.rows || []
      }).catch(() => {})
    },
    preview(urls) {
      uni.previewImage({ urls: urls.map(u => fullUrl(u)) })
    },
    doAccept() {
      if (this.acting) return
      this.acting = true
      acceptShipment(this.shipmentId).then(() => {
        this.acting = false
        uni.showToast({ title: '承接成功', icon: 'success' })
        this.load()
      }).catch(e => {
        this.acting = false
        uni.showToast({ title: (e && e.message) || '操作失败', icon: 'none' })
      })
    },
    goAssign() {
      uni.navigateTo({ url: '/pages/tms/shipment/assign?id=' + this.shipmentId })
    },
    goPickup() {
      uni.navigateTo({ url: '/pages/tms/shipment/pickup?id=' + this.shipmentId })
    },
    goPod() {
      uni.navigateTo({ url: '/pages/tms/shipment/pod?id=' + this.shipmentId })
    }
  }
}
</script>

<style lang="scss" scoped>
.page { min-height: 100vh; background: #f1f5fa; padding: 20rpx 24rpx 40rpx; box-sizing: border-box; }
.page.has-footer { padding-bottom: 160rpx; }
.loading-tip { text-align: center; color: #64748b; padding: 80rpx 0; }
.card { background: #fff; border-radius: 18rpx; padding: 24rpx; margin-bottom: 20rpx; }
.card-title { display: flex; align-items: center; font-size: 29rpx; font-weight: 700; color: #1e293b; margin-bottom: 20rpx; }
.bar { width: 8rpx; height: 30rpx; border-radius: 4rpx; background: #2f63d9; margin-right: 14rpx; }
.row { display: flex; justify-content: space-between; padding: 12rpx 0; font-size: 26rpx; }
.k { color: #64748b; flex-shrink: 0; margin-right: 24rpx; }
.v { color: #1e293b; text-align: right; flex: 1; word-break: break-all; }
.v.strong { font-weight: 600; }
.v.link { color: #2f63d9; }
.status-text { color: #2563eb; font-weight: 600; }
.empty-inline { color: #94a3b8; font-size: 25rpx; padding: 10rpx 0; }
.num-grid { display: flex; text-align: center; }
.num-item { flex: 1; background: #f8fafc; border-radius: 12rpx; padding: 20rpx 6rpx; margin-right: 14rpx; }
.num-item:last-child { margin-right: 0; }
.num-val { font-size: 34rpx; font-weight: 700; color: #1d4ed8; }
.num-lbl { font-size: 22rpx; color: #64748b; margin-top: 8rpx; }
.goods-card { background: #f8fafc; border-radius: 12rpx; padding: 18rpx; margin-bottom: 14rpx; }
.goods-card:last-child { margin-bottom: 0; }
.goods-top { display: flex; justify-content: space-between; }
.g-name { font-size: 27rpx; font-weight: 600; color: #1e293b; }
.g-qty { font-size: 27rpx; font-weight: 700; color: #2f63d9; }
.g-meta { font-size: 23rpx; color: #64748b; margin-top: 8rpx; }
.photo { width: 100%; height: 380rpx; background: #f1f5f9; border-radius: 12rpx; }
.audit-0 { color: #d97706; font-weight: 600; }
.audit-1 { color: #16a34a; font-weight: 600; }
.audit-2 { color: #ef4444; font-weight: 600; }
.reject-box { background: #fef2f2; border: 1rpx solid #fecaca; border-radius: 12rpx; padding: 18rpx; margin: 14rpx 0; }
.reject-title { font-size: 25rpx; font-weight: 700; color: #dc2626; }
.reject-text { font-size: 25rpx; color: #b91c1c; margin-top: 8rpx; line-height: 1.5; }
.audit-ok { background: #f0fdf4; color: #16a34a; font-size: 25rpx; border-radius: 12rpx; padding: 16rpx; text-align: center; margin-top: 10rpx; }
.photos { display: flex; margin-top: 18rpx; }
.photo-item { margin-right: 24rpx; text-align: center; }
.thumb { width: 200rpx; height: 160rpx; border-radius: 10rpx; background: #f1f5f9; }
.p-label { display: block; font-size: 22rpx; color: #64748b; margin-top: 8rpx; }
.tl-item { position: relative; padding-left: 38rpx; padding-bottom: 28rpx; border-left: 2rpx solid #e2e8f0; margin-left: 8rpx; }
.tl-item:last-child { border-left-color: transparent; padding-bottom: 0; }
.tl-dot { position: absolute; left: -10rpx; top: 6rpx; width: 18rpx; height: 18rpx; border-radius: 50%; background: #cbd5e1; }
.tl-dot.first { background: #2f63d9; box-shadow: 0 0 0 6rpx rgba(47,99,217,0.12); }
.tl-status { font-size: 26rpx; font-weight: 600; color: #1e293b; }
.tl-desc { font-size: 24rpx; color: #475569; margin-top: 6rpx; }
.tl-time { font-size: 22rpx; color: #94a3b8; margin-top: 6rpx; }
.footer-bar { position: fixed; left: 0; right: 0; bottom: 0; background: #fff; border-top: 1rpx solid #e2e8f0; padding: 20rpx 24rpx calc(20rpx + env(safe-area-inset-bottom)); display: flex; justify-content: space-between; align-items: center; gap: 16rpx; }
.btn { margin: 0; border-radius: 999rpx; font-size: 25rpx; padding: 0 24rpx; height: 76rpx; line-height: 76rpx; }
.btn.plain { background: #fff; color: #2f63d9; border: 1rpx solid #2f63d9; }
.btn.mid { background: #eff6ff; color: #2563eb; }
.btn.primary { background: #2f63d9; color: #fff; }
.btn.full { width: 100%; font-size: 28rpx; }
.disabled-note { width: 100%; text-align: center; color: #64748b; font-size: 26rpx; padding: 20rpx 0; }
.disabled-btn { background: #e2e8f0; color: #64748b; }
</style>
