<template>
  <div class="app-container">
    <el-page-header @back="goBack" content="新建运单（多订单合并配载）" style="margin-bottom: 20px" />

    <el-card shadow="never">
      <div slot="header"><span>① 运单基本信息（一张运单仅对应一个承运商）</span></div>
      <el-form ref="form" :model="form" :rules="rules" size="small" label-width="110px" inline>
        <el-form-item label="承运商 *" prop="carrierId">
          <el-select v-model="form.carrierId" placeholder="仅可选状态正常的承运商" filterable style="width: 240px">
            <el-option v-for="item in carrierOptions" :key="item.carrierId" :label="item.carrierName" :value="item.carrierId" />
          </el-select>
        </el-form-item>
        <el-form-item label="运输类型 *" prop="transportType">
          <el-select v-model="form.transportType" placeholder="请选择运输类型" style="width: 160px">
            <el-option v-for="dict in dict.type.tms_transport_type" :key="dict.value" :label="dict.label" :value="dict.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="计划总重量" prop="planTotalWeight">
          <el-input-number v-model="form.planTotalWeight" :min="0" :precision="3" :step="1" controls-position="right" style="width: 170px" @change="weightManual = true" />
          <div class="weight-tip">默认由装载行汇总（当前合计 {{ totalQty }}），可手工微调</div>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" placeholder="选填" style="width: 240px" maxlength="200" />
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never" style="margin-top: 16px">
      <div slot="header">
        <span>② 选择待调度 / 部分调度订单（勾选订单后自动按剩余量生成装载行，可多选合并）</span>
        <el-input v-model="orderQuery.orderNo" placeholder="按订单号筛选" size="small" clearable style="width: 200px; margin-left: 16px" @keyup.enter.native="getDispatchable" />
        <el-button type="primary" size="mini" icon="el-icon-search" style="margin-left: 8px" @click="getDispatchable">查询</el-button>
      </div>
      <el-table
        ref="orderTable"
        v-loading="loadingOrders"
        :data="orderRows"
        size="small"
        row-key="orderId"
        @selection-change="onOrderSelectionChange"
      >
        <el-table-column type="selection" width="46" align="center" :selectable="canSelectOrder" reserve-selection />
        <el-table-column type="expand">
          <template slot-scope="props">
            <el-table :data="props.row.orderDetailList || []" size="mini" border style="margin: 8px 20px; width: auto;">
              <el-table-column label="物料编码" prop="materialCode" width="150" align="center" />
              <el-table-column label="货品名称" prop="goodsName" min-width="130" />
              <el-table-column label="包装方式" prop="packageType" width="100" align="center" />
              <el-table-column label="计划数量" prop="planQty" width="100" align="center" />
              <el-table-column label="已调度" prop="dispatchedQty" width="90" align="center" />
              <el-table-column label="剩余可配载" width="120" align="center">
                <template slot-scope="s">{{ remainOf(s.row) }} {{ s.row.unit }}</template>
              </el-table-column>
            </el-table>
          </template>
        </el-table-column>
        <el-table-column label="订单号" prop="orderNo" width="175" align="center" />
        <el-table-column label="客户名称" prop="customerName" min-width="140" show-overflow-tooltip />
        <el-table-column label="发货地址" min-width="200" show-overflow-tooltip>
          <template slot-scope="scope">{{ joinAddress(scope.row.shipProvince, scope.row.shipCity, scope.row.shipDistrict, scope.row.shipAddress || scope.row.rawAddress) }}</template>
        </el-table-column>
        <el-table-column label="收货地址" min-width="200" show-overflow-tooltip>
          <template slot-scope="scope">{{ joinAddress(scope.row.recvProvince, scope.row.recvCity, scope.row.recvDistrict, scope.row.recvAddress) }}</template>
        </el-table-column>
        <el-table-column label="调度状态" width="100" align="center">
          <template slot-scope="scope">
            <dict-tag :options="dict.type.tms_order_dispatch_status" :value="scope.row.dispatchStatus" />
          </template>
        </el-table-column>
      </el-table>
      <pagination v-show="orderTotal>0" :total="orderTotal" :page.sync="orderQuery.pageNum" :limit.sync="orderQuery.pageSize" @pagination="getDispatchable" />
    </el-card>

    <el-card shadow="never" style="margin-top: 16px">
      <div slot="header">
        <span>③ 运单装载明细（共 {{ items.length }} 行，装运合计 {{ totalQty }}）</span>
        <el-button type="danger" plain size="mini" icon="el-icon-delete" style="float: right" :disabled="items.length === 0" @click="clearItems">清空</el-button>
      </div>
      <el-table :data="items" size="small" border>
        <el-table-column label="来源订单号" prop="orderNo" width="180" align="center" />
        <el-table-column label="货品名称" prop="goodsName" min-width="130" show-overflow-tooltip />
        <el-table-column label="包装方式" prop="packageType" width="100" align="center" />
        <el-table-column label="剩余可配量" prop="remainQty" width="110" align="center" />
        <el-table-column label="装运数量 *" width="180" align="center">
          <template slot-scope="scope">
            <el-input-number v-model="scope.row.loadQty" :min="0.001" :max="Number(scope.row.remainQty)" :precision="3" size="mini" controls-position="right" style="width: 150px" @change="onLoadQtyChange" />
          </template>
        </el-table-column>
        <el-table-column label="单位" prop="unit" width="80" align="center" />
        <el-table-column label="操作" width="90" align="center">
          <template slot-scope="scope">
            <el-button type="text" size="mini" icon="el-icon-delete" @click="removeItem(scope.$index)">移除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div style="margin-top: 16px; text-align: right">
        <el-button @click="goBack">取 消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitForm">提交建单</el-button>
      </div>
    </el-card>
  </div>
