<template>
  <div class="app-container">
    <!-- PRD 4.2 搜索区：内部单号、来源类型、客户名称、出发省/市、目的省/市、调度状态、创建时间 -->
    <el-form :model="queryParams" ref="queryForm" size="small" :inline="true" v-show="showSearch" label-width="76px">
      <el-form-item label="内部单号" prop="orderNo">
        <el-input v-model="queryParams.orderNo" placeholder="内部单号" clearable style="width: 170px" @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="来源类型" prop="sourceType">
        <el-select v-model="queryParams.sourceType" placeholder="全部" clearable style="width: 120px">
          <el-option v-for="dict in dict.type.tms_order_source" :key="dict.value" :label="dict.label" :value="dict.value" />
        </el-select>
      </el-form-item>
      <el-form-item label="客户名称" prop="customerName">
        <el-input v-model="queryParams.customerName" placeholder="结算客户名称" clearable style="width: 160px" @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="出发地" prop="shipProvince">
        <div style="display:flex;gap:4px;width:250px">
          <region-select v-model="queryParams.shipProvince" level="province" placeholder="出发省" @change="queryParams.shipCity = undefined" />
          <region-select v-model="queryParams.shipCity" level="city" :parent="queryParams.shipProvince" placeholder="出发市" />
        </div>
      </el-form-item>
      <el-form-item label="目的地" prop="recvProvince">
        <div style="display:flex;gap:4px;width:250px">
          <region-select v-model="queryParams.recvProvince" level="province" placeholder="目的省" @change="queryParams.recvCity = undefined" />
          <region-select v-model="queryParams.recvCity" level="city" :parent="queryParams.recvProvince" placeholder="目的市" />
        </div>
      </el-form-item>
      <el-form-item label="调度状态" prop="dispatchStatus">
        <el-select v-model="queryParams.dispatchStatus" placeholder="全部" clearable style="width: 120px">
          <el-option v-for="dict in dict.type.tms_dispatch_status" :key="dict.value" :label="dict.label" :value="dict.value" />
        </el-select>
      </el-form-item>
      <el-form-item label="创建时间">
        <el-date-picker
          v-model="dateRange"
          type="daterange"
          value-format="yyyy-MM-dd"
          range-separator="-"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          style="width: 230px"
        />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" icon="el-icon-search" size="mini" @click="handleQuery">搜索</el-button>
        <el-button icon="el-icon-refresh" size="mini" @click="resetQuery">重置</el-button>
      </el-form-item>
    </el-form>

    <el-row :gutter="10" class="mb8">
      <el-col :span="1.5">
        <el-button type="primary" plain icon="el-icon-plus" size="mini" @click="handleAdd" v-hasPermi="['tms:order:add']">新增</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="success" plain icon="el-icon-edit" size="mini" :disabled="single" @click="handleUpdate" v-hasPermi="['tms:order:edit']">修改</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="danger" plain icon="el-icon-delete" size="mini" :disabled="multiple" @click="handleDelete" v-hasPermi="['tms:order:remove']">删除</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="warning" plain icon="el-icon-download" size="mini" @click="handleExport" v-hasPermi="['tms:order:export']">导出</el-button>
      </el-col>
      <right-toolbar :showSearch.sync="showSearch" @queryTable="getList"></right-toolbar>
    </el-row>

    <el-table v-loading="loading" :data="orderList" row-key="orderId" @selection-change="handleSelectionChange">
      <el-table-column type="selection" width="45" align="center" />
      <el-table-column type="expand">
        <template slot-scope="props">
          <el-table :data="props.row.orderDetailList || []" size="mini" border style="margin: 6px 24px; width: auto;">
            <el-table-column label="物料编码" prop="materialCode" width="140" align="center" />
            <el-table-column label="货物名称" prop="goodsName" min-width="140" />
            <el-table-column label="包装方式" prop="packageType" width="100" align="center" />
            <el-table-column label="计划数量" prop="planQty" width="100" align="center" />
            <el-table-column label="单位" prop="unit" width="70" align="center" />
            <el-table-column label="已调度数量" prop="dispatchedQty" width="100" align="center" />
            <el-table-column label="剩余量" width="100" align="center">
              <template slot-scope="s">
                {{ remainOf(s.row) }}
              </template>
            </el-table-column>
          </el-table>
        </template>
      </el-table-column>
      <el-table-column label="订单ID" align="center" prop="orderId" width="75" />
      <el-table-column label="内部单号" align="center" prop="orderNo" width="170" :show-overflow-tooltip="true">
        <template slot-scope="scope">
          <el-button type="text" size="mini" @click="handleDetail(scope.row)">{{ scope.row.orderNo }}</el-button>
        </template>
      </el-table-column>
      <el-table-column label="来源类型" align="center" prop="sourceType" width="90">
        <template slot-scope="scope">
          <dict-tag :options="dict.type.tms_order_source" :value="scope.row.sourceType" />
        </template>
      </el-table-column>
      <el-table-column label="客户名称" align="center" prop="customerName" min-width="150" :show-overflow-tooltip="true" />
      <el-table-column label="订单明细" align="left" min-width="180" :show-overflow-tooltip="true">
        <template slot-scope="scope">
          {{ detailSummary(scope.row.orderDetailList) }}
        </template>
      </el-table-column>
      <el-table-column label="收货地址" align="left" min-width="200" :show-overflow-tooltip="true">
        <template slot-scope="scope">
          {{ fullAddress(scope.row.recvProvince, scope.row.recvCity, scope.row.recvDistrict, scope.row.recvAddress) }}
        </template>
      </el-table-column>
      <el-table-column label="联系人" align="center" prop="contactPerson" width="90" />
      <el-table-column label="联系电话" align="center" prop="contactPhone" width="120" />
      <el-table-column label="调度状态" align="center" prop="dispatchStatus" width="96">
        <template slot-scope="scope">
          <dict-tag :options="dict.type.tms_dispatch_status" :value="scope.row.dispatchStatus" />
        </template>
      </el-table-column>
      <el-table-column label="创建时间" align="center" prop="createTime" width="160" />
      <el-table-column label="操作" align="center" width="180" fixed="right" class-name="small-padding fixed-width">
        <template slot-scope="scope">
          <el-button size="mini" type="text" icon="el-icon-view" @click="handleDetail(scope.row)">详情</el-button>
          <el-button size="mini" type="text" icon="el-icon-edit" @click="handleUpdate(scope.row)" v-hasPermi="['tms:order:edit']">修改</el-button>
          <el-button size="mini" type="text" icon="el-icon-delete" @click="handleDelete(scope.row)" v-hasPermi="['tms:order:remove']">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <pagination v-show="total>0" :total="total" :page.sync="queryParams.pageNum" :limit.sync="queryParams.pageSize" @pagination="getList" />

    <!-- 新增 / 修改表单弹窗 -->
    <el-dialog :title="title" :visible.sync="open" width="1040px" append-to-body :close-on-click-modal="false">
      <el-form ref="form" :model="form" :rules="rules" label-width="104px">
        <el-row :gutter="12">
          <el-col :span="8">
            <el-form-item label="内部单号" prop="orderNo">
              <el-input v-model="form.orderNo" disabled placeholder="保存后系统自动生成" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="来源类型" prop="sourceType">
              <el-select v-model="form.sourceType" disabled style="width:100%">
                <el-option v-for="dict in dict.type.tms_order_source" :key="dict.value" :label="dict.label" :value="dict.value" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="结算客户名称" prop="customerName">
              <el-input v-model="form.customerName" placeholder="请输入结算客户名称" maxlength="100" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="原始地址" prop="rawAddress">
              <el-input
                v-model="form.rawAddress"
                placeholder="粘贴完整发货原始地址，例如：浙江省宁波市北仑区新碶街道明州路1号（自动拆分出发省市区）"
                maxlength="200"
                clearable
              >
                <el-button slot="append" icon="el-icon-magic-stick" @click="handleParseRaw">智能解析回填</el-button>
              </el-input>
            </el-form-item>
          </el-col>
        </el-row>

        <el-divider content-position="left">装货地址</el-divider>
        <el-row :gutter="12">
          <el-col :span="8">
            <el-form-item label="出发省" prop="shipProvince">
              <region-select v-model="form.shipProvince" level="province" @change="onShipProvinceChange" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="出发市" prop="shipCity">
              <region-select v-model="form.shipCity" level="city" :parent="form.shipProvince" @change="onShipCityChange" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="出发区/县" prop="shipDistrict">
              <region-select v-model="form.shipDistrict" level="district" :parent="form.shipCity" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="装货详细地址" prop="shipAddress">
              <el-input v-model="form.shipAddress" placeholder="街道、门牌号等详细装货地址（可由原始地址解析自动带出）" maxlength="200" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-divider content-position="left">卸货地址</el-divider>
        <el-row :gutter="12">
          <el-col :span="8">
            <el-form-item label="目的省" prop="recvProvince">
              <region-select v-model="form.recvProvince" level="province" @change="onRecvProvinceChange" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="目的市" prop="recvCity">
              <region-select v-model="form.recvCity" level="city" :parent="form.recvProvince" @change="onRecvCityChange" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="目的区/县" prop="recvDistrict">
              <region-select v-model="form.recvDistrict" level="district" :parent="form.recvCity" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="卸货详细地址" prop="recvAddress">
              <el-input v-model="form.recvAddress" placeholder="街道、门牌号等详细卸货地址（完整收货地址可直接填写并由服务端解析省市）" maxlength="200">
                <el-button slot="append" icon="el-icon-aim" @click="handleDistance">测算运距</el-button>
              </el-input>
            </el-form-item>
          </el-col>
        </el-row>

        <el-divider content-position="left">联系与其它</el-divider>
        <el-row :gutter="12">
          <el-col :span="6">
            <el-form-item label="费用承担部门" prop="costDept">
              <el-select v-model="form.costDept" placeholder="请选择" clearable style="width:100%">
                <el-option label="销售" value="销售" />
                <el-option label="研发" value="研发" />
                <el-option label="项目" value="项目" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="联系人" prop="contactPerson">
              <el-input v-model="form.contactPerson" placeholder="联系人姓名" maxlength="30" />
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="联系电话" prop="contactPhone">
              <el-input v-model="form.contactPhone" placeholder="11 位手机号" maxlength="20" />
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="运距(km)" prop="distanceKm">
              <el-input-number v-model="form.distanceKm" :min="0" :precision="1" controls-position="right" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="备注" prop="remark">
              <el-input v-model="form.remark" type="textarea" :rows="2" placeholder="选填备注" maxlength="500" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-divider content-position="left">订单明细（至少一行）</el-divider>
        <div class="mb8">
          <el-button type="primary" plain icon="el-icon-plus" size="mini" @click="handleAddDetail">添加明细行</el-button>
        </div>
        <el-table :data="form.orderDetailList" size="mini" border>
          <el-table-column label="物料编码" width="150">
            <template slot-scope="scope">
              <el-input v-model="scope.row.materialCode" placeholder="留空自动生成" size="mini" />
            </template>
          </el-table-column>
          <el-table-column label="货物名称 *" min-width="150">
            <template slot-scope="scope">
              <el-input v-model="scope.row.goodsName" placeholder="如 32%液碱" size="mini" />
            </template>
          </el-table-column>
          <el-table-column label="包装方式 *" width="130">
            <template slot-scope="scope">
              <el-select v-model="scope.row.packageType" placeholder="选择" size="mini">
                <el-option v-for="dict in dict.type.tms_package_type" :key="dict.value" :label="dict.label" :value="dict.value" />
              </el-select>
            </template>
          </el-table-column>
          <el-table-column label="计划数量 *" width="140">
            <template slot-scope="scope">
              <el-input-number v-model="scope.row.planQty" :min="0.001" :precision="3" :step="1" size="mini" controls-position="right" style="width:100%" />
            </template>
          </el-table-column>
          <el-table-column label="单位 *" width="105">
            <template slot-scope="scope">
              <el-select v-model="scope.row.unit" size="mini">
                <el-option v-for="dict in dict.type.tms_carry_unit" :key="dict.value" :label="dict.label" :value="dict.value" />
              </el-select>
            </template>
          </el-table-column>
          <el-table-column label="已调度数量" width="95" align="center">
            <template slot-scope="scope">{{ scope.row.dispatchedQty || 0 }}</template>
          </el-table-column>
          <el-table-column label="操作" width="70" align="center">
            <template slot-scope="scope">
              <el-button type="text" size="mini" icon="el-icon-delete" :disabled="Number(scope.row.dispatchedQty) > 0" @click="handleRemoveDetail(scope.$index)" />
            </template>
          </el-table-column>
        </el-table>
      </el-form>
      <div slot="footer" class="dialog-footer">
        <el-button type="primary" :loading="submitting" @click="submitForm">保 存</el-button>
        <el-button @click="cancel">取 消</el-button>
      </div>
    </el-dialog>

    <!-- 详情弹窗（PRD 4.2：2 个 Tab） -->
    <el-dialog title="订单详情" :visible.sync="detailOpen" width="980px" append-to-body>
      <el-tabs v-model="detailTab">
        <el-tab-pane label="订单信息" name="info">
          <el-descriptions :column="3" border size="small">
            <el-descriptions-item label="订单ID">{{ detailRow.orderId }}</el-descriptions-item>
            <el-descriptions-item label="内部单号">{{ detailRow.orderNo }}</el-descriptions-item>
            <el-descriptions-item label="来源类型">
              <dict-tag :options="dict.type.tms_order_source" :value="detailRow.sourceType" />
            </el-descriptions-item>
            <el-descriptions-item label="结算客户名称" :span="2">{{ detailRow.customerName }}</el-descriptions-item>
            <el-descriptions-item label="费用承担部门">{{ detailRow.costDept || '-' }}</el-descriptions-item>
            <el-descriptions-item label="原始地址" :span="3">{{ detailRow.rawAddress || '-' }}</el-descriptions-item>
            <el-descriptions-item label="装货省市区" :span="2">{{ fullAddress(detailRow.shipProvince, detailRow.shipCity, detailRow.shipDistrict, '') }}</el-descriptions-item>
            <el-descriptions-item label="运距(km)">{{ detailRow.distanceKm }}</el-descriptions-item>
            <el-descriptions-item label="装货详细地址" :span="3">{{ detailRow.shipAddress || '-' }}</el-descriptions-item>
            <el-descriptions-item label="卸货省市区" :span="2">{{ fullAddress(detailRow.recvProvince, detailRow.recvCity, detailRow.recvDistrict, '') }}</el-descriptions-item>
            <el-descriptions-item label="调度状态">
              <dict-tag :options="dict.type.tms_dispatch_status" :value="detailRow.dispatchStatus" />
            </el-descriptions-item>
            <el-descriptions-item label="卸货详细地址" :span="3">{{ detailRow.recvAddress || '-' }}</el-descriptions-item>
            <el-descriptions-item label="联系人">{{ detailRow.contactPerson || '-' }}</el-descriptions-item>
            <el-descriptions-item label="联系电话">{{ detailRow.contactPhone || '-' }}</el-descriptions-item>
            <el-descriptions-item label="创建时间">{{ detailRow.createTime }}</el-descriptions-item>
            <el-descriptions-item label="备注" :span="3">{{ detailRow.remark || '-' }}</el-descriptions-item>
          </el-descriptions>
        </el-tab-pane>
        <el-tab-pane label="订单明细" name="details">
          <el-table :data="detailRow.orderDetailList || []" size="small" border>
            <el-table-column label="物料编码" prop="materialCode" width="130" />
            <el-table-column label="货物名称" prop="goodsName" min-width="140" />
            <el-table-column label="包装方式" prop="packageType" width="100" align="center" />
            <el-table-column label="计划数量" prop="planQty" width="100" align="center" />
            <el-table-column label="单位" prop="unit" width="80" align="center" />
            <el-table-column label="已调度数量" prop="dispatchedQty" width="100" align="center" />
            <el-table-column label="剩余量" width="100" align="center">
              <template slot-scope="s">{{ remainOf(s.row) }}</template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
      <div slot="footer" class="dialog-footer">
        <el-button @click="detailOpen = false">关 闭</el-button>
      </div>
    </el-dialog>
  </div>
