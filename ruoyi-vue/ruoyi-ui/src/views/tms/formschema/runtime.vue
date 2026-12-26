<template>
  <div class="app-container">
    <el-card shadow="never" style="margin-bottom: 12px">
      <div class="runtime-bar">
        <div class="runtime-bar-left">
          <span class="bar-label">当前表单 Schema：</span>
          <el-select v-model="currentFormKey" size="small" filterable style="width: 220px" @change="onSelectForm">
            <el-option v-for="item in formOptions" :key="item.formKey" :label="(item.formTitle || item.formKey) + '（' + item.formKey + ' v' + item.version + '）'" :value="item.formKey" />
          </el-select>
          <el-button size="small" icon="el-icon-refresh" :loading="schemaLoading" @click="reloadSchema">重新加载 Schema</el-button>
          <el-tag v-if="runtimeSchema" type="success" size="small" style="margin-left:4px">
            {{ runtimeSchema.formTitle }} · v{{ runtimeSchema.version }} · {{ (runtimeSchema.fields || []).length }} 个字段
          </el-tag>
          <el-tag v-if="isPreview" type="warning" size="small">草稿/指定版本预览</el-tag>
        </div>
        <div class="runtime-bar-right">
          <el-button v-if="isPreview" size="small" @click="backOnline">返回线上版本</el-button>
          <el-button v-if="!isPreview" size="small" type="info" plain icon="el-icon-document" @click="schemaInfoOpen = true">查看 Schema 定义</el-button>
        </div>
      </div>
      <div class="runtime-tip">
        零代码接入说明：本页面完全由线上 YAML Schema 动态渲染（支持 text / phone / idcard / date / number / select / textarea / plate / datasource / dict / array / attachment 共 12 种类型），无需编写任何 Java 或 Vue 代码。可直接点击右下角「AI 填报助手」用自然语言或照片填报。
      </div>
    </el-card>

    <el-alert
      v-if="isPreview"
      type="warning"
      :closable="false"
      show-icon
      class="mb8"
      title="当前为指定版本表单预览模式：可体验字段联动与校验，也可体验 AI 助手预览回填；为避免污染线上数据，预览模式下不提供落库新增/修改。"
    />

    <template v-if="!isPreview">
      <el-form :model="queryParams" size="small" :inline="true" label-width="80px" @submit.native.prevent>
        <el-form-item label="关键字">
          <el-input v-model="queryParams.keyword" placeholder="搜索记录任意字段内容" clearable style="width: 240px" @keyup.enter.native="handleQuery" />
        </el-form-item>
        <el-form-item label="记录状态">
          <el-select v-model="queryParams.status" placeholder="全部" clearable style="width: 140px" @change="handleQuery">
            <el-option label="正常" value="0" />
            <el-option label="停用" value="1" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" icon="el-icon-search" size="mini" @click="handleQuery">搜索</el-button>
          <el-button icon="el-icon-refresh" size="mini" @click="resetQuery">重置</el-button>
        </el-form-item>
      </el-form>

      <el-row :gutter="10" class="mb8">
        <el-col :span="1.5">
          <el-button type="primary" plain icon="el-icon-plus" size="mini" @click="handleAdd" v-hasPermi="['tms:dynamic:add']">新增记录</el-button>
        </el-col>
        <right-toolbar :showSearch.sync="showSearch" @queryTable="getList" />
      </el-row>

      <el-table v-loading="loading" :data="recordList" border size="small">
        <el-table-column type="expand">
          <template slot-scope="scope">
            <el-descriptions :column="3" border size="mini" style="margin: 6px 16px">
              <el-descriptions-item v-for="f in (runtimeSchema && runtimeSchema.fields) || []" :key="f.prop" :label="f.label">
                <template v-if="f.type === 'attachment'">
                  <el-link v-if="scope.row[f.prop]" type="primary" :href="fullUrl(scope.row[f.prop])" target="_blank">查看附件</el-link>
                  <span v-else>-</span>
                </template>
                <template v-else-if="f.type === 'array'">
                  <span>{{ formatArray(scope.row[f.prop]) }}</span>
                </template>
                <template v-else>{{ formatCell(scope.row[f.prop], f) }}</template>
              </el-descriptions-item>
              <el-descriptions-item label="Schema 版本">v{{ scope.row.schemaVersion }}</el-descriptions-item>
              <el-descriptions-item label="创建人">{{ scope.row.createBy }}</el-descriptions-item>
              <el-descriptions-item label="创建时间">{{ scope.row.createTime }}</el-descriptions-item>
            </el-descriptions>
          </template>
        </el-table-column>
        <el-table-column label="记录ID" prop="recordId" width="80" align="center" />
        <el-table-column
          v-for="col in listColumns"
          :key="col.prop"
          :label="col.label"
          :prop="col.prop"
          :min-width="col.type === 'textarea' ? 200 : 130"
          show-overflow-tooltip
        >
          <template slot-scope="scope">{{ formatCell(scope.row[col.prop], col) }}</template>
        </el-table-column>
        <el-table-column label="版本" prop="schemaVersion" width="70" align="center">
          <template slot-scope="scope">v{{ scope.row.schemaVersion }}</template>
        </el-table-column>
        <el-table-column label="创建时间" prop="createTime" width="155" align="center" />
        <el-table-column label="操作" align="center" width="200" fixed="right" class-name="small-padding fixed-width">
          <template slot-scope="scope">
            <el-button size="mini" type="text" icon="el-icon-view" @click="handleDetail(scope.row)" v-hasPermi="['tms:dynamic:query', 'tms:schema:list']">详情</el-button>
            <el-button size="mini" type="text" icon="el-icon-edit" @click="handleEdit(scope.row)" v-hasPermi="['tms:dynamic:edit']">修改</el-button>
            <el-button size="mini" type="text" icon="el-icon-delete" @click="handleDelete(scope.row)" v-hasPermi="['tms:dynamic:remove']">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <pagination v-show="total > 0" :total="total" :page.sync="queryParams.pageNum" :limit.sync="queryParams.pageSize" @pagination="getList" />
    </template>

    <!-- 新增 / 修改弹窗 -->
    <el-dialog :title="dialogTitle" :visible.sync="dialogOpen" width="960px" append-to-body :close-on-click-modal="false">
      <dynamic-form
        v-if="dialogOpen && runtimeSchema"
        ref="dynamicForm"
        :key="dialogFormKey"
        :fields="runtimeSchema.fields || []"
        :value="editInitial"
        :readonly="dialogMode === 'detail'"
        :label-width="'120px'"
      />
      <div slot="footer" class="dialog-footer">
        <template v-if="dialogMode !== 'detail' && !isPreview">
          <el-button type="primary" :loading="submitting" @click="submitDialog">保 存</el-button>
        </template>
        <el-button v-else-if="dialogMode === 'edit' && isPreview" type="warning" plain @click="$message.info('草稿预览模式不落库；请先在 Schema 管理中发布上线')">预览模式不保存</el-button>
        <el-button @click="dialogOpen = false">{{ dialogMode === 'detail' ? '关 闭' : '取 消' }}</el-button>
      </div>
    </el-dialog>

    <!-- Schema 定义查看 -->
    <el-dialog title="运行时 Schema（后端解析后 JSON）" :visible.sync="schemaInfoOpen" width="820px" append-to-body>
      <pre class="schema-pre">{{ prettySchema }}</pre>
    </el-dialog>
  </div>
