<template>
  <div class="app-container">
    <el-form :model="queryParams" ref="queryForm" size="small" :inline="true" v-show="showSearch" label-width="92px">
      <el-form-item label="所属承运商" prop="carrierId">
        <el-select v-model="queryParams.carrierId" placeholder="请选择承运商" clearable filterable>
          <el-option v-for="item in carrierOptions" :key="item.carrierId" :label="item.carrierName" :value="item.carrierId" />
        </el-select>
      </el-form-item>
      <el-form-item label="司机姓名" prop="driverName">
        <el-input v-model="queryParams.driverName" placeholder="请输入司机姓名" clearable @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="手机号" prop="phone">
        <el-input v-model="queryParams.phone" placeholder="请输入手机号" clearable @keyup.enter.native="handleQuery" />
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
        <el-button type="primary" plain icon="el-icon-plus" size="mini" @click="handleAdd" v-hasPermi="['tms:driver:add']">新增</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="success" plain icon="el-icon-edit" size="mini" :disabled="single" @click="handleUpdate" v-hasPermi="['tms:driver:edit']">修改</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="danger" plain icon="el-icon-delete" size="mini" :disabled="multiple" @click="handleDelete" v-hasPermi="['tms:driver:remove']">删除</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="warning" plain icon="el-icon-download" size="mini" @click="handleExport" v-hasPermi="['tms:driver:export']">导出</el-button>
      </el-col>
      <right-toolbar :showSearch.sync="showSearch" @queryTable="getList"></right-toolbar>
    </el-row>

    <el-table v-loading="loading" :data="driverList" class="driver-table" @selection-change="handleSelectionChange">
      <el-table-column type="selection" width="50" align="center" />
      <el-table-column label="司机姓名" align="center" prop="driverName" width="80" />
      <el-table-column label="承运商" align="center" prop="carrierName" width="115" :show-overflow-tooltip="true" />
      <el-table-column label="手机号" align="center" prop="phone" width="105" />
      <el-table-column label="身份证号" align="center" prop="idCard" width="160" />
      <el-table-column label="驾驶证号" align="center" prop="licenseNo" width="160" />
      <el-table-column label="准驾车型" align="center" prop="licenseType" width="85" />
      <el-table-column label="默认车辆" align="center" prop="defaultPlateNo" width="95" />
      <el-table-column label="状态" align="center" prop="status" width="65">
        <template slot-scope="scope">
          <dict-tag :options="dict.type.tms_common_status" :value="scope.row.status" />
        </template>
      </el-table-column>
      <el-table-column label="操作" align="center" width="105" class-name="small-padding fixed-width">
        <template slot-scope="scope">
          <el-button size="mini" type="text" icon="el-icon-edit" @click="handleUpdate(scope.row)" v-hasPermi="['tms:driver:edit']">修改</el-button>
          <el-button size="mini" type="text" icon="el-icon-delete" @click="handleDelete(scope.row)" v-hasPermi="['tms:driver:remove']">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <pagination v-show="total>0" :total="total" :page.sync="queryParams.pageNum" :limit.sync="queryParams.pageSize" @pagination="getList" />

    <el-dialog :title="title" :visible.sync="open" width="860px" append-to-body>
      <el-form ref="form" :model="form" :rules="rules" label-width="110px">
        <el-row>
          <el-col :span="12">
            <el-form-item label="所属承运商" prop="carrierId">
              <el-select v-model="form.carrierId" placeholder="请选择承运商" filterable style="width:100%" @change="handleCarrierChange">
                <el-option v-for="item in carrierOptions" :key="item.carrierId" :label="item.carrierName" :value="item.carrierId" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="司机姓名" prop="driverName">
              <el-input v-model="form.driverName" placeholder="请输入司机姓名" maxlength="30" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="手机号" prop="phone">
              <el-input v-model="form.phone" placeholder="请输入手机号" maxlength="11" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="身份证号" prop="idCard">
              <el-input v-model="form.idCard" placeholder="请输入身份证号" maxlength="18" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="驾驶证号" prop="licenseNo">
              <el-input v-model="form.licenseNo" placeholder="请输入驾驶证号" maxlength="20" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="准驾车型" prop="licenseType">
              <el-select v-model="form.licenseType" placeholder="请选择准驾车型" style="width:100%">
                <el-option v-for="dict in dict.type.tms_license_type" :key="dict.value" :label="dict.label" :value="dict.value" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="驾驶证有效期" prop="licenseExpire">
              <el-date-picker v-model="form.licenseExpire" type="date" value-format="yyyy-MM-dd" placeholder="选择日期" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="默认车辆" prop="defaultVehicleId">
              <el-select v-model="form.defaultVehicleId" placeholder="请选择默认车辆" clearable style="width:100%">
                <el-option v-for="item in vehicleOptions" :key="item.vehicleId" :label="item.plateNo + (item.vehicleType ? ' / ' + item.vehicleType : '')" :value="item.vehicleId" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="状态" prop="status">
              <el-radio-group v-model="form.status">
                <el-radio v-for="dict in dict.type.tms_common_status" :key="dict.value" :label="dict.value">{{ dict.label }}</el-radio>
              </el-radio-group>
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="身份证照片" prop="idCardImg">
              <image-upload v-model="form.idCardImg" :limit="1" :file-size="10" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="驾驶证照片" prop="licenseImg">
              <image-upload v-model="form.licenseImg" :limit="1" :file-size="10" />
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
import { listDriver, getDriver, delDriver, addDriver, updateDriver } from "@/api/tms/driver"
import { listEnabledCarrier } from "@/api/tms/carrier"
import { listVehicle } from "@/api/tms/vehicle"
import { assistantFormMixin } from "@/mixins/assistantFill"

