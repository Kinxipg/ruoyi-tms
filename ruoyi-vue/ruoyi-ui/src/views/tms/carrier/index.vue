<template>
  <div class="app-container">
    <el-form :model="queryParams" ref="queryForm" size="small" :inline="true" v-show="showSearch" label-width="92px">
      <el-form-item label="承运商名称" prop="carrierName">
        <el-input v-model="queryParams.carrierName" placeholder="请输入承运商名称" clearable @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="承运商编码" prop="carrierCode">
        <el-input v-model="queryParams.carrierCode" placeholder="请输入承运商编码" clearable @keyup.enter.native="handleQuery" />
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
        <el-button type="primary" plain icon="el-icon-plus" size="mini" @click="handleAdd" v-hasPermi="['tms:carrier:add']">新增</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="success" plain icon="el-icon-edit" size="mini" :disabled="single" @click="handleUpdate" v-hasPermi="['tms:carrier:edit']">修改</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="danger" plain icon="el-icon-delete" size="mini" :disabled="multiple" @click="handleDelete" v-hasPermi="['tms:carrier:remove']">删除</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="warning" plain icon="el-icon-download" size="mini" @click="handleExport" v-hasPermi="['tms:carrier:export']">导出</el-button>
      </el-col>
      <right-toolbar :showSearch.sync="showSearch" @queryTable="getList"></right-toolbar>
    </el-row>

    <el-table v-loading="loading" :data="carrierList" class="carrier-table" @selection-change="handleSelectionChange">
      <el-table-column type="selection" width="50" align="center" />
      <el-table-column label="编码" align="center" prop="carrierCode" width="95" />
      <el-table-column label="承运商名称" align="center" prop="carrierName" width="135" :show-overflow-tooltip="true" />
      <el-table-column label="联系人" align="center" prop="contactPerson" width="80" />
      <el-table-column label="联系电话" align="center" prop="contactPhone" width="110" />
      <el-table-column label="结算方式" align="center" prop="settleType" width="80" />
      <el-table-column label="税率(%)" align="center" prop="taxRate" width="70" />
      <el-table-column label="票种" align="center" prop="invoiceType" width="105" :show-overflow-tooltip="true" />
      <el-table-column label="司机/车辆" align="center" width="90">
        <template slot-scope="scope">
          <el-tag size="mini" type="info">{{ scope.row.driverCount || 0 }} / {{ scope.row.vehicleCount || 0 }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" align="center" prop="status" width="55">
        <template slot-scope="scope">
          <dict-tag :options="dict.type.tms_common_status" :value="scope.row.status" />
        </template>
      </el-table-column>
      <el-table-column label="操作" align="center" width="125" class-name="small-padding fixed-width">
        <template slot-scope="scope">
          <el-button size="mini" type="text" icon="el-icon-edit" @click="handleUpdate(scope.row)" v-hasPermi="['tms:carrier:edit']">修改</el-button>
          <el-button size="mini" type="text" icon="el-icon-delete" @click="handleDelete(scope.row)" v-hasPermi="['tms:carrier:remove']">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <pagination v-show="total>0" :total="total" :page.sync="queryParams.pageNum" :limit.sync="queryParams.pageSize" @pagination="getList" />

    <!-- 添加或修改承运商对话框 -->
    <el-dialog :title="title" :visible.sync="open" width="900px" append-to-body>
      <el-form ref="form" :model="form" :rules="rules" label-width="110px">
        <el-row>
          <el-col :span="12">
            <el-form-item label="承运商编码" prop="carrierCode">
              <el-input v-model="form.carrierCode" placeholder="请输入承运商编码" maxlength="30" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="承运商名称" prop="carrierName">
              <el-input v-model="form.carrierName" placeholder="请输入承运商名称" maxlength="100" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="联系人" prop="contactPerson">
              <el-input v-model="form.contactPerson" placeholder="请输入联系人" maxlength="30" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="联系电话" prop="contactPhone">
              <el-input v-model="form.contactPhone" placeholder="请输入联系电话" maxlength="20" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="邮箱" prop="email">
              <el-input v-model="form.email" placeholder="请输入邮箱" maxlength="50" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="道路运输证号" prop="licenseNo">
              <el-input v-model="form.licenseNo" placeholder="请输入道路运输经营许可证号" maxlength="50" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="办公地址" prop="address">
              <el-input v-model="form.address" placeholder="请输入办公地址" maxlength="200" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="合同开始" prop="contractStart">
              <el-date-picker v-model="form.contractStart" type="date" value-format="yyyy-MM-dd" placeholder="选择日期" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="合同结束" prop="contractEnd">
              <el-date-picker v-model="form.contractEnd" type="date" value-format="yyyy-MM-dd" placeholder="选择日期" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="结算方式" prop="settleType">
              <el-select v-model="form.settleType" placeholder="请选择结算方式" style="width:100%">
                <el-option v-for="item in settleTypeOptions" :key="item" :label="item" :value="item" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="税率(%)" prop="taxRate">
              <el-input-number v-model="form.taxRate" :min="0" :max="100" :precision="2" :step="1" controls-position="right" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="票种" prop="invoiceType">
              <el-select v-model="form.invoiceType" placeholder="请选择票种" style="width:100%">
                <el-option v-for="item in invoiceTypeOptions" :key="item" :label="item" :value="item" />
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
          <el-col :span="12">
            <el-form-item label="登录账号" prop="loginName">
              <el-input v-model="form.loginName" placeholder="承运商端登录账号" maxlength="30" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="登录密码" prop="password">
              <el-input v-model="form.password" type="password" show-password :placeholder="form.carrierId ? '留空表示不修改' : '请输入登录密码'" maxlength="30" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="营业执照" prop="licenseFile">
              <image-upload v-model="form.licenseFile" :limit="1" :file-size="10" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="备注" prop="remark">
              <el-input v-model="form.remark" type="textarea" placeholder="请输入内容" maxlength="500" />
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
import { listCarrier, getCarrier, delCarrier, addCarrier, updateCarrier } from "@/api/tms/carrier"

export default {
  name: "TmsCarrier",
  dicts: ['tms_common_status'],
  data() {
    return {
      loading: true,
      ids: [],
      single: true,
      multiple: true,
      showSearch: true,
      total: 0,
      carrierList: [],
      title: "",
      open: false,
      settleTypeOptions: ["月结", "现结", "预付", "到付"],
      invoiceTypeOptions: ["增值税专用发票", "增值税普通发票", "收据"],
      queryParams: {
        pageNum: 1,
        pageSize: 10,
        carrierName: undefined,
        carrierCode: undefined,
        status: undefined
      },
      form: {},
      rules: {
        carrierCode: [{ required: true, message: "承运商编码不能为空", trigger: "blur" }],
        carrierName: [{ required: true, message: "承运商名称不能为空", trigger: "blur" }],
        contactPerson: [{ required: true, message: "联系人不能为空", trigger: "blur" }],
        contactPhone: [
          { required: true, message: "联系电话不能为空", trigger: "blur" },
          { pattern: /^1[3-9]\d{9}$/, message: "请输入正确的手机号码", trigger: "blur" }
        ],
        loginName: [{ required: true, message: "登录账号不能为空", trigger: "blur" }],
        email: [{ pattern: /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/, message: "邮箱格式不正确", trigger: "blur" }]
      }
    }
  },
  created() {
    this.getList()
  },
  methods: {
    getList() {
      this.loading = true
      listCarrier(this.queryParams).then(response => {
        this.carrierList = response.rows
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
        carrierId: undefined,
        carrierCode: undefined,
        carrierName: undefined,
        contactPerson: undefined,
        contactPhone: undefined,
        email: undefined,
        address: undefined,
        licenseNo: undefined,
        licenseFile: undefined,
        contractStart: undefined,
        contractEnd: undefined,
        settleType: "月结",
        taxRate: 9,
        invoiceType: "增值税专用发票",
        loginName: undefined,
        password: undefined,
        status: "0",
        remark: undefined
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
      this.ids = selection.map(item => item.carrierId)
      this.single = selection.length != 1
      this.multiple = !selection.length
    },
    handleAdd() {
      this.reset()
      this.open = true
      this.title = "新增承运商"
    },
    handleUpdate(row) {
      this.reset()
      const carrierId = row.carrierId || this.ids[0]
      getCarrier(carrierId).then(response => {
        this.form = response.data
        this.open = true
        this.title = "修改承运商"
      })
    },
    submitForm() {
      this.$refs["form"].validate(valid => {
        if (valid) {
          if (this.form.carrierId != undefined) {
            updateCarrier(this.form).then(() => {
              this.$modal.msgSuccess("修改成功")
              this.open = false
              this.getList()
            })
          } else {
            addCarrier(this.form).then(() => {
              this.$modal.msgSuccess("新增成功")
              this.open = false
              this.getList()
            })
          }
        }
      })
    },
    handleDelete(row) {
      const carrierIds = row.carrierId || this.ids
      this.$modal.confirm('是否确认删除选中的承运商？').then(() => {
        return delCarrier(carrierIds)
      }).then(() => {
        this.getList()
        this.$modal.msgSuccess("删除成功")
      }).catch(() => {})
    },
    handleExport() {
      this.download('tms/carrier/export', {
        ...this.queryParams
      }, `carrier_${new Date().getTime()}.xlsx`)
    }
  }
}
</script>
<style>
.carrier-table .cell {
  font-size: 13px;
  line-height: 20px;
  white-space: nowrap;
}
</style>
