<template>
  <div class="app-container">
    <el-form :model="queryParams" ref="queryForm" size="small" :inline="true" v-show="showSearch" label-width="92px">
      <el-form-item label="所属承运商" prop="carrierId">
        <el-select v-model="queryParams.carrierId" placeholder="请选择承运商" clearable filterable>
          <el-option v-for="item in carrierOptions" :key="item.carrierId" :label="item.carrierName" :value="item.carrierId" />
        </el-select>
      </el-form-item>
      <el-form-item label="车牌号" prop="plateNo">
        <el-input v-model="queryParams.plateNo" placeholder="请输入车牌号" clearable @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="号牌类型" prop="plateType">
        <el-select v-model="queryParams.plateType" placeholder="请选择号牌类型" clearable>
          <el-option v-for="dict in dict.type.tms_plate_type" :key="dict.value" :label="dict.label" :value="dict.value" />
        </el-select>
      </el-form-item>
      <el-form-item label="状态" prop="status">
        <el-select v-model="queryParams.status" placeholder="请选择状态" clearable>
          <el-option v-for="dict in dict.type.tms_common_status" :key="dict.value" :label="dict.label" :value="dict.value" />
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" icon="el-icon-search" size="mini" @click="handleQuery">搜索</el-button>
        <el-button icon="el-icon-refresh" size="mini" @click="resetQuery">重置</el-button>
      </el-form-item>
    </el-form>

    <el-row :gutter="10" class="mb8">
      <el-col :span="1.5">
        <el-button type="primary" plain icon="el-icon-plus" size="mini" @click="handleAdd" v-hasPermi="['tms:vehicle:add']">新增</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="success" plain icon="el-icon-edit" size="mini" :disabled="single" @click="handleUpdate" v-hasPermi="['tms:vehicle:edit']">修改</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="danger" plain icon="el-icon-delete" size="mini" :disabled="multiple" @click="handleDelete" v-hasPermi="['tms:vehicle:remove']">删除</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="warning" plain icon="el-icon-download" size="mini" @click="handleExport" v-hasPermi="['tms:vehicle:export']">导出</el-button>
      </el-col>
      <right-toolbar :showSearch.sync="showSearch" @queryTable="getList"></right-toolbar>
    </el-row>

    <el-table v-loading="loading" :data="vehicleList" class="vehicle-table" @selection-change="handleSelectionChange">
      <el-table-column type="selection" width="50" align="center" />
      <el-table-column label="车牌号" align="center" prop="plateNo" width="115" />
      <el-table-column label="承运商" align="center" prop="carrierName" width="115" :show-overflow-tooltip="true" />
      <el-table-column label="号牌类型" align="center" prop="plateType" width="90">
        <template slot-scope="scope">
          <dict-tag :options="dict.type.tms_plate_type" :value="scope.row.plateType" />
        </template>
      </el-table-column>
      <el-table-column label="车型" align="center" prop="vehicleType" width="130" />
      <el-table-column label="载重(吨)" align="center" prop="loadTon" width="85" />
      <el-table-column label="车主" align="center" prop="ownerName" width="110" :show-overflow-tooltip="true" />
      <el-table-column label="道路运输证号" align="center" prop="roadTransportNo" width="150" :show-overflow-tooltip="true" />
      <el-table-column label="状态" align="center" prop="status" width="65">
        <template slot-scope="scope">
          <dict-tag :options="dict.type.tms_common_status" :value="scope.row.status" />
        </template>
      </el-table-column>
      <el-table-column label="操作" align="center" width="105" class-name="small-padding fixed-width">
        <template slot-scope="scope">
          <el-button size="mini" type="text" icon="el-icon-edit" @click="handleUpdate(scope.row)" v-hasPermi="['tms:vehicle:edit']">修改</el-button>
          <el-button size="mini" type="text" icon="el-icon-delete" @click="handleDelete(scope.row)" v-hasPermi="['tms:vehicle:remove']">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <pagination v-show="total>0" :total="total" :page.sync="queryParams.pageNum" :limit.sync="queryParams.pageSize" @pagination="getList" />

    <el-dialog :title="title" :visible.sync="open" width="820px" append-to-body>
      <el-form ref="form" :model="form" :rules="rules" label-width="110px">
        <el-row>
          <el-col :span="12">
            <el-form-item label="所属承运商" prop="carrierId">
              <el-select v-model="form.carrierId" placeholder="请选择承运商" filterable style="width:100%">
                <el-option v-for="item in carrierOptions" :key="item.carrierId" :label="item.carrierName" :value="item.carrierId" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="车牌号" prop="plateNo">
              <el-input v-model="form.plateNo" placeholder="如 浙B12345 / 粤BD12345" maxlength="10" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="号牌类型" prop="plateType">
              <el-select v-model="form.plateType" placeholder="留空自动识别" clearable style="width:100%">
                <el-option v-for="dict in dict.type.tms_plate_type" :key="dict.value" :label="dict.label" :value="dict.value" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="车型" prop="vehicleType">
              <el-input v-model="form.vehicleType" placeholder="如 重型半挂牵引车" maxlength="50" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="车长(米)" prop="lengthM">
              <el-input-number v-model="form.lengthM" :min="0" :max="30" :precision="2" :step="0.5" controls-position="right" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="载重(吨)" prop="loadTon">
              <el-input-number v-model="form.loadTon" :min="0" :max="200" :precision="2" :step="1" controls-position="right" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="车主" prop="ownerName">
              <el-input v-model="form.ownerName" placeholder="请输入车主名称" maxlength="50" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="道路运输证号" prop="roadTransportNo">
              <el-input v-model="form.roadTransportNo" placeholder="请输入道路运输证号" maxlength="50" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="保险到期" prop="insuranceExpire">
              <el-date-picker v-model="form.insuranceExpire" type="date" value-format="yyyy-MM-dd" placeholder="选择日期" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="状态" prop="status">
              <el-radio-group v-model="form.status">
                <el-radio v-for="dict in dict.type.tms_common_status" :key="dict.value" :label="dict.value">{{ dict.label }}</el-radio>
              </el-radio-group>
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
      <div slot="footer" class="dialog-footer">
        <el-button type="primary" @click="submitForm">确 定</el-button>
        <el-button @click="cancel">取 消</el-button>
      </div>
    </el-dialog>
  </div>