</template>

<script>
import { listOrder, getOrder, addOrder, updateOrder, delOrder, parseAddress, calculateDistance } from "@/api/tms/order"
import { assistantFormMixin } from "@/mixins/assistantFill"
import RegionSelect from "@/components/RegionSelect"
import { addDateRange } from "@/utils/ruoyi"

export default {
  name: "TmsOrder",
  components: { RegionSelect },
  dicts: ['tms_dispatch_status', 'tms_order_dispatch_status', 'tms_order_source', 'tms_package_type', 'tms_carry_unit'],
  mixins: [
    assistantFormMixin({
      formKey: "order",
      title: "订单信息",
      routePath: "/tms/order",
      fields: [
        { prop: "customerName", label: "结算客户名称" },
        { prop: "rawAddress", label: "原始地址" },
        { prop: "contactPerson", label: "联系人" },
        { prop: "contactPhone", label: "联系电话" },
        { prop: "costDept", label: "费用承担部门" },
        { prop: "shipProvince", label: "出发省" },
        { prop: "shipCity", label: "出发市" },
        { prop: "shipDistrict", label: "出发区/县" },
        { prop: "shipAddress", label: "装货详细地址" },
        { prop: "recvProvince", label: "目的省" },
        { prop: "recvCity", label: "目的市" },
        { prop: "recvDistrict", label: "目的区/县" },
        { prop: "recvAddress", label: "卸货详细地址" },
        // 默认空白行带 packageType=散装 / planQty=1 / unit=吨，判断空行只看业务关键字（货物名称/物料编码）
        { prop: "orderDetailList", label: "订单明细", blankRow: row => !row.goodsName && !row.materialCode }
      ]
    })
  ],
  data() {
    const phoneValidator = (rule, value, callback) => {
      if (value && !/^1[3-9]\d{9}$/.test(value) && !/^0\d{2,3}-?\d{7,8}$/.test(value)) {
        callback(new Error("请输入正确的手机号或座机号"))
      } else {
        callback()
      }
    }
    return {
      loading: true,
      submitting: false,
      ids: [],
      single: true,
      multiple: true,
      showSearch: true,
      total: 0,
      dateRange: [],
      orderList: [],
      title: "",
      open: false,
      detailOpen: false,
      detailTab: "info",
      detailRow: {},
      queryParams: {
        pageNum: 1,
        pageSize: 10,
        orderNo: undefined,
        sourceType: undefined,
        customerName: undefined,
        shipProvince: undefined,
        shipCity: undefined,
        recvProvince: undefined,
        recvCity: undefined,
        dispatchStatus: undefined
      },
      form: { orderDetailList: [] },
      rules: {
        customerName: [{ required: true, message: "结算客户名称不能为空", trigger: "blur" }],
        rawAddress: [{ required: true, message: "原始地址不能为空", trigger: "blur" }],
        recvProvince: [{ required: true, message: "目的省不能为空", trigger: "change" }],
        recvCity: [{ required: true, message: "目的市不能为空", trigger: "change" }],
        contactPhone: [{ validator: phoneValidator, trigger: "blur" }]
      }
    }
  },
  created() {
    this.getList()
  },
  methods: {
    fullAddress(province, city, district, address) {
      const base = [province, city, district].filter(v => !!v).join("")
      const detail = (address === undefined || address === null ? "" : String(address)).trim()
      if (!detail) return base
      if (base && detail.indexOf(base) === 0) return detail
      if ((province && detail.indexOf(province) === 0) || (city && detail.indexOf(city) === 0)) return detail
      return base + detail
    },
    remainOf(row) {
      const plan = Number(row.planQty || 0)
      const dispatched = Number(row.dispatchedQty || 0)
      const remain = row.remainQty !== undefined && row.remainQty !== null && row.planQty !== undefined && row.dispatchedQty !== undefined
        ? Number(row.remainQty) : (plan - dispatched)
      return (isNaN(remain) ? 0 : remain).toFixed(3).replace(/\.?0+$/, '')
    },
    detailSummary(list) {
      if (!list || !list.length) return "-"
      return list.map(d => (d.goodsName || "货物") + "×" + (d.planQty || 0) + (d.unit || "吨")).join("；")
    },
    getList() {
      this.loading = true
      listOrder(addDateRange(Object.assign({}, this.queryParams), this.dateRange)).then(response => {
        this.orderList = response.rows
        this.total = response.total
        this.loading = false
      }).catch(() => { this.loading = false })
    },
    cancel() {
      this.open = false
      this.reset()
    },
    reset() {
      this.form = {
        orderId: undefined,
        orderNo: undefined,
        sourceType: "0",
        customerName: undefined,
        rawAddress: undefined,
        costDept: undefined,
        shipProvince: undefined,
        shipCity: undefined,
        shipDistrict: undefined,
        shipAddress: undefined,
        recvProvince: undefined,
        recvCity: undefined,
        recvDistrict: undefined,
        recvAddress: undefined,
        contactPerson: undefined,
        contactPhone: undefined,
        distanceKm: undefined,
        remark: undefined,
        orderDetailList: [this.emptyDetail()]
      }
      this.resetForm("form")
    },
    emptyDetail() {
      return { detailId: undefined, materialCode: "", goodsName: undefined, packageType: "散装", planQty: 1, unit: "吨", dispatchedQty: 0 }
    },
    handleQuery() {
      this.queryParams.pageNum = 1
      this.getList()
    },
    resetQuery() {
      this.dateRange = []
      this.queryParams.shipProvince = undefined
      this.queryParams.shipCity = undefined
      this.queryParams.recvProvince = undefined
      this.queryParams.recvCity = undefined
      this.resetForm("queryForm")
      this.handleQuery()
    },
    handleSelectionChange(selection) {
      this.ids = selection.map(item => item.orderId)
      this.single = selection.length !== 1
      this.multiple = !selection.length
    },
    handleAdd() {
      this.reset()
      this.open = true
      this.title = "新增订单"
    },
    handleAddDetail() {
      if (!this.form.orderDetailList) this.$set(this.form, "orderDetailList", [])
      this.form.orderDetailList.push(this.emptyDetail())
    },
    handleRemoveDetail(index) {
      this.form.orderDetailList.splice(index, 1)
    },
    handleUpdate(row) {
      this.reset()
      const orderId = row.orderId || this.ids[0]
      getOrder(orderId).then(response => {
        this.form = Object.assign({}, response.data)
        this.$set(this.form, "sourceType", this.form.sourceType || "0")
        if (!this.form.orderDetailList) this.$set(this.form, "orderDetailList", [])
        if (!this.form.rawAddress && this.form.shipAddress) {
          this.$set(this.form, "rawAddress", this.fullAddress(this.form.shipProvince, this.form.shipCity, this.form.shipDistrict, this.form.shipAddress))
        }
        this.open = true
        this.title = "修改订单"
      })
    },
    handleDetail(row) {
      getOrder(row.orderId).then(response => {
        this.detailRow = response.data || {}
        this.detailTab = "info"
        this.detailOpen = true
      })
    },
    handleParseRaw() {
      const text = this.form.rawAddress
      if (!text) {
        this.$modal.msgWarning("请先输入原始地址")
        return
      }
      parseAddress(text).then(response => {
        const data = response.data || {}
        if (data.province) this.$set(this.form, "shipProvince", data.province)
        if (data.city) this.$set(this.form, "shipCity", data.city)
        if (data.district) this.$set(this.form, "shipDistrict", data.district)
        if (data.detail) this.$set(this.form, "shipAddress", data.detail)
        this.$modal.msgSuccess("已拆分并回填出发省、市、区与装货详细地址")
        this.$nextTick(this.handleDistanceSilent)
      })
    },
    onShipProvinceChange() { this.form.shipCity = undefined; this.form.shipDistrict = undefined },
    onShipCityChange() { this.form.shipDistrict = undefined },
    onRecvProvinceChange() { this.form.recvCity = undefined; this.form.recvDistrict = undefined },
    onRecvCityChange() { this.form.recvDistrict = undefined },
    handleDistanceSilent() {
      const ship = this.fullAddress(this.form.shipProvince, this.form.shipCity, this.form.shipDistrict, this.form.shipAddress) || this.form.rawAddress
      const recv = this.fullAddress(this.form.recvProvince, this.form.recvCity, this.form.recvDistrict, this.form.recvAddress)
      if (!ship || !recv) return
      calculateDistance(ship, recv).then(response => {
        this.form.distanceKm = response.distanceKm
      }).catch(() => {})
    },
    handleDistance() {
      const ship = this.fullAddress(this.form.shipProvince, this.form.shipCity, this.form.shipDistrict, this.form.shipAddress) || this.form.rawAddress
      const recv = this.fullAddress(this.form.recvProvince, this.form.recvCity, this.form.recvDistrict, this.form.recvAddress)
      if (!ship || !recv) {
        this.$modal.msgWarning("请先填写装货地址与目的省市区")
        return
      }
      calculateDistance(ship, recv).then(response => {
        this.form.distanceKm = response.distanceKm
        this.$modal.msgSuccess("测算运距约 " + response.distanceKm + " 公里" + (response.estimated ? "（估算值）" : ""))
      })
    },
    submitForm() {
      this.$refs["form"].validate(valid => {
        if (!valid) return
        const details = this.form.orderDetailList || []
        if (!details.length) { this.$modal.msgWarning("请至少添加一条订单明细"); return }
        for (let i = 0; i < details.length; i++) {
          const row = details[i]
          if (!row.goodsName || !String(row.goodsName).trim()) { this.$modal.msgWarning("第 " + (i + 1) + " 行货物名称不能为空"); return }
          if (!row.packageType) { this.$modal.msgWarning("第 " + (i + 1) + " 行包装方式不能为空"); return }
          if (!row.planQty || Number(row.planQty) <= 0) { this.$modal.msgWarning("第 " + (i + 1) + " 行计划数量必须大于 0"); return }
          if (!row.unit) { this.$modal.msgWarning("第 " + (i + 1) + " 行单位不能为空"); return }
          if (row.dispatchedQty !== undefined && Number(row.planQty) < Number(row.dispatchedQty || 0)) {
            this.$modal.msgWarning("第 " + (i + 1) + " 行计划数量不能小于已调度数量"); return
          }
        }
        this.submitting = true
        const payload = Object.assign({}, this.form)
        // 内部单号与来源修改只读，由服务端兜底原值
        if (!payload.orderId) delete payload.orderNo
        const action = payload.orderId != undefined ? updateOrder(payload) : addOrder(payload)
        action.then(() => {
          this.$modal.msgSuccess(payload.orderId != undefined ? "修改成功" : "新增成功")
          this.open = false
          this.getList()
        }).finally(() => { this.submitting = false })
      })
    },
    handleDelete(row) {
      const orderIds = row.orderId || this.ids
      this.$modal.confirm("是否确认删除选中的订单？已配载的订单不允许删除。").then(() => {
        return delOrder(orderIds)
      }).then(() => {
        this.getList()
        this.$modal.msgSuccess("删除成功")
      }).catch(() => {})
    },
    handleExport() {
      this.download("tms/order/export", addDateRange(Object.assign({}, this.queryParams), this.dateRange), "order_" + new Date().getTime() + ".xlsx")
    }
  }
}
</script>

<style scoped>
.order-table .cell { font-size: 13px; line-height: 20px; }
</style>
