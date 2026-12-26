<template>
  <div class="app-container">
    <el-page-header @back="goBack" :content="'运单详情' + (shipment.shipmentNo ? '：' + shipment.shipmentNo : '')" style="margin-bottom: 20px" />

    <el-card shadow="never" v-loading="loading">
      <el-tabs v-model="activeTab">
        <!-- Tab 1：运单信息（含车型要求/公司磅单号/计划总重量/发货时间/签收总重量/签收时间与司机车辆快照） -->
        <el-tab-pane label="运单信息" name="info">
          <el-descriptions :column="3" size="small" border title="基础信息">
            <el-descriptions-item label="运单号">{{ shipment.shipmentNo }}</el-descriptions-item>
            <el-descriptions-item label="运单状态">
              <dict-tag :options="dict.type.tms_shipment_status" :value="shipment.status" />
            </el-descriptions-item>
            <el-descriptions-item label="承运商">{{ carrierName || shipment.carrierName }}</el-descriptions-item>
            <el-descriptions-item label="运输方式/类型">
              <dict-tag :options="dict.type.tms_transport_type" :value="shipment.transportType" />
            </el-descriptions-item>
            <el-descriptions-item label="车型要求">{{ shipment.vehicleType || '不限车型（未指派）' }}</el-descriptions-item>
            <el-descriptions-item label="公司磅单号">{{ shipment.companyPodNo || '-' }}</el-descriptions-item>
            <el-descriptions-item label="计划总重量">{{ Number(shipment.planTotalWeight) > 0 ? shipment.planTotalWeight : (shipment.planShipQty || '-') }}</el-descriptions-item>
            <el-descriptions-item label="计划发货量">{{ shipment.planShipQty }}</el-descriptions-item>
            <el-descriptions-item label="发货时间">{{ parseTime(shipment.shipTime, '{y}-{m}-{d} {h}:{i}:{s}') || '-' }}</el-descriptions-item>
            <el-descriptions-item label="签收总重量/数量">{{ shipment.signQty != null ? shipment.signQty : '-' }}</el-descriptions-item>
            <el-descriptions-item label="签收时间">{{ parseTime(shipment.signTime, '{y}-{m}-{d} {h}:{i}:{s}') || '-' }}</el-descriptions-item>
            <el-descriptions-item label="创建时间">{{ parseTime(shipment.createTime, '{y}-{m}-{d} {h}:{i}') }}</el-descriptions-item>
            <el-descriptions-item label="提货磅单照片" :span="3">
              <el-image v-if="shipment.pickupPhoto" :src="imgUrl(shipment.pickupPhoto)" :preview-src-list="[imgUrl(shipment.pickupPhoto)]" fit="cover" style="width:120px;height:90px;border-radius:4px" />
              <span v-else>无（提货时未上传）</span>
            </el-descriptions-item>
            <el-descriptions-item label="备注" :span="3">{{ shipment.remark || '-' }}</el-descriptions-item>
          </el-descriptions>

          <el-divider content-position="left">派车司机与车辆快照（服务端生成，不随档案后续修改变化）</el-divider>
          <el-descriptions :column="3" size="small" border>
            <el-descriptions-item label="司机姓名">{{ shipment.driverName || '未指派' }}</el-descriptions-item>
            <el-descriptions-item label="司机电话">{{ shipment.driverPhone || '-' }}</el-descriptions-item>
            <el-descriptions-item label="车牌号">{{ shipment.plateNo || '-' }}</el-descriptions-item>
            <el-descriptions-item label="身份证号">{{ shipment.driverIdCard || '-' }}</el-descriptions-item>
            <el-descriptions-item label="驾驶证号">{{ shipment.driverLicenseNo || '-' }}</el-descriptions-item>
            <el-descriptions-item label="车辆类型">{{ shipment.vehicleType || '-' }}</el-descriptions-item>
          </el-descriptions>
        </el-tab-pane>

        <!-- Tab 2：订单装载明细 -->
        <el-tab-pane :label="'订单装载明细（' + loadList.length + '）'" name="loads">
          <el-table :data="loadList" size="small" border>
            <el-table-column label="来源订单号" prop="orderNo" width="180" align="center" />
            <el-table-column label="货品名称" prop="goodsName" min-width="150" show-overflow-tooltip />
            <el-table-column label="包装方式" prop="packageType" width="110" align="center" />
            <el-table-column label="装运数量" prop="loadQty" width="120" align="center" />
            <el-table-column label="单位" prop="unit" width="90" align="center" />
          </el-table>
        </el-tab-pane>

        <!-- Tab 3：回单记录 -->
        <el-tab-pane label="回单记录" name="pod">
          <div v-if="pod">
            <el-descriptions :column="3" size="small" border>
              <el-descriptions-item label="审核状态">
                <dict-tag :options="dict.type.tms_audit_status" :value="pod.auditStatus" />
              </el-descriptions-item>
              <el-descriptions-item label="签收数量">{{ pod.signQty }}</el-descriptions-item>
              <el-descriptions-item label="公司磅单号">{{ pod.companyPodNo || '-' }}</el-descriptions-item>
              <el-descriptions-item label="提交时间">{{ parseTime(pod.submitTime, '{y}-{m}-{d} {h}:{i}') }}</el-descriptions-item>
              <el-descriptions-item label="审核人">{{ pod.auditBy || '-' }}</el-descriptions-item>
              <el-descriptions-item label="审核时间">{{ parseTime(pod.auditTime, '{y}-{m}-{d} {h}:{i}') || '-' }}</el-descriptions-item>
              <el-descriptions-item label="审核意见" :span="3">
                <span :style="{ color: pod.auditStatus === '2' ? '#f56c6c' : '#303133' }">{{ pod.auditRemark || '-' }}</span>
              </el-descriptions-item>
            </el-descriptions>
            <el-row :gutter="16" style="margin-top: 16px">
              <el-col :span="12">
                <div class="pod-title">签收单照片</div>
                <el-image v-if="pod.signPhoto" :src="imgUrl(pod.signPhoto)" :preview-src-list="[imgUrl(pod.signPhoto), ...(pod.reweightPhoto ? [imgUrl(pod.reweightPhoto)] : [])]" fit="contain" style="width: 100%; height: 260px; background: #f5f7fa">
                  <div slot="error" class="img-error">照片文件缺失或已失效</div>
                </el-image>
                <div v-else class="pod-empty">暂无照片</div>
              </el-col>
              <el-col :span="12">
                <div class="pod-title">复磅单照片</div>
                <el-image v-if="pod.reweightPhoto" :src="imgUrl(pod.reweightPhoto)" :preview-src-list="[imgUrl(pod.reweightPhoto)]" fit="contain" style="width: 100%; height: 260px; background: #f5f7fa">
                  <div slot="error" class="img-error">照片文件缺失或已失效</div>
                </el-image>
                <div v-else class="pod-empty">未提供（签收数量与计划一致时可免传）</div>
              </el-col>
            </el-row>
          </div>
          <el-empty v-else description="承运商尚未提交回单" />
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-card shadow="never" style="margin-top: 16px">
      <div slot="header"><span>流转记录</span></div>
      <el-collapse v-model="timelineActive" v-loading="timelineLoading">
        <el-collapse-item title="状态流转时间轴（创建 / 接单 / 派车 / 提货 / 回单 / 审核）" name="timeline">
          <el-timeline v-if="timelineList.length">
            <el-timeline-item v-for="item in timelineList" :key="item.logId" :type="timelineType(item)" :timestamp="item.createTime" placement="top">
              <div class="timeline-head">
                <span class="timeline-action">{{ timelineAction(item) }}</span>
                <el-tag :type="timelineTagType(item)" size="mini">{{ timelineFrom(item) }} → {{ timelineTo(item) }}</el-tag>
              </div>
              <div class="timeline-content">{{ item.content || '-' }}</div>
              <div class="timeline-meta">{{ item.operator || '-' }} · {{ item.createTime }}</div>
            </el-timeline-item>
          </el-timeline>
          <el-empty v-else description="暂无流转记录" />
        </el-collapse-item>
      </el-collapse>
    </el-card>
  </div>