</template>

<script>
import DynamicForm from '@/components/DynamicForm'
import { listFormSchema, getOnlineRuntimeSchema, getRuntimePreviewSchema } from '@/api/tms/formschema'
import { listDynamicRecords, getDynamicRecord, addDynamicRecord, updateDynamicRecord, delDynamicRecord } from '@/api/tms/dynamicForm'
import { registerForm, unregisterForm } from '@/utils/assistantRegistry'

export default {
  name: 'TmsDynamicFormRuntime',
  components: { DynamicForm },
  data() {
    return {
      loading: false,
      schemaLoading: false,
      submitting: false,
      showSearch: true,
      total: 0,
      formOptions: [],
      currentFormKey: '',
      runtimeSchema: null,
      schemaId: undefined,
      recordList: [],
      dialogOpen: false,
      dialogMode: 'add',
      dialogTitle: '',
      dialogFormKey: 0,
      editInitial: {},
      currentRecordId: undefined,
      queryParams: { pageNum: 1, pageSize: 10, keyword: undefined, status: undefined },
      schemaInfoOpen: false
    }
  },
  computed: {
    isPreview() {
      return !!this.schemaId
    },
    listColumns() {
      if (!this.runtimeSchema || !this.runtimeSchema.fields) return []
      return this.runtimeSchema.fields.filter(f => f.type !== 'array' && f.type !== 'attachment').slice(0, 5)
    },
    prettySchema() {
      return JSON.stringify(this.runtimeSchema || {}, null, 2)
    }
  },
  watch: {
    '$route.query': {
      handler(q) {
        const targetKey = (q && q.formKey) || this.currentFormKey || 'warehouse'
        const sid = q && q.schemaId ? Number(q.schemaId) : undefined
        if (targetKey !== this.currentFormKey || sid !== this.schemaId) {
          this.schemaId = sid
          this.loadSchema(targetKey)
        }
      }
    }
  },
  created() {
    const q = this.$route.query || {}
    this.schemaId = q.schemaId ? Number(q.schemaId) : undefined
    this.currentFormKey = q.formKey || 'warehouse'
    this.loadFormOptions()
    this.loadSchema(this.currentFormKey)
  },
  beforeDestroy() {
    if (this.currentFormKey) unregisterForm(this.currentFormKey)
  },
  methods: {
    loadFormOptions() {
      listFormSchema({ pageNum: 1, pageSize: 200, status: 'online' }).then(res => {
        const rows = res.rows || []
        const map = {}
        rows.forEach(r => { if (!map[r.formKey]) map[r.formKey] = r })
        this.formOptions = Object.values(map)
        if (!this.formOptions.some(f => f.formKey === this.currentFormKey) && this.currentFormKey) {
          this.formOptions.unshift({ formKey: this.currentFormKey, formTitle: this.currentFormKey, version: '' })
        }
      }).catch(() => {})
    },
    reloadSchema() {
      this.loadSchema(this.currentFormKey)
    },
    onSelectForm(key) {
      this.schemaId = undefined
      this.queryParams.pageNum = 1
      this.queryParams.keyword = undefined
      this.$router.replace({ path: '/tms/dynamic-form', query: { formKey: key } }).catch(() => {})
      this.loadSchema(key)
    },
    backOnline() {
      this.schemaId = undefined
      this.$router.replace({ path: '/tms/dynamic-form', query: { formKey: this.currentFormKey } }).catch(() => {})
      this.loadSchema(this.currentFormKey)
    },
    loadSchema(formKey) {
      this.schemaLoading = true
      this.runtimeSchema = null
      const req = this.schemaId ? getRuntimePreviewSchema(this.schemaId) : getOnlineRuntimeSchema(formKey)
      req.then(res => {
        const schema = res.data || {}
        this.runtimeSchema = schema
        if (schema.formKey) {
          if (this.currentFormKey && this.currentFormKey !== schema.formKey) unregisterForm(this.currentFormKey)
          this.currentFormKey = schema.formKey
          this.registerAssistant()
        }
        if (!this.isPreview) this.getList()
      }).catch(err => {
        this.$message.error((err && err.message) || '未找到该表单的线上 Schema，请先在「表单Schema」中发布上线')
      }).finally(() => { this.schemaLoading = false })
    },
    registerAssistant() {
      if (!this.runtimeSchema) return
      const formKey = this.runtimeSchema.formKey || this.currentFormKey
      const fields = (this.runtimeSchema.fields || []).map(f => ({ prop: f.prop, label: f.label }))
      const self = this
      registerForm({
        formKey: formKey,
        title: this.runtimeSchema.formTitle || formKey,
        routePath: '/tms/dynamic-form',
        fields: fields,
        isOpen: () => self.dialogOpen && self.dialogMode !== 'detail',
        open: () => { self.handleAdd() },
        getValues: () => (self.$refs.dynamicForm ? self.$refs.dynamicForm.getValues() : {}),
        setValues: vals => {
          if (!self.$refs.dynamicForm) return { applied: [], skipped: [] }
          return self.$refs.dynamicForm.setValues(vals)
        },
        setRevision: changes => {
          if (!self.$refs.dynamicForm) return { applied: [] }
          return self.$refs.dynamicForm.setRevision(changes)
        },
        highlight: items => {
          if (self.$refs.dynamicForm) self.$refs.dynamicForm.highlight(items)
        }
      })
    },
    pickValues(row) {
      const out = {}
      ;(this.runtimeSchema && this.runtimeSchema.fields || []).forEach(f => {
        if (row[f.prop] !== undefined && row[f.prop] !== null) out[f.prop] = row[f.prop]
      })
      return out
    },
    getList() {
      if (this.isPreview || !this.currentFormKey) return
      this.loading = true
      listDynamicRecords(this.currentFormKey, {
        pageNum: this.queryParams.pageNum,
        pageSize: this.queryParams.pageSize,
        keyword: this.queryParams.keyword || undefined,
        status: this.queryParams.status || undefined
      }).then(res => {
        this.recordList = res.rows || []
        this.total = res.total || 0
      }).finally(() => { this.loading = false })
    },
    handleQuery() {
      this.queryParams.pageNum = 1
      this.getList()
    },
    resetQuery() {
      this.queryParams.keyword = undefined
      this.queryParams.status = undefined
      this.handleQuery()
    },
    handleAdd() {
      if (!this.runtimeSchema) {
        this.$message.warning('Schema 尚未加载完成')
        return
      }
      this.dialogMode = 'add'
      this.currentRecordId = undefined
      this.editInitial = {}
      this.dialogTitle = '新增 ' + (this.runtimeSchema.formTitle || this.currentFormKey)
      this.dialogFormKey++
      this.dialogOpen = true
      this.registerAssistant()
    },
    handleEdit(row) {
      getDynamicRecord(row.recordId).then(res => {
        const record = res.data || row
        this.dialogMode = 'edit'
        this.currentRecordId = row.recordId
        this.editInitial = this.pickValues(record)
        this.dialogTitle = '修改记录 #' + row.recordId + '（' + (this.runtimeSchema.formTitle || '') + '）'
        this.dialogFormKey++
        this.dialogOpen = true
      })
    },
    handleDetail(row) {
      this.dialogMode = 'detail'
      this.currentRecordId = row.recordId
      this.editInitial = this.pickValues(row)
      this.dialogTitle = '记录详情 #' + row.recordId
      this.dialogFormKey++
      this.dialogOpen = true
    },
    handleDelete(row) {
      this.$modal.confirm('确认删除记录 #' + row.recordId + '？').then(() => delDynamicRecord(row.recordId)).then(() => {
        this.$message.success('删除成功')
        this.getList()
      }).catch(() => {})
    },
    submitDialog() {
      if (!this.$refs.dynamicForm) return
      this.$refs.dynamicForm.validate(valid => {
        if (!valid) return
        if (this.isPreview) {
          this.$message.info('草稿预览模式不写入数据库')
          return
        }
        this.submitting = true
        const values = this.$refs.dynamicForm.getValues()
        const req = this.dialogMode === 'edit'
          ? updateDynamicRecord(this.currentRecordId, { values: values })
          : addDynamicRecord({ formKey: this.currentFormKey, values: values })
        req.then(() => {
          this.$message.success(this.dialogMode === 'edit' ? '修改成功' : '新增成功')
          this.dialogOpen = false
          this.getList()
        }).finally(() => { this.submitting = false })
      })
    },
    fullUrl(url) {
      if (!url) return ''
      if (String(url).indexOf('http') === 0) return url
      return process.env.VUE_APP_BASE_API + url
    },
    formatArray(val) {
      if (!Array.isArray(val) || !val.length) return '-'
      return val.map((r, i) => {
        const parts = Object.keys(r || {}).filter(k => r[k] !== undefined && r[k] !== null && r[k] !== '').map(k => r[k])
        return (i + 1) + '.' + parts.join('/')
      }).join('；')
    },
    formatCell(val, field) {
      if (val === undefined || val === null || val === '') return '-'
      if (field && field.type === 'select' && field.enum) {
        // 若 enum 存的是编码可尝试映射，warehouse 为中文枚举直接展示
      }
      return val
    }
  }
}
</script>

<style scoped>
.runtime-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.bar-label { font-size: 13px; color: #303133; font-weight: 600; }
.runtime-tip {
  margin-top: 10px;
  font-size: 12px;
  color: #606266;
  line-height: 1.6;
}
.schema-pre {
  background: #f5f7fa;
  border-radius: 4px;
  padding: 12px;
  max-height: 60vh;
  overflow: auto;
  font-size: 12px;
}
</style>
