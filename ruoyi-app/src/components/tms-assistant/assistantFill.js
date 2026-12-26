/**
 * AI 填报助手 —— 表单页面接入 mixin（uni-app / Vue2）
 *
 * 用法：
 *   import { assistantFillMixin } from '@/components/tms-assistant/assistantFill'
 *   export default {
 *     mixins: [ assistantFillMixin({
 *       labels: { driverName: '司机姓名', phone: '手机号码', ... },
 *       normalize: (prop, value) => value   // 可选：数字型输入框转字符串等
 *     }) ],
 *     methods: {
 *       onAssistantApply(values) { this.assistantApply(values) },
 *       assistantAfterApply(props) { this.syncLicenseIndex() }   // 可选：picker 索引同步
 *     }
 *   }
 *
 * 约定：页面表单对象必须是 this.form，字段中文名放 labels。
 * 红线：本 mixin 只负责「只填空 + 高亮」，不发任何保存请求、不触发提交。
 */

const HIGHLIGHT_MS = 2000

function isBlank(value) {
  if (value === undefined || value === null) return true
  if (typeof value === 'string') return value.trim() === ''
  if (Array.isArray(value)) return value.length === 0
  return false
}

export function assistantFillMixin(options) {
  const cfg = options || {}
  const labels = cfg.labels || {}
  const normalize = typeof cfg.normalize === 'function' ? cfg.normalize : (prop, value) => value
  const highlightMs = cfg.highlightMs || HIGHLIGHT_MS

  return {
    data() {
      return {
        // prop -> true：该字段正在高亮描边
        assistantHl: {},
        // 最近一次 AI 回填写进去的字段
        assistantApplied: []
      }
    },
    beforeDestroy() {
      const timers = this.assistantHlTimers || {}
      Object.keys(timers).forEach(prop => clearTimeout(timers[prop]))
    },
    methods: {
      assistantLabels() {
        return labels
      },
      /** 收集表单当前值，作为「只填空」的判断依据（同时发给助手做跳过判定） */
      assistantCurrentValues() {
        const form = this.form || {}
        const out = {}
        Object.keys(labels).forEach(prop => {
          const value = form[prop]
          if (!isBlank(value)) out[prop] = value
        })
        return out
      },
      /**
       * 只写入空字段：已有值一律不覆盖
       * @returns {Array} 实际写入的字段 prop
       */
      assistantApply(values) {
        const source = values || {}
        const applied = []
        Object.keys(source).forEach(prop => {
          const form = this.form
          if (!form || !Object.prototype.hasOwnProperty.call(form, prop)) return
          if (!isBlank(form[prop])) return
          const value = normalize(prop, source[prop])
          this.$set(form, prop, value)
          applied.push(prop)
        })
        if (applied.length) {
          this.assistantApplied = applied
          this.assistantHighlight(applied)
          if (typeof this.assistantAfterApply === 'function') {
            this.assistantAfterApply(applied)
          }
        }
        return applied
      },
      /** 回填字段高亮描边约 2 秒（uni-app 用 :class 切换，模板里绑 assistantHl[prop]） */
      assistantHighlight(props) {
        const next = Object.assign({}, this.assistantHl)
        props.forEach(prop => {
          next[prop] = true
        })
        this.assistantHl = next
        if (!this.assistantHlTimers) this.assistantHlTimers = {}
        props.forEach(prop => {
          if (this.assistantHlTimers[prop]) clearTimeout(this.assistantHlTimers[prop])
          this.assistantHlTimers[prop] = setTimeout(() => {
            const cur = Object.assign({}, this.assistantHl)
            delete cur[prop]
            this.assistantHl = cur
            delete this.assistantHlTimers[prop]
          }, highlightMs)
        })
      }
    }
  }
}

export default assistantFillMixin
