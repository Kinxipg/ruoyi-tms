<template>
  <view class="page">
    <view class="search">
      <input class="search-input" v-model="query.plateNo" placeholder="搜索车牌号" placeholder-class="ph"
        confirm-type="search" @confirm="handleQuery" />
      <view class="search-btn" @click="handleQuery">搜索</view>
    </view>

    <view class="top-bar">
      <text class="count-text">共 {{ total }} 台车辆</text>
      <view class="top-add" @click="add">+ 新增车辆</view>
    </view>

    <scroll-view scroll-y class="list" @scrolltolower="loadMore">
      <view v-if="list.length === 0 && !loading" class="empty">
        <text class="empty-icon">🚚</text>
        <text class="empty-text">暂无车辆，点击上方或下方“新增车辆”添加</text>
      </view>

      <view v-for="item in list" :key="item.vehicleId" class="card">
        <view class="card-head">
          <view class="plate-box">
            <text class="plate">{{ item.plateNo }}</text>
            <text class="ptype">{{ item.plateType || '-' }}</text>
          </view>
          <text class="status" :class="item.status === '0' ? 'on' : 'off'">{{ item.status === '0' ? '启用' : '停用' }}</text>
        </view>
        <view class="rows">
          <view class="row">
            <text class="k">车辆类型</text>
            <text class="v">{{ item.vehicleType || '-' }}</text>
          </view>
          <view class="row">
            <text class="k">核定载重</text>
            <text class="v">{{ item.loadTon || '-' }} 吨</text>
          </view>
          <view class="row">
            <text class="k">车长</text>
            <text class="v">{{ item.lengthM || '-' }} 米</text>
          </view>
          <view class="row">
            <text class="k">道路运输证</text>
            <text class="v">{{ item.roadTransportNo || '-' }}</text>
          </view>
          <view class="row">
            <text class="k">车主</text>
            <text class="v">{{ item.ownerName || '-' }}</text>
          </view>
          <view class="row">
            <text class="k">保险到期日</text>
            <text class="v">{{ item.insuranceExpire ? String(item.insuranceExpire).slice(0, 10) : '-' }}</text>
          </view>
        </view>
        <view class="card-foot">
          <view class="op" @click="edit(item)">编辑</view>
          <view class="op danger" @click="remove(item)">删除</view>
        </view>
      </view>

      <view v-if="list.length > 0" class="load-more">
        <text>{{ loading ? '加载中...' : '没有更多了' }}</text>
      </view>
      <view class="gap"></view>
    </scroll-view>

    <view class="bottom-bar">
      <view class="bottom-add" @click="add">+ 新增车辆</view>
    </view>
  </view>
</template>

<script>
import { listVehicle, delVehicle } from '@/api/tms'

export default {
  data() {
    return {
      query: { pageNum: 1, pageSize: 20, plateNo: '' },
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
    this.reset().then(() => uni.stopPullDownRefresh()).catch(() => uni.stopPullDownRefresh())
  },
  methods: {
    reset() {
      this.query.pageNum = 1
      this.list = []
      this.finished = false
      return this.getList()
    },
    getList() {
      if (this.loading) return Promise.resolve()
      this.loading = true
      const params = {
        pageNum: this.query.pageNum,
        pageSize: this.query.pageSize,
        plateNo: this.query.plateNo || undefined
      }
      listVehicle(params).then(res => {
        const rows = res.rows || []
        this.total = res.total || 0
        this.list = this.query.pageNum === 1 ? rows : this.list.concat(rows)
        this.finished = this.list.length >= this.total
        this.loading = false
      }).catch(() => {
        this.loading = false
      })
    },
    handleQuery() {
      this.reset()
    },
    loadMore() {
      if (this.finished || this.loading) return
      this.query.pageNum += 1
      this.getList()
    },
    add() {
      uni.navigateTo({ url: '/pages/tms/vehicle/form' })
    },
    edit(item) {
      uni.navigateTo({ url: '/pages/tms/vehicle/form?vehicleId=' + item.vehicleId })
    },
    remove(item) {
      uni.showModal({
        title: '删除确认',
        content: '确认删除车辆「' + item.plateNo + '」？若存在进行中的运单将无法删除。',
        success: (r) => {
          if (!r.confirm) return
          delVehicle(item.vehicleId).then(() => {
            uni.showToast({ title: '删除成功', icon: 'success' })
            this.reset()
          }).catch(() => {})
        }
      })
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
  position: relative;
}
.search {
  display: flex;
  align-items: center;
  padding: 20rpx 24rpx;
  background: #ffffff;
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
  padding-bottom: 16rpx;
  border-bottom: 2rpx solid #f2f4f7;
}
.plate-box {
  display: flex;
  align-items: center;
}
.plate {
  font-size: 32rpx;
  font-weight: 700;
  color: #172b46;
  letter-spacing: 2rpx;
}
.ptype {
  margin-left: 14rpx;
  font-size: 20rpx;
  padding: 4rpx 14rpx;
  border-radius: 8rpx;
  color: #2f63d9;
  background: #eef4fd;
}
.status {
  font-size: 20rpx;
  padding: 4rpx 14rpx;
  border-radius: 18rpx;
}
.on {
  color: #4a9c33;
  background: #eefbe9;
}
.off {
  color: #7c8ca4;
  background: #f2f3f5;
}
.rows {
  padding: 8rpx 0;
}
.row {
  display: flex;
  justify-content: space-between;
  padding: 8rpx 0;
}
.k {
  font-size: 25rpx;
  color: #7c8ca4;
}
.v {
  font-size: 25rpx;
  color: #172b46;
}
.card-foot {
  display: flex;
  justify-content: flex-end;
  padding-top: 14rpx;
  border-top: 2rpx solid #f2f4f7;
}
.op {
  margin-left: 18rpx;
  padding: 8rpx 26rpx;
  border-radius: 28rpx;
  font-size: 24rpx;
  color: #2f63d9;
  background: #eef4fd;
}
.danger {
  color: #d94a4a;
  background: #fdecec;
}
.fab {
  position: fixed;
  right: 36rpx;
  bottom: 60rpx;
  width: 96rpx;
  height: 96rpx;
  border-radius: 50%;
  background: linear-gradient(135deg, #2f63d9 0%, #2450b3 100%);
  box-shadow: 0 8rpx 24rpx rgba(43, 125, 225, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
}
.fab-plus {
  color: #ffffff;
  font-size: 54rpx;
  line-height: 54rpx;
}
.empty {
  padding-top: 160rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
}
.empty-icon {
  font-size: 80rpx;
}
.empty-text {
  margin-top: 18rpx;
  font-size: 26rpx;
  color: #9aa9bc;
}
.load-more {
  text-align: center;
  padding: 24rpx 0;
  font-size: 24rpx;
  color: #9aa9bc;
}
.gap {
  height: 140rpx;
}

.top-bar { display: flex; justify-content: space-between; align-items: center; padding: 18rpx 24rpx; background: #f1f5fa; }
.count-text { font-size: 25rpx; color: #64748b; }
.top-add { background: #eff6ff; color: #2f63d9; font-size: 26rpx; font-weight: 600; padding: 10rpx 22rpx; border-radius: 999rpx; }
.bottom-bar { position: fixed; left: 0; right: 0; bottom: 0; background: #fff; border-top: 1rpx solid #e2e8f0; padding: 18rpx 24rpx calc(18rpx + env(safe-area-inset-bottom)); }
.bottom-add { background: #2f63d9; color: #fff; text-align: center; border-radius: 999rpx; font-size: 29rpx; font-weight: 600; padding: 22rpx 0; }
</style>