</template>

<script>
import { listDispatchableOrder } from "@/api/tms/order"
import { createByOrders } from "@/api/tms/shipment"
import { listEnabledCarrier } from "@/api/tms/carrier"
import { assistantFormMixin } from "@/mixins/assistantFill"

export default {
  name: "TmsShipmentCreate",
  mixins: [
    assistantFormMixin({
      formKey: "shipment",
      title: "新建运单",
      routePath: "/tms/shipment-create",
      isOpen: () => true,
      open: () => {},
      fields: [
        { prop: "carrierId", label: "承运商" },
        { prop: "transportType", label: "运输类型" },
        { prop: "planTotalWeight", label: "计划总重量" },
        { prop: "remark", label: "备注" }
      ]
    })
  ],
  dicts: ['tms_transport_type', 'tms_order_dispatch_status'],
  data() {
    return {
      loadingOrders: false,
      submitting: false,
      syncingSelection: false,
      weightManual: false,
      carrierOptions: [],
      orderRows: [],
      selectedOrders: [],
      orderTotal: 0,
      items: [],
      orderQuery: { pageNum: 1, pageSize: 10, orderNo: undefined },
      form: { carrierId: undefined, transportType: '整车', planTotalWeight: undefined, remark: undefined },
      rules: {
        carrierId: [{ required: true, message: "请选择承运商", trigger: "change" }],
        transportType: [{ required: true, message: "请选择运输类型", trigger: "change" }]
      }
    }
  },
  computed: {
    totalQty() {
      return this.items.reduce((sum, it) => sum + Number(it.loadQty || 0), 0).toFixed(3)
    }
  },
  watch: {
    totalQty: {
      immediate: true,
      handler(val) {
        if (!this.weightManual) {
          this.form.planTotalWeight = Number(val)
        }
      }
    }
  },
  created() {
    listEnabledCarrier().then(response => {
      this.carrierOptions = response.data || []
    })
    this.getDispatchable()
  },
  methods: {
    joinAddress(province, city, district, address) {
      return [province, city, district, address].filter(v => !!v).join("")
    },
    remainOf(detail) {
      if (detail.remainQty !== undefined && detail.remainQty !== null) return Number(detail.remainQty).toFixed(3)
      const plan = Number(detail.planQty || 0)
      const dispatched = Number(detail.dispatchedQty || 0)
      return Math.max(0, plan - dispatched).toFixed(3)
    },
    hasRemain(order) {
      return (order.orderDetailList || []).some(d => Number(this.remainOf(d)) > 0)
    },
    canSelectOrder(row) {
      // 只允许勾选待调度/部分调度且有剩余量的订单（完全调度不可选）
      return (row.dispatchStatus === '0' || row.dispatchStatus === '1') && this.hasRemain(row)
    },
    getDispatchable() {
      this.loadingOrders = true
      listDispatchableOrder(this.orderQuery).then(response => {
        const list = response.rows || response.data || []
        this.orderRows = list.filter(o => this.canSelectOrder(o))
        this.orderTotal = response.total || this.orderRows.length
        this.loadingOrders = false
      }).catch(() => {
        this.orderRows = []
        this.orderTotal = 0
        this.loadingOrders = false
      })
    },
    onOrderSelectionChange(selection) {
      if (this.syncingSelection) return
      this.selectedOrders = selection
      this.rebuildItemsFromSelection()
    },
    rebuildItemsFromSelection() {
      const prevMap = {}
      this.items.forEach(it => { prevMap[it.orderDetailId] = it.loadQty })
      const allowedDetailIds = {}
      const next = []
      this.selectedOrders.forEach(order => {
        ;(order.orderDetailList || []).forEach(d => {
          const remain = Number(this.remainOf(d))
          if (remain <= 0) return
          allowedDetailIds[d.detailId] = true
          const prev = prevMap[d.detailId]
          next.push({
            orderId: order.orderId,
            orderDetailId: d.detailId,
            orderNo: order.orderNo,
            goodsName: d.goodsName,
            packageType: d.packageType,
            unit: d.unit,
            remainQty: remain.toFixed(3),
            loadQty: prev !== undefined ? Math.min(Number(prev), remain) : remain
          })
        })
      })
      this.items = next
    },
    removeItem(index) {
      const removed = this.items[index]
      this.items.splice(index, 1)
      // 若某订单所有行都被移除，同步取消订单勾选
      if (removed && !this.items.some(it => it.orderId === removed.orderId)) {
        const order = this.orderRows.find(o => o.orderId === removed.orderId)
        if (order && this.$refs.orderTable) {
          this.syncingSelection = true
          this.$refs.orderTable.toggleRowSelection(order, false)
          this.syncingSelection = false
          this.selectedOrders = this.selectedOrders.filter(o => o.orderId !== removed.orderId)
        }
      }
    },
    clearItems() {
      this.items = []
      if (this.$refs.orderTable) this.$refs.orderTable.clearSelection()
      this.selectedOrders = []
    },
    onLoadQtyChange() {
      if (!this.weightManual) this.form.planTotalWeight = Number(this.totalQty)
    },
    submitForm() {
      this.$refs["form"].validate(valid => {
        if (!valid) return
        if (this.items.length === 0) {
          this.$modal.msgWarning("请先勾选至少一个订单以生成配载明细")
          return
        }
        const orderIds = {}
        for (const it of this.items) {
          orderIds[it.orderId] = true
          if (!it.loadQty || Number(it.loadQty) <= 0) {
            this.$modal.msgWarning("【" + it.goodsName + "】的装运数量必须大于 0")
            return
          }
          if (Number(it.loadQty) > Number(it.remainQty) + 1e-6) {
            this.$modal.msgWarning("【" + it.goodsName + "】的装运数量超过剩余可配载数量")
            return
          }
        }
        const payload = {
          carrierId: this.form.carrierId,
          transportType: this.form.transportType || '整车',
          planTotalWeight: this.form.planTotalWeight || Number(this.totalQty),
          remark: this.form.remark,
          items: this.items.map(it => ({ orderId: it.orderId, orderDetailId: it.orderDetailId, loadQty: Number(it.loadQty) }))
        }
        this.submitting = true
        createByOrders(payload).then(response => {
          this.submitting = false
          this.$modal.msgSuccess("建单成功，运单号 " + (response.data && response.data.shipmentNo ? response.data.shipmentNo : "") + "，初始状态：待提货")
          this.$router.push({ path: "/tms/shipment" })
        }).catch(() => {
          this.submitting = false
        })
      })
    },
    goBack() {
      this.$router.push({ path: "/tms/shipment" })
    }
  }
}
</script>

<style scoped>
.weight-tip {
  font-size: 11px;
  color: #909399;
  line-height: 1.3;
}
</style>