</template>

<script>
import { getShipment, getShipmentTimeline } from "@/api/tms/shipment"
import { actionText, actionType, actionTagType, statusText } from "./timelineStatus"

export default {
  name: "TmsShipmentDetail",
  dicts: ['tms_shipment_status', 'tms_transport_type', 'tms_audit_status'],
  data() {
    return {
      loading: false,
      activeTab: "info",
      shipmentId: undefined,
      shipment: {},
      loadList: [],
      pod: null,
      carrierName: "",
      timelineActive: ['timeline'],
      timelineLoading: false,
      timelineList: []
    }
  },
  created() {
    this.shipmentId = this.$route.query.shipmentId
    this.getDetail()
    this.getTimeline()
  },
  methods: {
    imgUrl(url) {
      if (!url) return ''
      if (url.indexOf('http') === 0 || url.indexOf('data:') === 0) return url
      return process.env.VUE_APP_BASE_API + url
    },
    getDetail() {
      if (!this.shipmentId) {
        this.$modal.msgError("缺少运单ID")
        return
      }
      this.loading = true
      getShipment(this.shipmentId).then(response => {
        const data = response.data || {}
        this.shipment = data.shipment || {}
        this.loadList = data.loadList || []
        this.pod = data.pod || null
        this.carrierName = data.carrierName || ""
        this.loading = false
      }).catch(() => {
        this.loading = false
      })
    },
    goBack() {
      this.$router.push({ path: "/tms/shipment" })
    },
    getTimeline() {
      if (!this.shipmentId) return
      this.timelineLoading = true
      getShipmentTimeline(this.shipmentId).then(response => {
        this.timelineList = response.data || []
        this.timelineLoading = false
      }).catch(() => { this.timelineLoading = false })
    },
    timelineType(item) { return actionType(item.action, item.toStatus) },
    timelineTagType(item) { return actionTagType(item.action, item.toStatus) },
    timelineAction(item) { return actionText(item.action) },
    timelineFrom(item) { return item.fromStatus ? statusText(item.fromStatus) : '创建' },
    timelineTo(item) { return statusText(item.toStatus) }
  }
}
</script>

<style scoped>
.pod-title { font-size: 13px; color: #606266; margin-bottom: 8px; }
.pod-empty { height: 260px; line-height: 260px; text-align: center; color: #909399; background: #f5f7fa; font-size: 13px; }
.img-error { display: flex; align-items: center; justify-content: center; width: 100%; height: 100%; color: #909399; font-size: 13px; background: #f5f7fa; }
.timeline-head { display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }
.timeline-action { font-size: 14px; font-weight: 600; color: #303133; }
.timeline-content { font-size: 13px; line-height: 20px; color: #606266; word-break: break-all; }
.timeline-meta { margin-top: 6px; font-size: 12px; color: #909399; }
</style>
