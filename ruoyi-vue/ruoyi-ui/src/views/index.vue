<template>
  <div class="app-container tms-home">
    <section class="tms-home-hero">
      <div class="tms-home-hero__copy">
        <span class="tms-home-hero__eyebrow">TMS · CONTROL TOWER</span>
        <h1>运输管理总览</h1>
        <p>订单池、运力与在途运单，一屏掌握。</p>
      </div>
      <div class="tms-home-hero__actions">
        <el-button v-if="hasPerm('tms:order:list')" type="primary" icon="el-icon-s-order" @click="go('/tms/order')">订单管理</el-button>
        <el-button v-if="hasPerm('tms:shipment:list')" plain icon="el-icon-tickets" @click="go('/tms/shipment')">运单管理</el-button>
      </div>
    </section>

    <section v-if="visibleCards.length" class="tms-home-stats" aria-label="核心数据">
      <button v-for="card in visibleCards" :key="card.key" class="tms-home-stat" type="button" @click="go(card.path)">
        <span class="tms-home-stat__icon"><i :class="card.icon"></i></span>
        <span class="tms-home-stat__body">
          <span class="tms-home-stat__label">{{ card.label }}</span>
          <strong>{{ loading ? '–' : stats[card.key] }}</strong>
        </span>
        <i class="el-icon-arrow-right tms-home-stat__arrow"></i>
      </button>
    </section>
    <div v-if="!visibleCards.length" class="tms-home-empty">当前账号暂无首页统计查看权限，请从左侧菜单进入已授权页面。</div>

    <div class="tms-home-columns">
      <section v-if="hasPerm('tms:order:list')" class="tms-home-panel tms-home-progress">
        <header class="tms-home-panel__head">
          <div>
            <h3>订单调度进度</h3>
            <p>按调度状态查看订单池健康度</p>
          </div>
          <a href="javascript:;" @click="go('/tms/order')">查看全部 <span aria-hidden="true">→</span></a>
        </header>
        <div class="tms-home-bars">
          <div v-for="item in dispatchSummary" :key="item.label" class="tms-home-bar">
            <div class="tms-home-bar__line">
              <span class="tms-home-bar__dot" :class="'is-' + item.cls"></span>
              <span>{{ item.label }}</span>
              <b>{{ item.count }} <small>单</small></b>
            </div>
            <div class="tms-home-bar__track">
              <span :class="'is-' + item.cls" :style="{ width: item.pct + '%' }"></span>
            </div>
          </div>
        </div>
      </section>

      <section v-if="visibleShortcuts.length" class="tms-home-panel">
        <header class="tms-home-panel__head">
          <div>
            <h3>快捷入口</h3>
            <p>常用业务一步到达</p>
          </div>
        </header>
        <div class="tms-home-quick">
          <button v-for="q in visibleShortcuts" :key="q.path" type="button" @click="go(q.path)">
            <i :class="q.icon"></i>
            <span class="tms-home-quick__text">
              <b>{{ q.label }}</b>
              <small>{{ q.desc }}</small>
            </span>
          </button>
        </div>
      </section>
    </div>

    <section v-if="hasPerm('tms:shipment:list')" class="tms-home-panel tms-home-recent">
      <header class="tms-home-panel__head">
        <div>
          <h3>最近运单</h3>
          <p>最新生成的运输任务</p>
        </div>
        <a href="javascript:;" @click="go('/tms/shipment')">查看全部 <span aria-hidden="true">→</span></a>
      </header>
      <el-table v-loading="loading" :data="recentShipments" size="mini" class="tms-home-table">
        <el-table-column label="运单号" min-width="190">
          <template slot-scope="scope">
            <a href="javascript:;" class="tms-home-no" @click="goDetail(scope.row)">{{ scope.row.shipmentNo }}</a>
          </template>
        </el-table-column>
        <el-table-column label="承运商" prop="carrierName" min-width="170" show-overflow-tooltip />
        <el-table-column label="计划发货量" prop="planShipQty" width="110" align="right" />
        <el-table-column label="状态" width="100" align="center">
          <template slot-scope="scope">
            <span class="tms-home-status" :class="'is-' + statusOf(scope.row.status).cls">
              {{ statusOf(scope.row.status).label }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="80" align="center">
          <template slot-scope="scope">
            <el-button type="text" size="mini" @click="goDetail(scope.row)">详情</el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>
  </div>
</template>

<script>
import { listOrder } from '@/api/tms/order'
import { listShipment } from '@/api/tms/shipment'
import { listCarrier } from '@/api/tms/carrier'
import { listDriver } from '@/api/tms/driver'
import { listVehicle } from '@/api/tms/vehicle'
import { listPod } from '@/api/tms/pod'
import { checkPermi } from '@/utils/permission'

const SHIPMENT_STATUS = {
  '20': { label: '待提货', cls: 'warn' },
  '30': { label: '运输中', cls: 'doing' },
  '40': { label: '已签收', cls: 'done' }
}

export default {
  name: 'Index',
  data() {
    return {
      loading: true,
      stats: { order: 0, shipment: 0, carrier: 0, driver: 0, vehicle: 0, pod: 0 },
      orderRows: [],
      recentShipments: [],
      cards: [
        { key: 'order', label: '订单', icon: 'el-icon-document', path: '/tms/order', perm: 'tms:order:list' },
        { key: 'shipment', label: '运单', icon: 'el-icon-tickets', path: '/tms/shipment', perm: 'tms:shipment:list' },
        { key: 'carrier', label: '承运商', icon: 'el-icon-office-building', path: '/tms/carrier', perm: 'tms:carrier:list' },
        { key: 'driver', label: '司机', icon: 'el-icon-user', path: '/tms/driver', perm: 'tms:driver:list' },
        { key: 'vehicle', label: '车辆', icon: 'el-icon-truck', path: '/tms/vehicle', perm: 'tms:vehicle:list' },
        { key: 'pod', label: '磅单待审', icon: 'el-icon-s-check', path: '/tms/pod', perm: 'tms:pod:list' }
      ],
      shortcuts: [
        { label: '订单管理', desc: '查看订单与配载进度', icon: 'el-icon-document', path: '/tms/order', perm: 'tms:order:list' },
        { label: '运单管理', desc: '派车、发车与签收', icon: 'el-icon-tickets', path: '/tms/shipment', perm: 'tms:shipment:list' },
        { label: '磅单审核', desc: '审核回单与磅单凭证', icon: 'el-icon-s-check', path: '/tms/pod', perm: 'tms:pod:list' },
        { label: '表单 Schema', desc: '零代码配置业务表单', icon: 'el-icon-set-up', path: '/tms/form-schema', perm: 'tms:form:list' }
      ]
    }
  },
  computed: {
    visibleCards() {
      return this.cards.filter(card => this.hasPerm(card.perm))
    },
    visibleShortcuts() {
      return this.shortcuts.filter(item => this.hasPerm(item.perm))
    },
    dispatchSummary() {
      const count = { '0': 0, '1': 0, '2': 0 }
      this.orderRows.forEach(row => {
        if (count[row.dispatchStatus] !== undefined) count[row.dispatchStatus]++
      })
      const total = this.orderRows.length || 1
      return [
        { label: '待调度', count: count['0'], cls: 'todo' },
        { label: '部分调度', count: count['1'], cls: 'doing' },
        { label: '完全调度', count: count['2'], cls: 'done' }
      ].map(item => ({ ...item, pct: Math.round((item.count / total) * 100) }))
    }
  },
  created() {
    this.loadOverview()
  },
  methods: {
    hasPerm(permission) {
      return checkPermi([permission])
    },
    loadOverview() {
      this.loading = true
      const tasks = []
      const load = (perm, request, apply) => {
        if (!this.hasPerm(perm)) return
        tasks.push(request.then(apply).catch(() => { /* 无权模块不发请求，单模块失败不拖累其它卡片 */ }))
      }
      load('tms:order:list', listOrder({ pageNum: 1, pageSize: 100 }), res => {
        this.orderRows = res.rows || []
        this.stats.order = res.total || 0
      })
      load('tms:shipment:list', listShipment({ pageNum: 1, pageSize: 5 }), res => {
        this.recentShipments = res.rows || []
        this.stats.shipment = res.total || 0
      })
      load('tms:carrier:list', listCarrier({ pageNum: 1, pageSize: 1 }), res => { this.stats.carrier = res.total || 0 })
      load('tms:driver:list', listDriver({ pageNum: 1, pageSize: 1 }), res => { this.stats.driver = res.total || 0 })
      load('tms:vehicle:list', listVehicle({ pageNum: 1, pageSize: 1 }), res => { this.stats.vehicle = res.total || 0 })
      load('tms:pod:list', listPod({ pageNum: 1, pageSize: 1 }), res => { this.stats.pod = res.total || 0 })
      Promise.allSettled(tasks).finally(() => { this.loading = false })
    },
    go(path) {
      this.$router.push(path)
    },
    goDetail(row) {
      this.$router.push({ path: '/tms/shipment-detail', query: { shipmentId: row.shipmentId } })
    },
    statusOf(value) {
      return SHIPMENT_STATUS[String(value)] || { label: '未知', cls: 'todo' }
    }
  }
}
</script>

<style lang="scss" scoped>
.tms-home {
  padding-top: 18px;
}
.tms-home-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 24px 120px 24px 28px;
  border: 1px solid #dbe7fb;
  border-radius: 18px;
  background: linear-gradient(110deg, #e9f1ff 0%, #f6faff 58%, #ffffff 100%);
  box-shadow: 0 12px 34px rgba(31, 72, 140, 0.07);
}
.tms-home-hero__eyebrow {
  display: block;
  margin-bottom: 5px;
  color: #2f63d9;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 1.8px;
}
.tms-home-hero h1 {
  margin: 0;
  color: #172b46;
  font-size: 28px;
  line-height: 1.35;
  font-weight: 600;
}
.tms-home-hero p {
  margin: 6px 0 0;
  color: #7c8ca4;
  font-size: 13px;
}
.tms-home-hero__actions {
  flex: none;
}
.tms-home-stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px;
  margin-top: 16px;
}
.tms-home-empty {
  margin-top: 16px;
  padding: 18px 20px;
  border: 1px dashed #cfd9e8;
  border-radius: 12px;
  color: #7c8ca4;
  font-size: 13px;
  background: #fbfdff;
}
.tms-home-stat {
  display: flex;
  align-items: center;
  width: 100%;
  padding: 16px;
  border: 1px solid #e5eaf2;
  border-radius: 12px;
  background: #fff;
  color: inherit;
  text-align: left;
  box-shadow: 0 1px 2px rgba(20, 47, 88, 0.04);
  transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease;
}
.tms-home-stat:hover {
  border-color: #bfd2f4;
  box-shadow: 0 10px 26px rgba(20, 60, 120, 0.09);
  transform: translateY(-1px);
}
.tms-home-stat__icon {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  margin-right: 11px;
  border-radius: 10px;
  background: #edf3ff;
  color: #2f63d9;
  font-size: 18px;
}
.tms-home-stat__body {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.tms-home-stat__label {
  color: #7c8ca4;
  font-size: 12px;
  white-space: nowrap;
}
.tms-home-stat strong {
  color: #172b46;
  font-size: 24px;
  line-height: 1.25;
  font-weight: 600;
}
.tms-home-stat__arrow {
  margin-left: auto;
  color: #bcc8d9;
  font-size: 12px;
}
.tms-home-columns {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 0.9fr);
  gap: 16px;
  margin-top: 16px;
}
.tms-home-panel {
  border: 1px solid #e5eaf2;
  border-radius: 14px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(20, 47, 88, 0.04);
}
.tms-home-panel__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 20px 0;
}
.tms-home-panel__head h3 {
  margin: 0;
  color: #172b46;
  font-size: 16px;
  font-weight: 600;
}
.tms-home-panel__head p {
  margin: 4px 0 0;
  color: #8a99ad;
  font-size: 12px;
}
.tms-home-panel__head a {
  color: #2f63d9;
  font-size: 12px;
  white-space: nowrap;
}
.tms-home-bars {
  padding: 16px 20px 20px;
}
.tms-home-bar + .tms-home-bar {
  margin-top: 14px;
}
.tms-home-bar__line {
  display: flex;
  align-items: center;
  gap: 7px;
  color: #55677f;
  font-size: 12.5px;
}
.tms-home-bar__line b {
  margin-left: auto;
  color: #172b46;
  font-size: 15px;
  font-weight: 600;
}
.tms-home-bar__line small {
  color: #8a99ad;
  font-size: 11px;
  font-weight: 400;
}
.tms-home-bar__dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}
.tms-home-bar__dot.is-todo { background: #a8b4c6; }
.tms-home-bar__dot.is-doing { background: #e5a33a; }
.tms-home-bar__dot.is-done { background: #2dae78; }
.tms-home-bar__track {
  height: 7px;
  margin-top: 7px;
  overflow: hidden;
  border-radius: 99px;
  background: #edf1f7;
}
.tms-home-bar__track span {
  display: block;
  height: 100%;
  border-radius: inherit;
  transition: width 0.4s ease;
}
.tms-home-bar__track span.is-todo { background: #a8b4c6; }
.tms-home-bar__track span.is-doing { background: #e5a33a; }
.tms-home-bar__track span.is-done { background: #2dae78; }
.tms-home-quick {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  padding: 14px 20px 20px;
}
.tms-home-quick button {
  display: flex;
  align-items: center;
  padding: 12px;
  border: 1px solid #e8eef7;
  border-radius: 10px;
  background: #fbfdff;
  color: inherit;
  text-align: left;
  transition: border-color 0.16s ease, background 0.16s ease;
}
.tms-home-quick button:hover {
  border-color: #bfd2f4;
  background: #f2f7ff;
}
.tms-home-quick > button > i {
  margin-right: 9px;
  color: #2f63d9;
  font-size: 19px;
}
.tms-home-quick__text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.tms-home-quick__text b {
  color: #33465f;
  font-size: 13px;
  font-weight: 600;
}
.tms-home-quick__text small {
  margin-top: 2px;
  overflow: hidden;
  color: #8a99ad;
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tms-home-recent {
  margin-top: 16px;
}
.tms-home-table {
  margin: 10px 14px 14px;
  width: calc(100% - 28px) !important;
}
.tms-home-no {
  color: #2f63d9;
  font-family: "Cascadia Code", Consolas, monospace;
  font-size: 12.5px;
}
.tms-home-status {
  display: inline-block;
  padding: 2px 9px;
  border: 1px solid transparent;
  border-radius: 99px;
  font-size: 12px;
  line-height: 20px;
}
.tms-home-status.is-warn { background: #fff6e6; border-color: #f5dbab; color: #b8741b; }
.tms-home-status.is-doing { background: #edf3ff; border-color: #c9daf7; color: #2f63d9; }
.tms-home-status.is-done { background: #e9f8f1; border-color: #b7e3ce; color: #1f8f62; }
.tms-home-status.is-todo { background: #f3f5f9; border-color: #dce2eb; color: #7c8ca4; }

@media (max-width: 1100px) {
  .tms-home-columns { grid-template-columns: 1fr; }
  .tms-home-hero { padding-right: 28px; }
  .tms-home-hero__actions { display: none; }
}
</style>
