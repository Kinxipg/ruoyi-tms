<template>
  <view class="page">
    <!-- 顶部状态页签 -->
    <view class="tabs">
      <view v-for="(tab, i) in tabs" :key="i" class="tab" :class="{ active: status === tab.value }" @click="switchTab(tab.value)">
        <text class="tab-text">{{ tab.label }}</text>
        <text v-if="status === tab.value" class="tab-line"></text>
      </view>
    </view>

    <!-- 搜索 -->
    <view class="search">
      <input class="search-input" v-model="query.shipmentNo" placeholder="搜索运单号" placeholder-class="ph" confirm-type="search"
        @confirm="handleQuery" />
      <view class="search-btn" @click="handleQuery">搜索</view>
    </view>

    <!-- 列表 -->
    <scroll-view scroll-y class="list" @scrolltolower="loadMore">
      <view v-if="list.length === 0 && !loading" class="empty">
        <text class="empty-icon">📋</text>
        <text class="empty-text">暂无运单数据</text>
      </view>

      <view v-for="item in list" :key="item.shipmentId" class="card" @click="goDetail(item)">
        <view class="card-head">
          <text class="no">{{ item.shipmentNo }}</text>
          <text class="tag" :class="'st-' + item.status">{{ statusText(item.status) }}</text>
        </view>
        <view class="card-body">
          <view class="row">
            <text class="k">运输类型</text>
            <text class="v">{{ transportText(item.transportType) }}</text>
          </view>
          <view class="row">
            <text class="k">计划总量</text>
            <text class="v strong">{{ item.planShipQty || 0 }} 吨</text>
          </view>
          <view class="row">
            <text class="k">司机 / 车辆</text>
            <text class="v">{{ item.driverName ? item.driverName + ' / ' + (item.plateNo || '-') : '未派车' }}</text>
          </view>
          <view class="row">
            <text class="k">创建时间</text>
            <text class="v">{{ item.createTime || '-' }}</text>
          </view>
        </view>
        <view class="card-foot">
          <text class="foot-tip">{{ footTip(item) }}</text>
          <text class="arrow">查看详情 ›</text>
        </view>
      </view>

      <view v-if="list.length > 0" class="load-more">
        <text>{{ loading ? '加载中...' : (finished ? '没有更多了' : '上拉加载更多') }}</text>
      </view>
      <view class="gap"></view>
    </scroll-view>
  </view>
</template>

<script>
import { listShipment } from '@/api/tms'

const STATUS_TEXT = { '10': '待接单', '20': '待提货', '30': '运输中', '40': '已签收' }

export default {
  data() {
    return {
      tabs: [
        { label: '全部', value: '' },
        { label: '待提货', value: '20' },
        { label: '运输中', value: '30' },
        { label: '已签收', value: '40' }
      ],
      status: '',
      query: {
        pageNum: 1,
        pageSize: 10,
        shipmentNo: ''
      },
      list: [],
      total: 0,
      loading: false,
      finished: false
    }
  },
  onShow() {
    this.reset()
  },
  onPullDownRefresh() {
    this.reset()
    setTimeout(() => uni.stopPullDownRefresh(), 600)
  },
  methods: {
    transportText(value) {
      return { '1': '整车', '2': '零担', '3': '拼车' }[value] || value || '-'
    },
    statusText(status) {
      return STATUS_TEXT[status] || '未知'
    },
    footTip(item) {
      if (item.status === '20') return item.driverId ? '待提货，可前往提货确认' : '待录入派车信息'
      if (item.status === '30') {
        if (item.auditStatus === '0') return '运输中，回单已提交待审核'
        if (item.auditStatus === '2') return '运输中，回单被驳回请重新上传'
        if (item.auditStatus === '1') return '运输中，回单审核已通过'
        return '运输中，待上传签收回单'
      }
      if (item.status === '40') return '已完成签收，回单' + (item.auditStatus === '1' ? '已审核通过' : item.auditStatus === '2' ? '被驳回' : '待审核')
      return ''
    },
    switchTab(value) {
      if (this.status === value) return
      this.status = value
      this.reset()
    },
    handleQuery() {
      this.reset()
    },
    reset() {
      this.query.pageNum = 1
      this.list = []
      this.finished = false
      this.getList()
    },
    getList() {
      if (this.loading) return
      this.loading = true
      const params = {
        pageNum: this.query.pageNum,
        pageSize: this.query.pageSize,
        shipmentNo: this.query.shipmentNo || undefined,
        status: this.status || undefined
      }
      listShipment(params).then(res => {
        const rows = res.rows || []
        this.total = res.total || 0
        this.list = this.query.pageNum === 1 ? rows : this.list.concat(rows)
        this.finished = this.list.length >= this.total
        this.loading = false
      }).catch(() => {
        this.loading = false
      })
    },
    loadMore() {
      if (this.finished || this.loading) return
      this.query.pageNum += 1
      this.getList()
    },
    goDetail(item) {
      uni.navigateTo({ url: '/pages/shipment/detail?shipmentId=' + item.shipmentId })
    }
  }
}
</script>

