<template>
  <el-form ref="form" :model="values" :label-width="labelWidth" :disabled="readonly" class="dynamic-form">
    <el-row :gutter="14">
      <template v-for="item in fields">
        <el-col :key="item.prop" :span="item.type === 'textarea' || item.type === 'array' ? 24 : (item.span || 12)">
          <el-form-item
            :label="item.label"
            :prop="item.prop"
            :required="isFieldRequired(item)"
            :rules="rulesFor(item)"
            :class="{ 'df-non-fillable': item.fillable === false }"
          >
            <!-- 自动计算 / 不开放 AI 填充字段 -->
            <template v-if="item.fillable === false">
              <div class="df-readonly-wrap">
                <component
                  :is="scalarTag(item)"
                  v-bind="scalarAttrs(item)"
                  v-model="values[item.prop]"
                  :disabled="true"
                >
                  <el-option
                    v-for="opt in optionsOf(item)"
                    :key="opt.value"
                    :label="opt.label"
                    :value="opt.value"
                  />
                </component>
                <el-tooltip content="系统维护字段（fillable=false），AI 不会修改" placement="top">
                  <i class="el-icon-lock df-lock-icon"></i>
                </el-tooltip>
              </div>
            </template>

            <!-- 纯文本 -->
            <el-input
              v-else-if="item.type === 'text'"
              v-model="values[item.prop]"
              :placeholder="item.hint || ('请输入' + item.label)"
              :maxlength="item.maxLen || 200"
              clearable
            />

            <!-- 多行文本 -->
            <el-input
              v-else-if="item.type === 'textarea'"
              v-model="values[item.prop]"
              type="textarea"
              :rows="3"
              :placeholder="item.hint || ('请输入' + item.label)"
              :maxlength="item.maxLen || 500"
              show-word-limit
            />

            <!-- 手机号 -->
            <el-input
              v-else-if="item.type === 'phone'"
              v-model="values[item.prop]"
              :placeholder="item.hint || '请输入 11 位手机号'"
              maxlength="11"
              clearable
            >
              <i slot="prefix" class="el-icon-phone-outline"></i>
            </el-input>

            <!-- 身份证 -->
            <el-input
              v-else-if="item.type === 'idcard'"
              v-model="values[item.prop]"
              :placeholder="item.hint || '请输入 18 位身份证号'"
              maxlength="18"
              clearable
            />

            <!-- 车牌号 -->
            <el-input
              v-else-if="item.type === 'plate'"
              v-model="values[item.prop]"
              :placeholder="item.hint || '如：浙B12345 或 浙B12345D'"
              maxlength="10"
              clearable
            />

            <!-- 数字 -->
            <el-input-number
              v-else-if="item.type === 'number'"
              v-model="values[item.prop]"
              :precision="item.precision !== undefined ? item.precision : 3"
              :min="item.min !== undefined ? item.min : undefined"
              :max="item.max !== undefined ? item.max : undefined"
              controls-position="right"
              style="width: 100%"
            />

            <!-- 日期 -->
            <el-date-picker
              v-else-if="item.type === 'date'"
              v-model="values[item.prop]"
              type="date"
              value-format="yyyy-MM-dd"
              placeholder="请选择日期"
              style="width: 100%"
            />

            <!-- 静态下拉 -->
            <el-select
              v-else-if="item.type === 'select'"
              v-model="values[item.prop]"
              :placeholder="item.hint || ('请选择' + item.label)"
              clearable
              filterable
              style="width: 100%"
            >
              <el-option v-for="opt in optionsOf(item)" :key="opt.value" :label="opt.label" :value="opt.value"></el-option>
            </el-select>

            <!-- 字典下拉 -->
            <el-select
              v-else-if="item.type === 'dict'"
              v-model="values[item.prop]"
              :placeholder="item.hint || ('请选择' + item.label)"
              clearable
              filterable
              style="width: 100%"
            >
              <el-option v-for="opt in dictOptions(item)" :key="opt.value" :label="opt.label" :value="opt.value"></el-option>
            </el-select>

            <!-- 数据源下拉（含省市区 parent 级联） -->
            <div v-else-if="item.type === 'datasource'" class="df-datasource">
              <el-select
                v-model="values[item.prop]"
                :placeholder="dsPlaceholder(item)"
                clearable
                filterable
                remote
                allow-create
                :remote-method="kw => loadDatasource(item, kw)"
                :loading="dsLoading[item.prop]"
                style="width: 100%"
                @focus="loadDatasource(item, '')"
                @change="onDatasourceChange(item, $event)"
              >
                <el-option v-for="opt in dsOptions[item.prop] || []" :key="String(opt.value)" :label="opt.label" :value="opt.value">
                  <span>{{ opt.label }}</span>
                  <span v-if="opt.extra && opt.extra.code" style="float:right;color:#8492a6;font-size:11px">{{ opt.extra.code }}</span>
                </el-option>
              </el-select>
            </div>

            <!-- 附件上传 + extractTo 识别回填 -->
            <div v-else-if="item.type === 'attachment'" class="df-attachment">
              <div class="df-attach-row">
                <el-upload
                  action="#"
                  :http-request="req => uploadAttachment(req, item)"
                  :show-file-list="false"
                  accept="image/*,.pdf,.doc,.docx,.xls,.xlsx"
                >
                  <el-button size="small" type="primary" plain icon="el-icon-upload2" :loading="attachLoading[item.prop]">上传附件</el-button>
                </el-upload>
                <el-button
                  v-if="item.extractTo"
                  size="small"
                  type="warning"
                  plain
                  icon="el-icon-magic-stick"
                  :disabled="!values[item.prop]"
                  :loading="attachOcrLoading[item.prop]"
                  @click="ocrFromAttachment(item)"
                >按附件识别回填</el-button>
              </div>
              <div v-if="values[item.prop]" class="df-attach-preview">
                <el-image
                  v-if="isImageUrl(values[item.prop])"
                  :src="fullUrl(values[item.prop])"
                  :preview-src-list="[fullUrl(values[item.prop])]"
                  fit="cover"
                  style="width: 96px; height: 72px; border-radius: 4px"
                />
                <el-link type="primary" :href="fullUrl(values[item.prop])" target="_blank" style="margin-left:6px">
                  查看/下载附件 <i class="el-icon-link"></i>
                </el-link>
                <el-button type="text" size="mini" style="color:#f56c6c;margin-left:8px" @click="values[item.prop] = undefined">清除</el-button>
              </div>
              <div v-if="item.extractTo" class="df-hint">识别文字将提取到字段：{{ item.extractTo }}</div>
            </div>

            <!-- 明细数组（递归渲染 items，禁止再嵌套 array） -->
            <div v-else-if="item.type === 'array'" class="df-array">
              <div class="df-array-toolbar">
                <el-button size="mini" type="primary" plain icon="el-icon-plus" :disabled="readonly" @click="addRow(item)">添加一行</el-button>
                <span class="df-hint" style="margin-left:8px">共 {{ (values[item.prop] || []).length }} 行</span>
              </div>
              <div v-for="(row, rIdx) in (values[item.prop] || [])" :key="rIdx" class="df-array-card">
                <div class="df-array-card-head">
                  <span>第 {{ rIdx + 1 }} 行</span>
                  <el-button type="text" size="mini" style="color:#f56c6c" :disabled="readonly" @click="removeRow(item, rIdx)">删除</el-button>
                </div>
                <el-row :gutter="12">
                  <el-col v-for="sub in (item.items || [])" :key="sub.prop" :span="sub.type === 'textarea' || sub.type === 'array' ? 24 : 8">
                    <el-form-item
                      :label="sub.label"
                      :label-width="'96px'"
                      :required="isFieldRequired(sub) || sub.required === true"
                      label-position="top"
                      class="df-sub-item"
                    >
                      <!-- 数组子字段（不支持嵌套数组） -->
                      <el-input-number
                        v-if="sub.type === 'number'"
                        v-model="row[sub.prop]"
                        :precision="3"
                        :min="0"
                        controls-position="right"
                        size="small"
                        style="width:100%"
                      />
                      <el-select
                        v-else-if="sub.type === 'dict'"
                        v-model="row[sub.prop]"
                        size="small"
                        filterable
                        clearable
                        style="width:100%"
                        placeholder="请选择"
                      >
                        <el-option v-for="opt in dictOptions(sub)" :key="opt.value" :label="opt.label" :value="opt.value"></el-option>
                      </el-select>
                      <el-select
                        v-else-if="sub.type === 'select'"
                        v-model="row[sub.prop]"
                        size="small"
                        filterable
                        clearable
                        style="width:100%"
                        placeholder="请选择"
                      >
                        <el-option v-for="opt in optionsOf(sub)" :key="opt.value" :label="opt.label" :value="opt.value"></el-option>
                      </el-select>
                      <el-select
                        v-else-if="sub.type === 'datasource'"
                        v-model="row[sub.prop]"
                        size="small"
                        filterable
                        remote
                        allow-create
                        clearable
                        :remote-method="kw => loadDatasource(rowSubKey(item.prop, rIdx, sub.prop), kw, sub, row)"
                        :loading="dsLoading[rowSubKey(item.prop, rIdx, sub.prop)]"
                        style="width:100%"
                        @focus="loadDatasource(rowSubKey(item.prop, rIdx, sub.prop), '', sub, row)"
                      >
                        <el-option v-for="opt in dsOptions[rowSubKey(item.prop, rIdx, sub.prop)] || []" :key="String(opt.value)" :label="opt.label" :value="opt.value"></el-option>
                      </el-select>
                      <el-input
                        v-else
                        v-model="row[sub.prop]"
                        size="small"
                        :disabled="sub.fillable === false"
                        :placeholder="sub.hint || ('请输入' + sub.label)"
                        :maxlength="sub.maxLen || 128"
                      />
                    </el-form-item>
                  </el-col>
                </el-row>
              </div>
              <div v-if="!(values[item.prop] && values[item.prop].length)" class="df-array-empty">暂无明细，点击「添加一行」或让 AI 助手按明细描述自动填入</div>
            </div>

            <!-- 兜底文本 -->
            <el-input
              v-else
              v-model="values[item.prop]"
              :placeholder="item.hint || ('请输入' + item.label)"
              clearable
            />

            <div v-if="item.hint && item.type !== 'attachment' && item.type !== 'array' && item.fillable !== false" class="df-hint">{{ item.hint }}</div>
          </el-form-item>
        </el-col>
      </template>
    </el-row>
  </el-form>
