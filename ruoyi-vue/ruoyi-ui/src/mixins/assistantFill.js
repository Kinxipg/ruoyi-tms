/**
 * AI 填报助手 —— 表单页面接入 mixin
 *
 * 用法（在页面下方新增表单的 index.vue 中）：
 *
 *   import { assistantFormMixin } from '@/mixins/assistantFill'
 *   export default {
 *     mixins: [
 *       assistantFormMixin({
 *         formKey: 'driver',
 *         title: '司机信息',
 *         routePath: '/tms/driver',
 *         fields: [
 *           { prop: 'driverName', label: '司机姓名' },
 *           ...
 *         ],
 *         isOpen(vm) { return vm.open === true },
 *         open(vm) { vm.handleAdd() }
 *       })
 *     ]
 *   }
 *
 * 约定：页面表单对象必须是 this.form，弹窗开关是 this.open（若不同，用 isOpen/open 覆盖）。
 * 该 mixin 只负责“登记 + 写值 + 高亮”，不发起任何请求、不触发提交（红线：永不代提交）。
 */
import { registerForm, unregisterForm } from '@/utils/assistantRegistry'

const HIGHLIGHT_MS = 2000
const HIGHLIGHT_CLASS = 'assistant-filled'

function labelText(node) {
  return (node.textContent || '').replace(/[:：*\s]/g, '')
}

/**
 * 「空」的统一判断：null/undefined/空串，以及"全是空值的明细行数组"。
 * 订单页新建时 form.orderDetailList 里始终有一条空白行，若不这样判定，
 * 助手永远认为明细"已经有值"而整块跳过（FR5 只填空，不是"只填不存在的键"）。
 * 页面可用字段级 blankRow(row) 判定「这行算不算空」（例如订单行有 吨桶/1/吨 的默认值）。
 */
function isBlank(value, item) {
  if (value === undefined || value === null || value === '') {
    return true
  }
  if (Array.isArray(value)) {
    return value.every(row => {
      if (!row || typeof row !== 'object') {
        return isBlank(row)
      }
      if (item && typeof item.blankRow === 'function' && item.blankRow(row)) {
        return true
      }
      return Object.keys(row).every(key => isBlank(row[key]))
    })
  }
  return false
}

export function assistantFormMixin(config) {
  const cfg = config || {}
  const fields = cfg.fields || []

  return {
    mounted() {
      registerForm({
        formKey: cfg.formKey,
        title: cfg.title,
        routePath: cfg.routePath,
        fields: fields,
        isOpen: () => (cfg.isOpen ? cfg.isOpen(this) : this.open === true),
        open: () => (cfg.open ? cfg.open(this) : this.handleAdd && this.handleAdd()),
        getValues: () => this.assistantCurrentValues(),
        setValues: values => this.assistantSetValues(values),
        setRevision: changes => this.assistantApplyRevision(changes),
        highlight: props => this.assistantHighlight(props),
        keepValues: cfg.keepValues !== false
      })
    },
    beforeDestroy() {
      unregisterForm(cfg.formKey)
    },
    methods: {
      /**
       * 字段值容器：默认是 this.form。
       * 页面可覆写（例如订单页的发货/收货地址输入框绑在 this 上而不是 this.form 上）。
       */
      assistantFieldTarget() {
        return this.form || {}
      },
      /** 收集表单当前值，作为“不覆盖已有值”的判断依据 */
      assistantCurrentValues() {
        const form = this.form || {}
        const result = {}
        fields.forEach(item => {
          const value = (this.assistantFieldTarget(item) || form)[item.prop]
          if (!isBlank(value, item)) {
            result[item.prop] = value
          }
        })
        return result
      },
      /**
       * 只写空字段：已有值一律不覆盖（红线 2：只填空）
       * @returns {{applied: Array, skipped: Array}}
       */
      assistantSetValues(values) {
        const applied = []
        const skipped = []
        const source = values || {}
        fields.forEach(item => {
          if (!Object.prototype.hasOwnProperty.call(source, item.prop)) {
            return
          }
          const incoming = source[item.prop]
          if (isBlank(incoming)) {
            return
          }
          const container = this.assistantFieldTarget(item) || this.form
          const current = container ? container[item.prop] : undefined
          if (!isBlank(current, item)) {
            skipped.push(item)
            return
          }
          this.$set(container, item.prop, incoming)
          applied.push(item)
        })
        return { applied, skipped }
      },
      /**
       * FR12：回填后修正——用户亲口说「手机号改成 X」，目标格强制覆盖（不再走"只填空"）。
       * change 形状由后端 revision.applied 给出：
       *   { kind:'field', prop, value } / { kind:'row', prop, rowIndex, key, value }
       */
      assistantApplyRevision(changes) {
        const applied = []
        const list = changes || []
        list.forEach(change => {
          if (!change || !change.prop) {
            return
          }
          const item = fields.find(field => field.prop === change.prop)
          if (!item) {
            return
          }
          const container = this.assistantFieldTarget(item) || this.form
          if (!container) {
            return
          }
          if (change.kind === 'row') {
            const rows = container[change.prop]
            const row = Array.isArray(rows) ? rows[change.rowIndex] : null
            if (!row || !change.key) {
              return
            }
            this.$set(row, change.key, change.value)
            applied.push(item)
            return
          }
          this.$set(container, change.prop, change.value)
          applied.push(item)
        })
        return { applied }
      },
      /** 回填高亮约 2 秒：按 form-item 的 label 文本定位，无需改动模板 */
      assistantHighlight(props) {
        const wanted = (props || []).map(item => ({
          prop: item.prop,
          label: (item.label || '').replace(/[:：*\s]/g, '')
        }))
        if (!wanted.length) {
          return
        }
        this.$nextTick(() => {
          // 弹窗常带 append-to-body，真实 DOM 在 body 下而非 this.$el 内，因此以 document 为根
          const root = this.$el && this.$el.ownerDocument ? this.$el.ownerDocument : document
          if (!root || !root.querySelectorAll) {
            return
          }
          const items = root.querySelectorAll('.el-form-item')
          wanted.forEach(target => {
            Array.prototype.forEach.call(items, item => {
              const label = item.querySelector('.el-form-item__label')
              if (!label || labelText(label) !== target.label) {
                return
              }
              item.classList.add(HIGHLIGHT_CLASS)
              setTimeout(() => item.classList.remove(HIGHLIGHT_CLASS), HIGHLIGHT_MS)
            })
          })
        })
      }
    }
  }
}

export default assistantFormMixin