export default {
  mixins: [
    assistantFormMixin({
      formKey: "driver",
      title: "司机信息",
      routePath: "/tms/driver",
      fields: [
        { prop: "driverName", label: "司机姓名" },
        { prop: "phone", label: "手机号" },
        { prop: "idCard", label: "身份证号" },
        { prop: "licenseNo", label: "驾驶证号" },
        { prop: "licenseType", label: "准驾车型" },
        { prop: "licenseExpire", label: "驾驶证有效期" },
        { prop: "remark", label: "备注" }
      ]
    })
  ],
  name: "TmsDriver",
  dicts: ['tms_common_status', 'tms_license_type'],
  data() {
    return {
      loading: true,
      ids: [],
      single: true,
      multiple: true,
      showSearch: true,
      total: 0,
      driverList: [],
      carrierOptions: [],
      vehicleOptions: [],
      title: "",
      open: false,
      queryParams: {
        pageNum: 1,
        pageSize: 10,
        carrierId: undefined,
        driverName: undefined,
        phone: undefined,
        status: undefined
      },
      form: {},
      rules: {
        carrierId: [{ required: true, message: "请选择所属承运商", trigger: "change" }],
        driverName: [{ required: true, message: "司机姓名不能为空", trigger: "blur" }],
        phone: [
          { required: true, message: "手机号不能为空", trigger: "blur" },
          { pattern: /^1[3-9]\d{9}$/, message: "请输入正确的手机号码", trigger: "blur" }
        ],
        idCard: [
          { required: true, message: "身份证号不能为空", trigger: "blur" },
          { pattern: /^\d{17}[\dXx]$/, message: "请输入正确的18位身份证号", trigger: "blur" }
        ],
        licenseNo: [{ required: true, message: "驾驶证号不能为空", trigger: "blur" }],
        licenseType: [{ required: true, message: "请选择准驾车型", trigger: "change" }]
      }
    }
  },
  created() {
    this.getCarriers()
    this.getList()
  },
  methods: {
    getCarriers() {
      listEnabledCarrier().then(response => {
        this.carrierOptions = response.data || []
      })
    },
    getVehicles(carrierId) {
      if (!carrierId) {
        this.vehicleOptions = []
        return
      }
      listVehicle({ pageNum: 1, pageSize: 200, carrierId: carrierId }).then(response => {
        this.vehicleOptions = response.rows || []
      })
    },
    getList() {
      this.loading = true
      listDriver(this.queryParams).then(response => {
        this.driverList = response.rows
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
        driverId: undefined,
        carrierId: undefined,
        driverName: undefined,
        phone: undefined,
        idCard: undefined,
        idCardImg: undefined,
        licenseNo: undefined,
        licenseImg: undefined,
        licenseType: "A2",
        licenseExpire: undefined,
        defaultVehicleId: undefined,
        status: "0"
      }
      this.vehicleOptions = []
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
      this.ids = selection.map(item => item.driverId)
      this.single = selection.length != 1
      this.multiple = !selection.length
    },
    handleCarrierChange(carrierId) {
      this.form.defaultVehicleId = undefined
      this.getVehicles(carrierId)
    },
    handleAdd() {
      this.reset()
      this.open = true
      this.title = "新增司机"
    },
    handleUpdate(row) {
      this.reset()
      const driverId = row.driverId || this.ids[0]
      getDriver(driverId).then(response => {
        this.form = response.data
        this.getVehicles(this.form.carrierId)
        this.open = true
        this.title = "修改司机"
      })
    },
    submitForm() {
      this.$refs["form"].validate(valid => {
        if (valid) {
          if (this.form.driverId != undefined) {
            updateDriver(this.form).then(() => {
              this.$modal.msgSuccess("修改成功")
              this.open = false
              this.getList()
            })
          } else {
            addDriver(this.form).then(() => {
              this.$modal.msgSuccess("新增成功")
              this.open = false
              this.getList()
            })
          }
        }
      })
    },
    handleDelete(row) {
      const driverIds = row.driverId || this.ids
      this.$modal.confirm('是否确认删除选中的司机？存在待提货运单时不允许删除。').then(() => {
        return delDriver(driverIds)
      }).then(() => {
        this.getList()
        this.$modal.msgSuccess("删除成功")
      }).catch(() => {})
    },
    handleExport() {
      this.download('tms/driver/export', {
        ...this.queryParams
      }, `driver_${new Date().getTime()}.xlsx`)
    }
  }
}
</script>
<style>
.driver-table .cell {
  font-size: 13px;
  line-height: 20px;
  white-space: nowrap;
}
</style>
