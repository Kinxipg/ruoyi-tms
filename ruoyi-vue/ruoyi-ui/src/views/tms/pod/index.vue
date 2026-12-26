<template>
  <div class="app-container">
    <el-form :model="queryParams" ref="queryForm" size="small" :inline="true" v-show="showSearch" label-width="92px">
      <el-form-item label="运单号" prop="shipmentNo">
        <el-input v-model="queryParams.shipmentNo" placeholder="请输入运单号" clearable style="width: 200px" @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="审核状态" prop="auditStatus">
        <el-select v-model="queryParams.auditStatus" placeholder="全部" clearable style="width: 140px">
          <el-option v-for="dict in dict.type.tms_audit_status" :key="dict.value" :label="dict.label" :value="dict.value" />
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" icon="el-icon-search" size="mini" @click="handleQuery">搜索</el-button>
        <el-button icon="el-icon-refresh" size="mini" @click="resetQuery">重置</el-button>
      </el-form-item>
    </el-form>

    <el-row :gutter="10" class="mb8">
      <el-col :span="1.5">
        <el-button type="warning" plain icon="el-icon-download" size="mini" @click="handleExport" v-hasPermi="['tms:pod:export']">导出</el-button>
      </el-col>
      <right-toolbar :showSearch.sync="showSearch" @queryTable="getList"></right-toolbar>
    </el-row>

    <el-table v-loading="loading" :data="podList" class="pod-table">
      <el-table-column label="运单号" prop="shipmentNo" width="165" align="center">
        <template slot-scope="scope">
          <el-link type="primary" :underline="false" @click="goShipment(scope.row.shipmentId)">{{ scope.row.shipmentNo }}</el-link>
        </template>
      </el-table-column>
      <el-table-column label="客户名称" prop="customerName" width="155" show-overflow-tooltip />
      
      <el-table-column label="签收数量" prop="signQty" width="80" align="center" />
      <el-table-column label="公司磅单号" prop="companyPodNo" width="150" align="center" />
      <el-table-column label="签收单" width="82" align="center">
        <template slot-scope="scope">
          <el-image v-if="scope.row.signPhoto" :src="imgUrl(scope.row.signPhoto)" :preview-src-list="[imgUrl(scope.row.signPhoto)]" fit="cover" style="width: 40px; height: 40px; border-radius: 4px">
              <div slot="error" class="img-error-sm">缺失</div>
            </el-image>
          <span v-else>-</span>
        </template>
      </el-table-column>
      <el-table-column label="复磅单" width="82" align="center">
        <template slot-scope="scope">
          <el-image v-if="scope.row.reweightPhoto" :src="imgUrl(scope.row.reweightPhoto)" :preview-src-list="[imgUrl(scope.row.reweightPhoto)]" fit="cover" style="width: 40px; height: 40px; border-radius: 4px">
              <div slot="error" class="img-error-sm">缺失</div>
            </el-image>
          <span v-else>-</span>
        </template>
      </el-table-column>
      <el-table-column label="审核状态" width="88" align="center">
        <template slot-scope="scope">
          <dict-tag :options="dict.type.tms_audit_status" :value="scope.row.auditStatus" />
        </template>
      </el-table-column>
      <el-table-column label="提交时间" prop="submitTime" width="150" align="center">
        <template slot-scope="scope">{{ parseTime(scope.row.submitTime) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="90" align="center" fixed="right" class-name="small-padding fixed-width">
        <template slot-scope="scope">
          <el-button v-if="scope.row.auditStatus === '0'" size="mini" type="text" icon="el-icon-s-check" @click="handleAudit(scope.row)" v-hasPermi="['tms:pod:audit']">审核</el-button>
          <span v-else style="color: #909399; font-size: 12px">已审核</span>
        </template>
      </el-table-column>
    </el-table>

    <pagination v-show="total>0" :total="total" :page.sync="queryParams.pageNum" :limit.sync="queryParams.pageSize" @pagination="getList" />

    <el-dialog title="磅单审核" :visible.sync="open" width="760px" append-to-body>
      <el-form ref="form" :model="form" :rules="rules" label-width="90px">
        <el-row>
          <el-col :span="12">
            <el-form-item label="运单号">{{ form.shipmentNo }}</el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="承运商">{{ form.carrierName }}</el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="签收数量">{{ form.signQty }}</el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="磅单号">{{ form.companyPodNo || '-' }}</el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="12">
          <el-col :span="12">
            <div class="pod-label">签收单照片</div>
            <el-image v-if="form.signPhoto" :src="imgUrl(form.signPhoto)" :preview-src-list="[imgUrl(form.signPhoto)]" fit="contain" style="width: 100%; height: 240px; background: #f5f7fa">
              <div slot="error" class="img-error">照片文件缺失或已失效</div>
            </el-image>
            <div v-else class="pod-empty">无</div>
          </el-col>
          <el-col :span="12">
            <div class="pod-label">复磅单照片</div>
            <el-image v-if="form.reweightPhoto" :src="imgUrl(form.reweightPhoto)" :preview-src-list="[imgUrl(form.reweightPhoto)]" fit="contain" style="width: 100%; height: 240px; background: #f5f7fa">
              <div slot="error" class="img-error">照片文件缺失或已失效</div>
            </el-image>
            <div v-else class="pod-empty">无</div>
          </el-col>
        </el-row>
        <el-form-item label="审核结果" prop="auditStatus" style="margin-top: 16px">
          <el-radio-group v-model="form.auditStatus">
            <el-radio label="1">审核通过</el-radio>
            <el-radio label="2">审核驳回</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="审核意见" prop="auditRemark">
          <el-input v-model="form.auditRemark" type="textarea" :rows="3" maxlength="200" show-word-limit placeholder="驳回时必须填写驳回原因，承运商可在移动端看到并重新上传" />
        </el-form-item>
      </el-form>
      <div slot="footer" class="dialog-footer">
        <el-button @click="open = false">取 消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitAudit">提交审核</el-button>
      </div>
    </el-dialog>
  </div>
</template>

<script>
import { listPod, auditPod } from "@/api/tms/pod"

export default {
  name: "TmsPod",
  dicts: ['tms_audit_status'],
  data() {
    const validateRemark = (rule, value, callback) => {
      if (this.form.auditStatus === "2" && !value) {
        callback(new Error("驳回时必须填写审核意见"))
      } else {
        callback()
      }
    }
    return {
      loading: true,
      submitting: false,
      showSearch: true,
      total: 0,
      podList: [],
      open: false,
      queryParams: {
        pageNum: 1,
        pageSize: 10,
        shipmentNo: undefined,
        auditStatus: undefined
      },
      form: {},
      rules: {
        auditStatus: [{ required: true, message: "请选择审核结果", trigger: "change" }],
        auditRemark: [{ validator: validateRemark, trigger: "blur" }]
      }
    }
  },
  created() {
    this.getList()
  },
  methods: {
    imgUrl(url) {
      if (!url) return ''
      if (url.indexOf('http') === 0 || url.indexOf('data:') === 0) return url
      return process.env.VUE_APP_BASE_API + url
    },
    getList() {
      this.loading = true
      listPod(this.queryParams).then(response => {
        this.podList = response.rows
        this.total = response.total
        this.loading = false
      })
    },
    handleQuery() {
      this.queryParams.pageNum = 1
      this.getList()
    },
    resetQuery() {
      this.resetForm("queryForm")
      this.handleQuery()
    },
    handleAudit(row) {
      this.form = Object.assign({}, row, { auditStatus: "1", auditRemark: "" })
      this.open = true
    },
    submitAudit() {
      this.$refs["form"].validate(valid => {
        if (!valid) {
          return
        }
        this.submitting = true
        const payload = {
          podId: this.form.podId,
          auditStatus: this.form.auditStatus,
          auditRemark: this.form.auditRemark
        }
        auditPod(payload).then(() => {
          this.submitting = false
          this.$modal.msgSuccess(this.form.auditStatus === "1" ? "审核通过，运单已更新为已签收" : "已驳回，等待承运商重新上传")
          this.open = false
          this.getList()
        }).catch(() => {
          this.submitting = false
        })
      })
    },
    goShipment(shipmentId) {
      if (shipmentId) {
        this.$router.push({ path: "/tms/shipment-detail", query: { shipmentId: shipmentId } })
      }
    },
    handleExport() {
      this.download("tms/pod/export", { ...this.queryParams }, `tms_pod_${new Date().getTime()}.xlsx`)
    }
  }
}
</script>

<style scoped>
.pod-label {
  font-size: 13px;
  color: #606266;
  margin-bottom: 8px;
}
.pod-empty {
  height: 240px;
  line-height: 240px;
  text-align: center;
  color: #909399;
  background: #f5f7fa;
  font-size: 13px;
}

.img-error {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  min-height: 60px;
  color: #909399;
  font-size: 13px;
  background: #f5f7fa;
}

.img-error-sm {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  color: #c0c4cc;
  font-size: 10px;
  background: #f5f7fa;
}
</style>
<style>
.pod-table .cell {
  font-size: 13px;
  line-height: 20px;
  white-space: nowrap;
}
</style>