<style lang="scss" scoped>
.page {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: #f1f5fa;
}
.tabs {
  display: flex;
  background: #ffffff;
  padding: 0 10rpx;
  box-shadow: 0 2rpx 12rpx rgba(0, 0, 0, 0.04);
}
.tab {
  flex: 1;
  text-align: center;
  padding: 26rpx 0 18rpx;
  position: relative;
}
.tab-text {
  font-size: 28rpx;
  color: #33465f;
}
.tab.active .tab-text {
  color: #2f63d9;
  font-weight: 600;
}
.tab-line {
  position: absolute;
  left: 50%;
  bottom: 6rpx;
  transform: translateX(-50%);
  width: 48rpx;
  height: 6rpx;
  border-radius: 4rpx;
  background: #2f63d9;
}
.search {
  display: flex;
  align-items: center;
  padding: 20rpx 24rpx;
  background: #ffffff;
  border-top: 2rpx solid #f0f2f5;
}
.search-input {
  flex: 1;
  height: 72rpx;
  background: #f5f9ff;
  border-radius: 36rpx;
  padding: 0 28rpx;
  font-size: 26rpx;
}
.ph {
  color: #9aa9bc;
}
.search-btn {
  margin-left: 18rpx;
  height: 72rpx;
  line-height: 72rpx;
  padding: 0 34rpx;
  border-radius: 36rpx;
  background: #2f63d9;
  color: #ffffff;
  font-size: 26rpx;
}
.list {
  flex: 1;
  padding: 20rpx 24rpx 0;
  box-sizing: border-box;
}
.card {
  background: #ffffff;
  border-radius: 20rpx;
  padding: 26rpx;
  margin-bottom: 20rpx;
  box-shadow: 0 4rpx 16rpx rgba(0, 0, 0, 0.04);
}
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 18rpx;
  border-bottom: 2rpx solid #f2f4f7;
}
.no {
  font-size: 30rpx;
  font-weight: 600;
  color: #172b46;
  letter-spacing: 1rpx;
}
.tag {
  font-size: 22rpx;
  padding: 6rpx 18rpx;
  border-radius: 22rpx;
}
.st-10 {
  color: #7c8ca4;
  background: #f2f3f5;
}
.st-20 {
  color: #d98a13;
  background: #fdf6ec;
}
.st-30 {
  color: #2f63d9;
  background: #ecf4ff;
}
.st-40 {
  color: #4a9c33;
  background: #eefbe9;
}
.card-body {
  padding: 16rpx 0 6rpx;
}
.row {
  display: flex;
  justify-content: space-between;
  padding: 8rpx 0;
}
.k {
  font-size: 26rpx;
  color: #7c8ca4;
}
.v {
  font-size: 26rpx;
  color: #172b46;
  max-width: 62%;
  text-align: right;
}
.strong {
  font-weight: 600;
  color: #2f63d9;
}
.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 16rpx;
  border-top: 2rpx solid #f2f4f7;
}
.foot-tip {
  font-size: 22rpx;
  color: #b08020;
}
.arrow {
  font-size: 24rpx;
  color: #2f63d9;
}
.load-more {
  text-align: center;
  padding: 24rpx 0;
  font-size: 24rpx;
  color: #9aa9bc;
}
.empty {
  padding-top: 180rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
}
.empty-icon {
  font-size: 90rpx;
}
.empty-text {
  margin-top: 20rpx;
  font-size: 26rpx;
  color: #9aa9bc;
}
.gap {
  height: 30rpx;
}
</style>
