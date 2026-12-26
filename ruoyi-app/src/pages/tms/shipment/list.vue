<template>
  <view class="page">
    <view class="search-bar">
      <input class="search-input" v-model="shipmentNo" placeholder="搜索运单号" placeholder-class="ph" confirm-type="search" @confirm="onSearch" />
      <view class="search-btn" @click="onSearch">搜索</view>
      <view class="clear-btn" v-if="shipmentNo" @click="clearSearch">重置</view>
    </view>

    <view class="tabs">
      <view v-for="tab in tabs" :key="tab.label" class="tab-item" :class="{ active: status === tab.value }" @click="switchTab(tab.value)">
        <text class="tab-text">{{ tab.label }}</text>
        <view v-if="status === tab.value" class="tab-line"></view>
      </view>
    </view>

    <scroll-view scroll-y class="list" @scrolltolower="loadMore">
      <view v-if="list.length === 0 && !loading" class="empty">
        <text class="empty-icon">📦</text>
        <text class="empty-text">暂无相关运单</text>
      </view>

      <view v-for="item in list" :key="item.shipmentId" class="card" @click="goDetail(item.shipmentId)">
        <view class="card-head">
          <text class="no">{{ item.shipmentNo }}</text>
          <text class="tag" :class="'st-' + item.status">{{ statusText(item.status) }}</text>
        </view>
        <view class="route-box">
          <view class="route-row"><text class="dot from"></text><text class="k">起运地</text><text class="v">{{ item.originAddress || '-' }}</text></view>
          <view class="route-row"><text class="dot to"></text><text class="k">目的地</text><text class="v">{{ item.destAddress || '-' }}</text></view>
        </view>
        <view class="info-row" v-if="orderNosOf(item)">
          <text class="k">内部单号</text><text class="v order-nos">{{ orderNosOf(item) }}</text>
        </view>
        <view class="goods-box" v-if="item.loadList && item.loadList.length">
          <view class="goods-line" v-for="(ld, i) in item.loadList" :key="i">
            <text class="goods-name">{{ ld.goodsName || ld.materialCode || '货物' }}</text>
            <text class="goods-qty">{{ ld.loadQty || 0 }} {{ ld.unit || '吨' }}</text>
          </view>
        </view>
        <view class="driver-box">
          <view class="drv-item"><text class="k">司机</text><text class="v">{{ item.driverName || '未派车' }}</text></view>
          <view class="drv-item"><text class="k">电话</text><text class="v">{{ item.driverPhone || '-' }}</text></view>
          <view class="drv-item"><text class="k">车牌</text><text class="v">{{ item.plateNo || '-' }}</text></view>
        </view>
      </view>

      <view class="foot" v-if="list.length > 0">
        <text>{{ loading ? '加载中...' : (finished ? '没有更多了' : '上拉加载更多') }}</text>
      </view>
      <view style="height: 40rpx"></view>
    </scroll-view>
  </view>
</template>

<script>
import { listShipment } from '@/api/tms'

export default {
  data() {
    return {
      status: '',
      shipmentNo: '',
      tabs: [
        { label: '全部', value: '' },
        { label: '待接单', value: '10' },
        { label: '待提货/派车', value: '20' },
        { label: '运输中', value: '30' },
        { label: '已签收', value: '40' }
      ],
      list: [],
      pageNum: 1,
      pageSize: Number(uni.getStorageSync('app_page_size') || 10),
      total: 0,
      loading: false,
      finished: false
    }
  },
  onLoad(options) {
    if (options && options.status !== undefined && options.status !== null) {
      this.status = String(options.status)
    }
  },
  onShow() {
    this.reload()
  },
  onPullDownRefresh() {
    this.reload().then(() => uni.stopPullDownRefresh()).catch(() => uni.stopPullDownRefresh())
  },
  methods: {
    statusText(s) {
      return ({ '10': '待接单', '20': '待提货/派车', '30': '运输中', '40': '已签收' })[s] || '未知'
    },
    orderNosOf(item) {
      if (item.orderNos) return item.orderNos
      const arr = []
      ;(item.loadList || []).forEach(l => {
        if (l.orderNo && arr.indexOf(l.orderNo) === -1) arr.push(l.orderNo)
      })
      return arr.join(' / ')
    },
    switchTab(v) {
      if (this.status === v) return
      this.status = v
      this.reload()
    },
    onSearch() { this.reload() },
    clearSearch() { this.shipmentNo = ''; this.reload() },
    reload() {
      this.pageNum = 1
      this.list = []
      this.finished = false
      return this.fetch()
    },
    fetch() {
      if (this.loading) return Promise.resolve()
      this.loading = true
      const params = { pageNum: this.pageNum, pageSize: this.pageSize }
      if (this.status !== '') params.status = this.status
      if ((this.shipmentNo || '').trim()) params.shipmentNo = this.shipmentNo.trim()
      return listShipment(params).then(res => {
        const rows = res.rows || []
        this.total = Number(res.total || 0)
        this.list = this.pageNum === 1 ? rows : this.list.concat(rows)
        this.finished = this.list.length >= this.total || rows.length === 0
        this.loading = false
      }).catch(() => {
        this.loading = false
      })
    },
    loadMore() {
      if (this.loading || this.finished) return
      this.pageNum += 1
      this.fetch()
    },
    goDetail(id) {
      uni.navigateTo({ url: '/pages/tms/shipment/detail?id=' + id })
    }
  }
}
</script>

