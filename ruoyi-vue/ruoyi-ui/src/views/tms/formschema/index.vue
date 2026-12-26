<template>
  <div class="app-container">
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="新增表单零代码接入"
      class="mb8"
    >
      <div slot="default">
        流程：新增草稿（粘贴 YAML）→ 发布/灰度 → 侧车自动生效（默认 30 秒内，无需重启 Python）。
        存量表单（司机/车辆/订单）仍走前端页面注册，本页只负责“字段定义”这一层。
      </div>
    </el-alert>

    <el-form :model="queryParams" ref="queryForm" size="small" :inline="true" v-show="showSearch" label-width="82px">
      <el-form-item label="表单标识" prop="formKey">
        <el-input v-model="queryParams.formKey" placeholder="如 driver / supplier" clearable @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="状态" prop="status">
        <el-select v-model="queryParams.status" placeholder="全部状态" clearable>
          <el-option v-for="item in statusOptions" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" icon="el-icon-search" size="mini" @click="handleQuery">搜索</el-button>
        <el-button icon="el-icon-refresh" size="mini" @click="resetQuery">重置</el-button>
      </el-form-item>
    </el-form>

    <el-row :gutter="10" class="mb8">
      <el-col :span="1.5">
        <el-button type="primary" plain icon="el-icon-plus" size="mini" @click="handleAdd" v-hasPermi="['tms:schema:add']">新增草稿</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="info" plain icon="el-icon-refresh" size="mini" @click="getList">刷新</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="success" plain icon="el-icon-s-data" size="mini" @click="goDynamicForm" v-hasPermi="['tms:schema:list']">运行表单数据</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button plain icon="el-icon-refresh-left" size="mini" @click="openRollbackLogs('')" v-hasPermi="['tms:schema:query']">回滚记录</el-button>
      </el-col>
      <right-toolbar :showSearch.sync="showSearch" @queryTable="getList"></right-toolbar>
    </el-row>

    <el-table v-loading="loading" :data="schemaList">
      <el-table-column label="表单标识" align="center" prop="formKey" width="110" />
      <el-table-column label="表单名称" align="center" prop="formTitle" width="130" :show-overflow-tooltip="true" />
      <el-table-column label="版本" align="center" prop="version" width="70" />
      <el-table-column label="状态" align="center" prop="status" width="90">
        <template slot-scope="scope">
          <el-tag size="mini" :type="statusTagType(scope.row.status)">{{ statusLabel(scope.row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="灰度比例" align="center" prop="grayRatio" width="90">
        <template slot-scope="scope">
          <span v-if="scope.row.status === 'gray'">{{ scope.row.grayRatio }}%</span>
          <span v-else>-</span>
        </template>
      </el-table-column>
      <el-table-column label="发布时间" align="center" prop="onlineTime" width="160" />
      <el-table-column label="创建人" align="center" prop="createBy" width="90" />
      <el-table-column label="创建时间" align="center" prop="createTime" width="160" />
      <el-table-column label="备注" align="center" prop="remark" min-width="140" :show-overflow-tooltip="true" />
      <!-- 列总宽超过内容区时必须 fixed="right"，否则操作列被挤到视口外，只能靠横向滚动才点得到 -->
      <el-table-column label="操作" align="center" fixed="right" width="390" class-name="small-padding fixed-width">
        <template slot-scope="scope">
          <el-button size="mini" type="text" icon="el-icon-view" @click="handleView(scope.row)" v-hasPermi="['tms:schema:query']">详情</el-button>
          <el-button
            size="mini"
            type="text"
            icon="el-icon-video-play"
            @click="goRuntimePreview(scope.row)"
            v-hasPermi="['tms:schema:query']"
          >{{ scope.row.status === 'online' ? '在线运行' : '预览' }}</el-button>
          <el-button
            v-if="scope.row.status === 'online'"
            size="mini"
            type="text"
            icon="el-icon-refresh-left"
            style="color:#e6a23c"
            @click="handleRollback(scope.row)"
            v-hasPermi="['tms:schema:rollback', 'tms:schema:publish']"
          >回滚</el-button>
          <el-button
            size="mini"
            type="text"
            icon="el-icon-edit"
            :disabled="scope.row.status !== 'draft'"
            @click="handleUpdate(scope.row)"
            v-hasPermi="['tms:schema:edit']"
          >编辑</el-button>
          <el-button
            size="mini"
            type="text"
            icon="el-icon-upload2"
            :disabled="scope.row.status === 'online'"
            @click="handlePublish(scope.row)"
            v-hasPermi="['tms:schema:publish']"
          >发布</el-button>
          <el-button
            size="mini"
            type="text"
            icon="el-icon-share"
            :disabled="scope.row.status === 'offline'"
            @click="handleGray(scope.row)"
            v-hasPermi="['tms:schema:publish']"
          >灰度</el-button>
          <el-button
            size="mini"
            type="text"
            icon="el-icon-download"
            :disabled="scope.row.status === 'offline'"
            @click="handleOffline(scope.row)"
            v-hasPermi="['tms:schema:publish']"
          >下线</el-button>
          <el-button
            size="mini"
            type="text"
            icon="el-icon-delete"
            :disabled="scope.row.status === 'online' || scope.row.status === 'gray'"
            @click="handleDelete(scope.row)"
            v-hasPermi="['tms:schema:remove']"
          >删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <pagination v-show="total > 0" :total="total" :page.sync="queryParams.pageNum" :limit.sync="queryParams.pageSize" @pagination="getList" />

    <!-- 新增/编辑草稿 -->
    <el-dialog :title="title" :visible.sync="open" width="900px" append-to-body>
      <el-form ref="form" :model="form" :rules="rules" label-width="92px">
        <el-row>
          <el-col :span="12">
            <el-form-item label="表单标识" prop="formKey">
              <el-input v-model="form.formKey" :disabled="!isNew" placeholder="英文标识，如 supplier" maxlength="32" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="表单名称" prop="formTitle">
              <el-input v-model="form.formTitle" placeholder="留空则用 YAML 里的 title" maxlength="64" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="变更说明" prop="remark">
          <el-input v-model="form.remark" placeholder="这次改了什么（会记在版本历史里）" maxlength="255" />
        </el-form-item>
        <el-form-item label="YAML 定义" prop="yamlContent">
          <el-input
            v-model="form.yamlContent"
            type="textarea"
            :rows="18"
            placeholder="粘贴表单 YAML（必须包含 formKey / title / fields）"
            class="yaml-input"
          />
          <div class="yaml-tips">
            <el-button type="text" icon="el-icon-document-copy" @click="fillTemplate">载入供应商模板</el-button>
            <el-button type="text" icon="el-icon-document-copy" @click="fillFullTemplate">载入 12 类型全能力模板</el-button>
            <span>支持 12 种类型：text / phone / idcard / date / number / select / textarea / plate / datasource(provider) / dict(dictType) / array(items) / attachment(extractTo)</span>
          </div>
        </el-form-item>
      </el-form>
      <div slot="footer" class="dialog-footer">
        <el-button type="primary" @click="submitForm">保 存</el-button>
        <el-button @click="open = false">取 消</el-button>
      </div>
    </el-dialog>

    <!-- 详情 -->
    <el-dialog title="表单版本详情" :visible.sync="viewOpen" width="900px" append-to-body>
      <el-descriptions :column="2" border size="small">
        <el-descriptions-item label="表单标识">{{ view.formKey }}</el-descriptions-item>
        <el-descriptions-item label="表单名称">{{ view.formTitle }}</el-descriptions-item>
        <el-descriptions-item label="版本">{{ view.version }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{ statusLabel(view.status) }}</el-descriptions-item>
        <el-descriptions-item label="灰度比例">{{ view.grayRatio || 0 }}%</el-descriptions-item>
        <el-descriptions-item label="字段数">{{ view.fieldCount || 0 }}</el-descriptions-item>
        <el-descriptions-item label="发布时间">{{ view.onlineTime || '-' }}</el-descriptions-item>
        <el-descriptions-item label="创建人">{{ view.createBy }}</el-descriptions-item>
      </el-descriptions>
      <el-divider content-position="left">YAML 正文</el-divider>
      <pre class="yaml-pre">{{ view.yamlContent }}</pre>
      <el-divider content-position="left">侧车实况（真实生效内容）</el-divider>
      <div v-loading="sidecarLoading">
        <el-alert v-if="sidecarError" type="warning" :closable="false" :title="sidecarError" />
        <template v-else-if="sidecar">
          <p class="sidecar-line">
            侧车识别到：<b>{{ sidecar.title }}</b>（{{ sidecar.formKey }}）
            <el-tag size="mini" type="success">v{{ sidecar.version || 'yaml' }}</el-tag>
            <el-tag size="mini" :type="sidecar.source === 'db' ? 'success' : 'info'">{{ sidecar.source }}</el-tag>
          </p>
          <el-table :data="sidecar.fields" size="mini" border>
            <el-table-column label="字段" prop="prop" width="150" />
            <el-table-column label="名称" prop="label" width="130" />
            <el-table-column label="类型" prop="type" width="100" />
            <el-table-column label="必填" width="70" align="center">
              <template slot-scope="s">{{ s.row.required ? '是' : '否' }}</template>
            </el-table-column>
            <el-table-column label="可自动填" width="90" align="center">
              <template slot-scope="s">{{ s.row.fillable ? '是' : '否' }}</template>
            </el-table-column>
            <el-table-column label="提示" prop="hint" :show-overflow-tooltip="true" />
          </el-table>
        </template>
      </div>
    </el-dialog>

    <!-- 灰度比例 -->
    <el-dialog title="灰度发布" :visible.sync="grayOpen" width="420px" append-to-body>
      <el-form label-width="92px">
        <el-form-item label="目标版本">{{ grayForm.formKey }} v{{ grayForm.version }}</el-form-item>
        <el-form-item label="灰度比例">
          <el-input-number v-model="grayRatio" :min="1" :max="100" :step="5" />
          <span class="gray-tip">% 的用户会命中该版本（按 userId 哈希稳定分流，未命中者用线上版本）</span>
        </el-form-item>
      </el-form>
      <div slot="footer" class="dialog-footer">
        <el-button type="primary" @click="submitGray">确 定</el-button>
        <el-button @click="grayOpen = false">取 消</el-button>
      </div>
    </el-dialog>

    <!-- 手动回滚弹窗 -->
    <el-dialog title="Schema 版本回滚" :visible.sync="rollbackOpen" width="540px" append-to-body>
      <el-alert type="warning" :closable="false" show-icon class="mb8"
        :title="'当前线上版本为「' + rbForm.formKey + ' v' + rbCurrentVersion + '」，回滚将切换线上版本并立即刷新侧车缓存'" />
      <el-form label-width="96px" size="small">
        <el-form-item label="目标历史版本">
          <el-select v-model="rbTargetSchemaId" placeholder="留空则自动回滚到上一线上版本" clearable style="width:100%">
            <el-option v-for="v in rbCandidates" :key="v.schemaId" :label="'v' + v.version + '（上线于 ' + v.onlineTime + '）'" :value="v.schemaId" />
          </el-select>
        </el-form-item>
        <el-form-item label="回滚原因" required>
          <el-input v-model="rbReason" type="textarea" :rows="3" placeholder="必填：说明回滚原因（写入审计日志）" maxlength="200" />
        </el-form-item>
      </el-form>
      <div slot="footer" class="dialog-footer">
        <el-button type="primary" :loading="rbSubmitting" @click="submitRollback">确认回滚</el-button>
        <el-button @click="rollbackOpen = false">取 消</el-button>
      </div>
    </el-dialog>

    <!-- 回滚审计记录弹窗 -->
    <el-dialog :title="rbLogTitle" :visible.sync="rbLogOpen" width="980px" append-to-body>
      <el-table v-loading="rbLogLoading" :data="rbLogs" size="mini" border max-height="460">
        <el-table-column label="表单" prop="formKey" width="100" align="center" />
        <el-table-column label="版本变化" width="120" align="center">
          <template slot-scope="s">v{{ s.row.fromVersion }} → v{{ s.row.toVersion }}</template>
        </el-table-column>
        <el-table-column label="触发方式" width="100" align="center">
          <template slot-scope="s">
            <el-tag size="mini" :type="s.row.triggerType === 'auto' ? 'danger' : 'info'">{{ s.row.triggerType === 'auto' ? '自动' : '手动' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="错误率/样本" width="120" align="center">
          <template slot-scope="s">
            <span v-if="s.row.errorRate != null">{{ (Number(s.row.errorRate) * 100).toFixed(1) }}% ({{ s.row.sampleCount }})</span>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column label="回滚原因" prop="reason" min-width="220" show-overflow-tooltip />
        <el-table-column label="操作人" prop="operator" width="110" align="center" />
        <el-table-column label="时间" prop="createTime" width="165" align="center" />
      </el-table>
      <div slot="footer" class="dialog-footer">
        <el-button @click="rbLogOpen = false">关 闭</el-button>
      </div>
    </el-dialog>
  </div>
</template>

<script>
import {
  listFormSchema,
  getFormSchema,
  addFormSchema,
  updateFormSchema,
  publishFormSchema,
  grayFormSchema,
  offlineFormSchema,
  delFormSchema,
  listFormSchemaVersions,
  rollbackFormSchema,
  listSchemaRollbackLogs
} from '@/api/tms/formschema'
import { getAssistantSchema } from '@/api/tms/assistant'

const FULL_TEMPLATE = `formKey: warehouse
title: 仓库档案
routePath: /tms/dynamic-form?formKey=warehouse
keywords:
  - 仓库
  - 库房
fields:
  - prop: warehouseCode
    label: 仓库编码
    type: text
    required: true
  - prop: managerPhone
    label: 负责人电话
    type: phone
    required: true
  - prop: managerIdCard
    label: 负责人身份证
    type: idcard
  - prop: carPlate
    label: 常驻车牌
    type: plate
  - prop: checkDate
    label: 验收日期
    type: date
  - prop: capacity
    label: 库容(吨)
    type: number
  - prop: province
    label: 所在省
    type: datasource
    provider: region:province
    required: true
  - prop: city
    label: 所在市
    type: datasource
    provider: region:city
    parent: province
    required: true
  - prop: packageType
    label: 主要包装
    type: dict
    dictType: tms_package_type
  - prop: costDept
    label: 归属部门
    type: select
    enum: [销售, 研发, 项目]
  - prop: attachmentUrl
    label: 仓库资料附件
    type: attachment
    extractTo: remark
  - prop: remark
    label: 备注
    type: textarea
  - prop: goodsList
    label: 常备货物
    type: array
    items:
      - prop: goodsName
        label: 货品名称
        type: text
        required: true
      - prop: planQty
        label: 常备数量
        type: number
        required: true
      - prop: unit
        label: 单位
        type: dict
        dictType: tms_carry_unit
`

const SUPPLIER_TEMPLATE = `formKey: supplier
title: 供应商信息
routePath: /tms/supplier
keywords:
  - 供应商
  - 供货商
  - 供货方
fields:
  - prop: supplierName
    label: 供应商名称
    type: text
    required: true
    hint: 公司全称
    maxLen: 100
  - prop: contactPerson
    label: 联系人
    type: text
    maxLen: 32
  - prop: contactPhone
    label: 联系电话
    type: phone
    sensitive: true
    maxLen: 11
  - prop: settleType
    label: 结算方式
    type: select
    enum:
      - 月结
      - 半月结
      - 现结
  - prop: taxRate
    label: 税率(%)
    type: number
  - prop: address
    label: 地址
    type: textarea
    maxLen: 200
`

export default {
  name: 'TmsFormSchema',
  data() {
    return {
      loading: false,
      showSearch: true,
      total: 0,
      schemaList: [],
      statusOptions: [
        { value: 'draft', label: '草稿' },
        { value: 'gray', label: '灰度' },
        { value: 'online', label: '线上' },
        { value: 'offline', label: '下线' }
      ],
      queryParams: {
        pageNum: 1,
        pageSize: 10,
        formKey: undefined,
        status: undefined
      },
      title: '',
      open: false,
      isNew: true,
      form: {},
      rules: {
        formKey: [
          { required: true, message: '表单标识不能为空', trigger: 'blur' },
          { pattern: /^[a-zA-Z][a-zA-Z0-9_-]{0,31}$/, message: '字母开头，允许字母/数字/下划线/中划线，最长 32', trigger: 'blur' }
        ],
        yamlContent: [{ required: true, message: '表单 YAML 不能为空', trigger: 'blur' }]
      },
      viewOpen: false,
      view: {},
      sidecar: null,
      sidecarError: '',
      sidecarLoading: false,
      grayOpen: false,
      grayForm: {},
      grayRatio: 10,
      rollbackOpen: false,
      rbSubmitting: false,
      rbForm: {},
      rbCurrentVersion: undefined,
      rbTargetSchemaId: undefined,
      rbCandidates: [],
      rbReason: '',
      rbLogOpen: false,
      rbLogLoading: false,
      rbLogTitle: 'Schema 回滚记录',
      rbLogs: []
    }
  },
  created() {
    this.getList()
  },
  methods: {
    statusLabel(status) {
      const hit = this.statusOptions.find(item => item.value === status)
      return hit ? hit.label : status
    },
    statusTagType(status) {
      if (status === 'online') return 'success'
      if (status === 'gray') return 'warning'
      if (status === 'draft') return 'info'
      return 'danger'
    },
    getList() {
      this.loading = true
      listFormSchema(this.queryParams)
        .then(res => {
          this.schemaList = res.rows || []
          this.total = res.total || 0
        })
        .finally(() => {
          this.loading = false
        })
    },
    handleQuery() {
      this.queryParams.pageNum = 1
      this.getList()
    },
    resetQuery() {
      this.resetForm('queryForm')
      this.handleQuery()
    },
    reset() {
      this.form = {
        schemaId: undefined,
        formKey: undefined,
        formTitle: undefined,
        yamlContent: '',
        remark: undefined
      }
      this.resetForm('form')
    },
    handleAdd() {
      this.reset()
      this.isNew = true
      this.title = '新增表单草稿'
      this.open = true
    },
    handleUpdate(row) {
      this.reset()
      this.isNew = false
      this.title = '编辑表单草稿'
      getFormSchema(row.schemaId).then(res => {
        this.form = res.data
        this.open = true
      })
    },
    submitForm() {
      this.$refs['form'].validate(valid => {
        if (!valid) return
        const action = this.isNew ? addFormSchema(this.form) : updateFormSchema(this.form)
        action.then(res => {
          // 新建成功时后端返回的是影响行数，这里统一以“重新拉列表”为准
          this.$modal.msgSuccess(this.isNew ? '草稿已创建，请确认无误后发布' : '保存成功')
          this.open = false
          this.getList()
        })
      })
    },
    handleView(row) {
      this.sidecar = null
      this.sidecarError = ''
      this.viewOpen = true
      getFormSchema(row.schemaId).then(res => {
        this.view = res.data
      })
      this.sidecarLoading = true
      getAssistantSchema(row.formKey, row.version)
        .then(res => {
          const data = res.data || {}
          if (!data.fields) {
            this.sidecarError = '侧车暂无该表单（该版本可能未发布/已下线）'
            return
          }
          this.sidecar = data
        })
        .catch(() => {
          this.sidecarError = '智能识别服务不可用，无法读取侧车实况'
        })
        .finally(() => {
          this.sidecarLoading = false
        })
    },
    handlePublish(row) {
      this.$modal
        .confirm('确认发布「' + row.formKey + ' v' + row.version + '」？发布后同表单的旧线上版本会自动下线。')
        .then(() => publishFormSchema(row.schemaId))
        .then(() => {
          this.$modal.msgSuccess('已发布，侧车将在 30 秒内自动生效')
          this.getList()
        })
        .catch(() => {})
    },
    handleGray(row) {
      this.grayForm = row
      this.grayRatio = row.grayRatio > 0 ? row.grayRatio : 10
      this.grayOpen = true
    },
    submitGray() {
      grayFormSchema(this.grayForm.schemaId, this.grayRatio).then(() => {
        this.$modal.msgSuccess('已进入灰度（' + this.grayRatio + '%）')
        this.grayOpen = false
        this.getList()
      })
    },
    handleOffline(row) {
      this.$modal
        .confirm('确认下线「' + row.formKey + ' v' + row.version + '」？下线后该版本不再参与识别。')
        .then(() => offlineFormSchema(row.schemaId))
        .then(() => {
          this.$modal.msgSuccess('已下线')
          this.getList()
        })
        .catch(() => {})
    },
    handleDelete(row) {
      this.$modal
        .confirm('确认删除「' + row.formKey + ' v' + row.version + '」？')
        .then(() => delFormSchema(row.schemaId))
        .then(() => {
          this.$modal.msgSuccess('已删除')
          this.getList()
        })
        .catch(() => {})
    },
    fillTemplate() {
      this.form.yamlContent = SUPPLIER_TEMPLATE
      if (!this.form.formKey) this.form.formKey = 'supplier'
      if (!this.form.formTitle) this.form.formTitle = '供应商信息'
    },
    fillFullTemplate() {
      this.form.yamlContent = FULL_TEMPLATE
      if (!this.form.formKey || this.form.formKey === 'supplier') this.form.formKey = 'warehouse'
      if (!this.form.formTitle || this.form.formTitle === '供应商信息') this.form.formTitle = '仓库档案'
    },
    goDynamicForm() {
      this.$router.push({ path: '/tms/dynamic-form', query: { formKey: 'warehouse' } })
    },
    goRuntimePreview(row) {
      const query = { formKey: row.formKey }
      if (row.status !== 'online') query.schemaId = row.schemaId
      this.$router.push({ path: '/tms/dynamic-form', query: query })
    },
    handleRollback(row) {
      this.rbForm = row
      this.rbCurrentVersion = undefined
      this.rbTargetSchemaId = undefined
      this.rbCandidates = []
      this.rbReason = ''
      listFormSchemaVersions(row.formKey).then(res => {
        const list = res.data || []
        const online = list.find(v => v.status === 'online')
        this.rbCurrentVersion = online ? online.version : row.version
        this.rbCandidates = list.filter(v => v.onlineTime && (!online || v.schemaId !== online.schemaId))
        this.rollbackOpen = true
      })
    },
    submitRollback() {
      if (!this.rbReason || !this.rbReason.trim()) {
        this.$message.warning('请填写回滚原因')
        return
      }
      this.rbSubmitting = true
      rollbackFormSchema(this.rbForm.formKey, this.rbTargetSchemaId || undefined, this.rbReason.trim()).then(res => {
        this.$message.success((res && res.msg) || '回滚完成')
        this.rollbackOpen = false
        this.getList()
      }).finally(() => { this.rbSubmitting = false })
    },
    openRollbackLogs(formKey) {
      this.rbLogTitle = formKey ? ('Schema 回滚记录 - ' + formKey) : 'Schema 回滚记录（全部表单）'
      this.rbLogs = []
      this.rbLogOpen = true
      this.rbLogLoading = true
      listSchemaRollbackLogs(formKey || undefined).then(res => {
        this.rbLogs = res.data || []
      }).finally(() => { this.rbLogLoading = false })
    }
  }
}
</script>

<style scoped>
.yaml-input >>> .el-textarea__inner {
  font-family: Consolas, Monaco, 'Courier New', monospace;
  font-size: 12px;
  line-height: 1.5;
}
.yaml-tips {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 6px;
  color: #909399;
  font-size: 12px;
}
.yaml-pre {
  background: #f5f7fa;
  border: 1px solid #ebeef5;
  border-radius: 4px;
  padding: 10px;
  max-height: 240px;
  overflow: auto;
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
}
.sidecar-line {
  margin: 0 0 8px;
  font-size: 13px;
}
.gray-tip {
  margin-left: 8px;
  color: #909399;
  font-size: 12px;
}
</style>