</template>

<script>
import { listVehicle, getVehicle, delVehicle, addVehicle, updateVehicle } from "@/api/tms/vehicle"
import { listEnabledCarrier } from "@/api/tms/carrier"
import { assistantFormMixin } from "@/mixins/assistantFill"

export default {
  mixins: [
    assistantFormMixin({
      formKey: "vehicle",
      title: "车辆档案",
      routePath: "/tms/vehicle",
      fields: [
        { prop: "plateNo", label: "车牌号" },
        { prop: "plateType", label: "号牌类型" },
        { prop: "vehicleType", label: "车型" },
        { prop: "lengthM", label: "车长(米)" },
        { prop: "loadTon", label: "载重(吨)" },
        { prop: "ownerName", label: "车主" },
        { prop: "roadTransportNo", label: "道路运输证号" },
        { prop: "insuranceExpire", label: "保险到期" }
      ]
    })
  ],
  name: "TmsVehicle",
  dicts: ['tms_common_status', 'tms_plate_type'],
  data() {
    return {
      loading: true,
      ids: [],
      single: true,
      multiple: true,
      showSearch: true,
      total: 0,
      vehicleList: [],
      carrierOptions: [],
      title: "",
      open: false,
      queryParams: {
        pageNum: 1,
        pageSize: 10,
        carrierId: undefined,
        plateNo: undefined,
        plateType: undefined,
        status: undefined
      },
      form: {},
      rules: {
        carrierId: [{ required: true, message: "请选择所属承运商", trigger: "change" }],
        plateNo: [
          { required: true, message: "车牌号不能为空", trigger: "blur" },
          { pattern: /^[\u4e00-\u9fa5][A-Z][A-HJ-NP-Z0-9]{4,6}[A-HJ-NP-Z0-9挂学警港澳]$/, message: "车牌号格式不正确", trigger: "blur" }
        ],
        loadTon: [{ required: true, message: "载重不能为空", trigger: "blur" }]
      }
    }
  },
  created() {
    listEnabledCarrier().then(response => {
      this.carrierOptions = response.data || []
    })
    this.getList()
  },
  methods: {
    getList() {
      this.loading = true
      listVehicle(this.queryParams).then(response => {
        this.vehicleList = response.rows
        this.total = response.total
        this.loading = false
      })
    },
    cancel() {
      this.open = false
      this.reset()
    },
    reset() {
      this.form = {
        vehicleId: undefined,
        carrierId: undefined,
        plateNo: undefined,
        plateType: undefined,
        vehicleType: undefined,
        lengthM: undefined,
        loadTon: undefined,
        ownerName: undefined,
        roadTransportNo: undefined,
        insuranceExpire: undefined,
        status: "0"
      }
      this.resetForm("form")
    },
    handleQuery() {
      this.queryParams.pageNum = 1
      this.getList()
    },
    resetQuery() {
      this.resetForm("queryForm")
      this.handleQuery()
    },
    handleSelectionChange(selection) {
      this.ids = selection.map(item => item.vehicleId)
      this.single = selection.length != 1
      this.multiple = !selection.length
    },
    handleAdd() {
      this.reset()
      this.open = true
      this.title = "新增车辆"
    },
    handleUpdate(row) {
      this.reset()
      const vehicleId = row.vehicleId || this.ids[0]
      getVehicle(vehicleId).then(response => {
        this.form = response.data
        this.open = true
        this.title = "修改车辆"
      })
    },
    submitForm() {
      this.$refs["form"].validate(valid => {
        if (valid) {
          if (this.form.vehicleId != undefined) {
            updateVehicle(this.form).then(() => {
              this.$modal.msgSuccess("修改成功")
              this.open = false
              this.getList()
            })
          } else {
            addVehicle(this.form).then(() => {
              this.$modal.msgSuccess("新增成功")
              this.open = false
              this.getList()
            })
          }
        }
      })
    },
    handleDelete(row) {
      const vehicleIds = row.vehicleId || this.ids
      this.$modal.confirm('是否确认删除选中的车辆？').then(() => {
        return delVehicle(vehicleIds)
      }).then(() => {
        this.getList()
        this.$modal.msgSuccess("删除成功")
      }).catch(() => {})
    },
    handleExport() {
      this.download('tms/vehicle/export', {
        ...this.queryParams
      }, `vehicle_${new Date().getTime()}.xlsx`)
    }
  }
}
</script>
<style>
.vehicle-table .cell {
  font-size: 13px;
  line-height: 20px;
  white-space: nowrap;
}
</style>