</template>

<script>
import { getToken } from '@/utils/auth'
import { assistantDatasource, assistantOcr } from '@/api/tms/assistant'

const HIGHLIGHT_MS = 2000
const HIGHLIGHT_CLASS = 'assistant-filled'

function isBlank(val) {
  if (val === undefined || val === null || val === '') return true
  if (Array.isArray(val)) {
    if (!val.length) return true
    return val.every(r => {
      if (!r || typeof r !== 'object') return isBlank(r)
      return Object.keys(r).every(k => isBlank(r[k]) || k === 'packageType' || k === 'unit')
    })
  }
  return false
}

export default {
  name: 'DynamicForm',
  props: {
    fields: { type: Array, default: () => [] },
    value: { type: Object, default: () => ({}) },
    readonly: { type: Boolean, default: false },
    labelWidth: { type: String, default: '112px' },
    autoRegister: { type: Boolean, default: false },
    formKey: { type: String, default: '' },
    formTitle: { type: String, default: '' },
    routePath: { type: String, default: '' }
  },
  data() {
    return {
      values: {},
      dsOptions: {},
      dsLoading: {},
      dsRequestSeq: {},
      dictData: {},
      attachLoading: {},
      attachOcrLoading: {}
    }
  },
  watch: {
    value: {
      immediate: true,
      deep: true,
      handler(val) {
        this.values = this.buildInitial(val)
        this.applyDefaults()
        this.preloadAll()
      }
    },
    fields: {
      immediate: true,
      handler() {
        this.applyDefaults()
        this.preloadAll()
        if (this.autoRegister && this.formKey) this.registerWithAssistant()
      }
    }
  },
  mounted() {
    if (this.autoRegister && this.formKey) this.registerWithAssistant()
  },
  beforeDestroy() {
    if (this.autoRegister && this.formKey) {
      const { unregisterForm } = require('@/utils/assistantRegistry')
      unregisterForm(this.formKey)
    }
  },
  methods: {
    scalarTag(item) {
      if (item.type === 'textarea') return 'el-input'
      if (item.type === 'number') return 'el-input-number'
      return 'el-input'
    },
    scalarAttrs(item) {
      if (item.type === 'textarea') return { type: 'textarea', rows: 2 }
      if (item.type === 'number') return { controlsPosition: 'right', style: 'width:100%' }
      return {}
    },
    isFieldRequired(item) {
      return item.required === true || item.required === 'true'
    },
    buildInitial(val) {
      const base = {}
      ;(this.fields || []).forEach(item => {
        if (item.type === 'array') base[item.prop] = []
        else base[item.prop] = undefined
      })
      Object.assign(base, JSON.parse(JSON.stringify(val || {})))
      return base
    },
    applyDefaults() {
      if (!this.fields || !this.values) return
      this.fields.forEach(item => {
        if (isBlank(this.values[item.prop]) && item.defaultValue !== undefined && item.defaultValue !== null) {
          this.$set(this.values, item.prop, item.type === 'array' ? [] : item.defaultValue)
        }
      })
    },
    preloadAll() {
      ;(this.fields || []).forEach(item => {
        if (item.type === 'dict' && item.dictType) this.loadDict(item.dictType)
        if (item.type === 'datasource') this.loadDatasource(item, '')
      })
    },
    loadDict(dictType) {
      if (this.dictData[dictType]) return
      this.getDicts(dictType).then(resp => {
        this.$set(this.dictData, dictType, resp.data || [])
      }).catch(() => {})
    },
    dictOptions(item) {
      const list = (item.dictType && this.dictData[item.dictType]) || []
      if (list.length) return list.map(d => ({ label: d.dictLabel || d.label, value: d.dictValue !== undefined ? d.dictValue : d.value }))
      return this.optionsOf(item)
    },
    optionsOf(item) {
      const arr = item.enum || item.options || []
      if (!Array.isArray(arr)) return []
      return arr.map(v => {
        if (v && typeof v === 'object') return { label: v.label || v.value, value: v.value !== undefined ? v.value : v.label }
        // 常见的 "0"/"1" 状态枚举友好展示
        if (String(v) === '0') return { label: '正常/启用', value: v }
        if (String(v) === '1' && (item.prop === 'status')) return { label: '停用', value: v }
        return { label: String(v), value: v }
      })
    },
    rulesFor(item) {
      if (item.fillable === false || this.readonly) return []
      const rules = []
      if (this.isFieldRequired(item) && item.type !== 'array') {
        rules.push({ required: true, message: item.label + '不能为空', trigger: item.type === 'select' || item.type === 'datasource' || item.type === 'dict' || item.type === 'date' ? 'change' : 'blur' })
      }
      if (item.type === 'array' && this.isFieldRequired(item)) {
        rules.push({
          validator: (rule, value, callback) => {
            if (!value || !value.length) callback(new Error(item.label + '至少需要一行'))
            else callback()
          },
          trigger: 'change'
        })
      }
      if (item.type === 'phone') {
        rules.push({
          validator: (rule, value, callback) => {
            if (!value || /^1[3-9]\d{9}$/.test(value)) callback()
            else callback(new Error('请输入正确的 11 位手机号'))
          },
          trigger: 'blur'
        })
      }
      if (item.type === 'idcard') {
        rules.push({
          validator: (rule, value, callback) => {
            if (!value || /^[1-9]\d{5}(18|19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]$/.test(value)) callback()
            else callback(new Error('请输入正确的 18 位身份证号'))
          },
          trigger: 'blur'
        })
      }
      return rules
    },
    dsPlaceholder(item) {
      if (item.parent) {
        const pv = this.resolveParentValue(item.parent)
        if (!pv) return '请先选择上级后搜索（也可直接输入）'
      }
      return item.hint || ('搜索并选择' + item.label)
    },
    rowSubKey(arrayProp, rowIndex, subProp) {
      return arrayProp + '.' + rowIndex + '.' + subProp
    },
    resolveParentValue(parentExpr) {
      if (!parentExpr) return undefined
      // 支持 "city" 或 "row.xxx" 形式
      const key = String(parentExpr)
      return this.values[key]
    },
    loadDatasource(target, keyword, explicitField, rowScope) {
      const field = explicitField || target
      const key = explicitField ? target : target.prop
      const parentVal = field.parent ? (rowScope ? rowScope[field.parent] : this.resolveParentValue(field.parent)) : undefined
      const seq = (this.dsRequestSeq[key] || 0) + 1
      this.$set(this.dsRequestSeq, key, seq)
      this.$set(this.dsLoading, key, true)
      return assistantDatasource({
        provider: field.provider,
        keyword: keyword || '',
        parentValue: parentVal || undefined,
        limit: 50
      }).then(res => {
        if (this.dsRequestSeq[key] !== seq) return
        const opts = (res.data && res.data.options) || []
        this.$set(this.dsOptions, key, opts)
      }).catch(err => {
        const code = err && (err.code || err.bizCode)
        if (code === 403) this.$message.warning('当前账号无该数据源查看权限（' + field.provider + '），可直接输入或联系管理员授权')
        this.$set(this.dsOptions, key, [])
      }).finally(() => {
        this.$set(this.dsLoading, key, false)
      })
    },
    onDatasourceChange(item, val) {
      // 清空下级联动值（省市切换时避免残留旧区县）
      ;(this.fields || []).forEach(other => {
        if (other.type === 'datasource' && other.parent === item.prop) {
          this.$set(this.values, other.prop, undefined)
          this.onDatasourceChange(other, undefined)
        }
      })
      this.$emit('field-change', item.prop, val)
    },
    addRow(item) {
      if (!Array.isArray(this.values[item.prop])) this.$set(this.values, item.prop, [])
      const row = {}
      ;(item.items || []).forEach(sub => {
        row[sub.prop] = sub.defaultValue !== undefined ? sub.defaultValue : undefined
      })
      this.values[item.prop].push(row)
    },
    removeRow(item, index) {
      if (this.values[item.prop]) this.values[item.prop].splice(index, 1)
    },
    fullUrl(url) {
      if (!url) return ''
      if (url.indexOf('http') === 0 || url.indexOf('data:') === 0) return url
      return process.env.VUE_APP_BASE_API + url
    },
    isImageUrl(url) {
      return /\.(jpe?g|png|gif|bmp|webp)(\?.*)?$/i.test(String(url || ''))
    },
    uploadAttachment(req, item) {
      const file = req.file
      if (file.size > 8 * 1024 * 1024) {
        this.$message.warning('附件不能超过 8MB')
        return
      }
      const fd = new FormData()
      fd.append('file', file)
      this.$set(this.attachLoading, item.prop, true)
      fetch(process.env.VUE_APP_BASE_API + '/common/upload', {
        method: 'POST',
        headers: { Authorization: 'Bearer ' + getToken() },
        body: fd
      }).then(r => r.json()).then(body => {
        this.$set(this.attachLoading, item.prop, false)
        if (body && body.code === 200) {
          const url = body.url || body.fileName
          this.$set(this.values, item.prop, url)
          this.$message.success('附件已上传')
          if (item.extractTo) this.ocrFromAttachment(item)
        } else {
          this.$message.error((body && body.msg) || '附件上传失败')
        }
      }).catch(() => {
        this.$set(this.attachLoading, item.prop, false)
        this.$message.error('附件上传失败，请检查网络')
      })
    },
    ocrFromAttachment(item) {
      const url = this.values[item.prop]
      if (!url) return
      this.$set(this.attachOcrLoading, item.prop, true)
      fetch(this.fullUrl(url))
        .then(r => {
          if (!r.ok) throw new Error('附件读取失败')
          return r.blob()
        })
        .then(blob => {
          const fd = new FormData()
          fd.append('file', blob, 'attachment.jpg')
          return assistantOcr(fd, this.formKey || undefined, undefined, item.prop)
        })
        .then(res => {
          const data = (res && res.data) || {}
          const fields = data.fields || {}
          const count = Object.keys(fields).filter(k => fields[k] !== undefined && fields[k] !== null && fields[k] !== '').length
          if (count > 0) {
            const outcome = this.setValues(fields)
            const applied = (outcome.applied || []).length
            if (applied > 0) this.highlight(outcome.applied)
            this.$message.success('附件识别完成，已回填 ' + applied + ' 个空白字段（目标提取字段：' + item.extractTo + '）')
          } else {
            this.$message.info('附件文字未提取到目标字段「' + item.extractTo + '」，可手工补充或换更清晰的照片')
          }
        })
        .catch(() => {
          this.$message.info('附件 OCR 识别暂不可用，已保留附件地址，可手工填写目标字段「' + item.extractTo + '」')
        })
        .finally(() => {
          this.$set(this.attachOcrLoading, item.prop, false)
        })
    },
    // ---------- 对外协议（与 assistantFillMixin 完全一致） ----------
    getValues() {
      return JSON.parse(JSON.stringify(this.values || {}))
    },
    setValues(values) {
      const applied = []
      const skipped = []
      const source = values || {}
      ;(this.fields || []).forEach(item => {
        if (!Object.prototype.hasOwnProperty.call(source, item.prop)) return
        const incoming = source[item.prop]
        if (isBlank(incoming)) return
        if (item.fillable === false) {
          skipped.push({ prop: item.prop, label: item.label })
          return
        }
        if (!isBlank(this.values[item.prop])) {
          skipped.push({ prop: item.prop, label: item.label })
          return
        }
        this.$set(this.values, item.prop, JSON.parse(JSON.stringify(incoming)))
        applied.push({ prop: item.prop, label: item.label })
      })
      this.$emit('input', this.getValues())
      return { applied, skipped }
    },
    setRevision(changes) {
      const applied = []
      ;(changes || []).forEach(change => {
        if (!change || !change.prop) return
        const item = (this.fields || []).find(f => f.prop === change.prop)
        if (!item || item.fillable === false) return
        if (change.kind === 'row') {
          const rows = this.values[change.prop]
          const row = Array.isArray(rows) ? rows[change.rowIndex] : null
          if (!row || !change.key) return
          const sub = (item.items || []).find(s => s.prop === change.key)
          if (sub && sub.fillable === false) return
          this.$set(row, change.key, change.value)
          applied.push({ prop: change.prop, label: item.label })
        } else {
          this.$set(this.values, change.prop, change.value)
          applied.push({ prop: change.prop, label: item.label })
        }
      })
      this.$emit('input', this.getValues())
      return { applied }
    },
    highlight(items) {
      const labels = (items || []).map(it => (it.label || '').replace(/[:：*\s]/g, '')).filter(Boolean)
      if (!labels.length) return
      this.$nextTick(() => {
        const root = this.$el && this.$el.ownerDocument ? this.$el.ownerDocument : document
        Array.prototype.forEach.call(root.querySelectorAll('.dynamic-form .el-form-item'), node => {
          const label = node.querySelector('.el-form-item__label')
          if (label && labels.indexOf((label.textContent || '').replace(/[:：*\s]/g, '')) >= 0) {
            node.classList.add(HIGHLIGHT_CLASS)
            setTimeout(() => node.classList.remove(HIGHLIGHT_CLASS), HIGHLIGHT_MS)
          }
        })
      })
    },
    validate(cb) {
      const done = (valid, invalid) => {
        if (!valid) { if (cb) cb(false, invalid); return }
        // 额外校验明细行子字段必填与手机号格式
        for (const item of (this.fields || [])) {
          if (item.type !== 'array' || !Array.isArray(this.values[item.prop])) continue
          for (let i = 0; i < this.values[item.prop].length; i++) {
            const row = this.values[item.prop][i]
            for (const sub of (item.items || [])) {
              if (this.isFieldRequired(sub) && isBlank(row[sub.prop])) {
                this.$message.warning(item.label + ' 第 ' + (i + 1) + ' 行「' + sub.label + '」不能为空')
                if (cb) cb(false, {})
                return
              }
              if (sub.type === 'phone' && !isBlank(row[sub.prop]) && !/^1[3-9]\d{9}$/.test(row[sub.prop])) {
                this.$message.warning(item.label + ' 第 ' + (i + 1) + ' 行「' + sub.label + '」手机号格式不正确')
                if (cb) cb(false, {})
                return
              }
            }
          }
        }
        if (cb) cb(true)
      }
      if (this.$refs.form) this.$refs.form.validate(done)
      else done(true)
    },
    resetFields() {
      this.values = this.buildInitial({})
      this.applyDefaults()
      if (this.$refs.form) this.$refs.form.clearValidate()
    },
    registerWithAssistant() {
      const { registerForm } = require('@/utils/assistantRegistry')
      registerForm({
        formKey: this.formKey,
        title: this.formTitle || this.formKey,
        routePath: (this.routePath || '').split('?')[0],
        fields: (this.fields || []).map(f => ({ prop: f.prop, label: f.label })),
        isOpen: () => true,
        open: () => {},
        getValues: () => this.getValues(),
        setValues: v => this.setValues(v),
        setRevision: c => this.setRevision(c),
        highlight: items => this.highlight(items)
      })
    }
  }
}
</script>

<style scoped>
.df-hint {
  font-size: 11px;
  color: #909399;
  line-height: 1.4;
  margin-top: 3px;
}
.df-readonly-wrap {
  display: flex;
  align-items: center;
  gap: 6px;
}
.df-lock-icon { color: #909399; }
.df-array {
  width: 100%;
  border: 1px dashed #dcdfe6;
  border-radius: 6px;
  padding: 10px 12px;
  background: #fafbfc;
}
.df-array-toolbar { margin-bottom: 8px; }
.df-array-card {
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 8px 10px 0;
  margin-bottom: 10px;
}
.df-array-card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 12px;
  font-weight: 600;
  color: #606266;
  border-bottom: 1px solid #f2f6fc;
  margin-bottom: 8px;
  padding-bottom: 4px;
}
.df-sub-item >>> .el-form-item__label {
  padding-bottom: 2px !important;
  line-height: 1.3;
  font-size: 12px;
}
.df-array-empty {
  color: #909399;
  font-size: 12px;
  padding: 8px 0;
  text-align: center;
}
.df-attach-preview {
  display: flex;
  align-items: center;
  margin-top: 8px;
}
</style>