<style lang="scss" scoped>
.page { display: flex; flex-direction: column; height: 100vh; background: #f1f5fa; }
.search-bar { display: flex; align-items: center; gap: 16rpx; background: #fff; padding: 18rpx 24rpx 0; }
.search-input { flex: 1; background: #f1f5f9; border-radius: 12rpx; padding: 14rpx 22rpx; font-size: 26rpx; }
.ph { color: #94a3b8; }
.search-btn { background: #2f63d9; color: #fff; padding: 14rpx 26rpx; border-radius: 12rpx; font-size: 26rpx; }
.clear-btn { color: #64748b; font-size: 26rpx; padding: 10rpx; }
.tabs { display: flex; background: #fff; border-bottom: 1rpx solid #e8edf5; margin-top: 14rpx; }
.tab-item { flex: 1; position: relative; text-align: center; padding: 22rpx 4rpx 20rpx; color: #64748b; }
.tab-item.active { color: #2f63d9; font-weight: 600; }
.tab-text { font-size: 24rpx; }
.tab-line { position: absolute; bottom: 0; left: 28%; right: 28%; height: 6rpx; border-radius: 6rpx; background: #2f63d9; }
.list { flex: 1; padding: 20rpx 24rpx 0; box-sizing: border-box; }
.empty { text-align: center; padding: 120rpx 0; color: #94a3b8; }
.empty-icon { display: block; font-size: 70rpx; margin-bottom: 20rpx; }
.empty-text { font-size: 27rpx; }
.card { background: #fff; border-radius: 20rpx; padding: 26rpx; margin-bottom: 20rpx; box-shadow: 0 4rpx 16rpx rgba(30,58,138,0.04); }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.no { font-size: 29rpx; font-weight: 700; color: #1e293b; }
.tag { font-size: 23rpx; padding: 5rpx 16rpx; border-radius: 999rpx; }
.st-10 { background: #fef3c7; color: #d97706; }
.st-20 { background: #dbeafe; color: #2563eb; }
.st-30 { background: #ede9fe; color: #7c3aed; }
.st-40 { background: #dcfce7; color: #16a34a; }
.route-box { margin: 22rpx 0 14rpx; background: #f8fafc; border-radius: 14rpx; padding: 16rpx 18rpx; }
.route-row { display: flex; align-items: flex-start; margin-bottom: 10rpx; }
.route-row:last-child { margin-bottom: 0; }
.dot { width: 14rpx; height: 14rpx; border-radius: 50%; margin: 11rpx 14rpx 0 0; flex-shrink: 0; }
.dot.from { background: #3b82f6; }
.dot.to { background: #10b981; }
.k { color: #64748b; font-size: 24rpx; margin-right: 14rpx; flex-shrink: 0; }
.v { color: #1e293b; font-size: 25rpx; flex: 1; }
.order-nos { color: #2f63d9; font-weight: 600; }
.info-row { display: flex; padding: 8rpx 2rpx; }
.goods-box { background: #f8fafc; border-radius: 12rpx; padding: 14rpx 18rpx; margin-top: 12rpx; }
.goods-line { display: flex; justify-content: space-between; font-size: 25rpx; padding: 5rpx 0; }
.goods-name { color: #334155; }
.goods-qty { color: #1e293b; font-weight: 600; }
.driver-box { display: flex; margin-top: 18rpx; padding-top: 16rpx; border-top: 1rpx dashed #e2e8f0; }
.drv-item { flex: 1; display: flex; align-items: center; }
.drv-item .k { margin-right: 8rpx; font-size: 23rpx; }
.drv-item .v { font-size: 24rpx; }
.foot { text-align: center; color: #94a3b8; font-size: 24rpx; padding: 20rpx 0; }
</style>
