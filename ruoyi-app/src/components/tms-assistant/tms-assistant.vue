<template>
  <view class="tms-assistant">
    <!-- 悬浮按钮 -->
    <view v-if="!visible" class="fab" @click="open">
      <text class="fab-icon">✨</text>
      <text class="fab-text">AI 帮我填</text>
    </view>

    <!-- 底部弹层 -->
    <view v-if="visible" class="mask" @click="close"></view>
    <view v-if="visible" class="sheet" @click.stop>
      <view class="sheet-head">
        <text class="sheet-title">AI 填报助手{{ formTitle ? ' · ' + formTitle : '' }}</text>
        <text class="sheet-close" @click="close">✕</text>
      </view>

      <scroll-view scroll-y class="sheet-body">
        <textarea class="ta" v-model="text" :placeholder="actualPlaceholder" placeholder-class="ta-ph"
          :maxlength="maxlength" :disabled="loading" />

        <view class="hint-row">
          <text class="hint">一句话描述即可，例如：司机张伟，手机13800138000，准驾A2</text>
        </view>

        <button class="btn-fill" :loading="loading" :disabled="loading" @click="submit">
          {{ loading ? '识别中…' : '智能识别并回填' }}
        </button>

        <view class="note-row">
          <text class="note">只填空白字段，已有内容不会被覆盖；助手不会自动保存表单</text>
        </view>

        <!-- 降级 / 失败提示：手工录入照常可用 -->
        <view v-if="degraded" class="banner banner-warn">
          <text class="banner-text">助手暂不可用，请手工录入</text>
        </view>
        <view v-else-if="failMsg" class="banner banner-warn">
          <text class="banner-text">{{ failMsg }}</text>
        </view>

        <!-- 结果区 -->
        <view v-if="summary" class="result">
          <view class="stats">
            <view class="stat stat-ok">
              <text class="stat-num">{{ summary.filledCount }}</text>
              <text class="stat-label">已回填</text>
            </view>
            <view class="stat">
              <text class="stat-num">{{ summary.skippedCount }}</text>
              <text class="stat-label">跳过（已有值）</text>
            </view>
            <view class="stat">
              <text class="stat-num">{{ summary.rejectedCount }}</text>
              <text class="stat-label">驳回</text>
            </view>
            <view class="stat">
              <text class="stat-num">{{ summary.missingCount }}</text>
              <text class="stat-label">缺少必填</text>
            </view>
            <view class="stat">
              <text class="stat-num">{{ summary.lowCount }}</text>
              <text class="stat-label">低置信度</text>
            </view>
          </view>

          <view v-if="summary.message" class="msg">
            <text class="msg-text">{{ summary.message }}</text>
          </view>

          <view v-if="summary.filledLabels.length" class="block">
            <text class="block-title">已回填字段</text>
            <view class="tags">
              <text v-for="(item, i) in summary.filledLabels" :key="'f' + i" class="tag tag-ok">{{ item }}</text>
            </view>
          </view>

          <view v-if="summary.skipped.length" class="block">
            <text class="block-title">跳过（表单已有值）</text>
            <view v-for="(item, i) in summary.skipped" :key="'s' + i" class="line">
              <text class="line-label">{{ item.label }}</text>
              <text class="line-reason">{{ item.reason || '表单已有值，未覆盖' }}</text>
            </view>
          </view>

          <view v-if="summary.rejected.length" class="block">
            <text class="block-title">驳回（校验不通过）</text>
            <view v-for="(item, i) in summary.rejected" :key="'r' + i" class="line">
              <text class="line-label">{{ item.label }}</text>
              <text class="line-reason">{{ item.reason || '取值不合法' }}</text>
            </view>
          </view>

          <view v-if="summary.missing.length" class="block">
            <text class="block-title">缺少必填（请手工补充）</text>
            <view class="tags">
              <text v-for="(item, i) in summary.missing" :key="'m' + i" class="tag tag-miss">{{ item.label }}</text>
            </view>
          </view>

          <view v-if="summary.low.length" class="block">
            <text class="block-title">低置信度（请核对）</text>
            <view v-for="(item, i) in summary.low" :key="'l' + i" class="line">
              <text class="line-label">{{ item.label }}</text>
              <text class="line-reason">{{ item.reason || '置信度偏低，请人工确认' }}</text>
            </view>
          </view>

          <view v-if="summary.unmapped.length" class="block">
            <text class="block-title">本页无对应字段</text>
            <view class="tags">
              <text v-for="(item, i) in summary.unmapped" :key="'u' + i" class="tag">{{ item }}</text>
            </view>
          </view>

          <view v-if="summary.engine" class="meta">
            <text class="meta-text">识别引擎 {{ summary.engine }} · 耗时 {{ summary.elapsedMs }}ms</text>
          </view>
        </view>

        <view class="gap"></view>
      </scroll-view>

      <view class="sheet-foot">
        <button class="btn-ghost" :disabled="loading" @click="clear">清空</button>
        <button class="btn-ghost" @click="close">关闭</button>
      </view>
    </view>
  </view>
</template>

<script>
import { assistantFill } from '@/api/tmsAssistant'

const DEFAULT_PLACEHOLDER = '例如：司机张伟，手机13800138000，身份证330203199003071232，准驾A2'

function isBlank(value) {
  if (value === undefined || value === null) return true
  if (typeof value === 'string') return value.trim() === ''
  if (Array.isArray(value)) return value.length === 0
  return false
}

function uuid() {
  const s = []
  const hex = '0123456789abcdef'
  for (let i = 0; i < 36; i++) {
    if (i === 8 || i === 13 || i === 18 || i === 23) {
      s.push('-')
    } else if (i === 14) {
      s.push('4')
    } else if (i === 19) {
      s.push(hex[(Math.random() * 4 | 0) + 8])
    } else {
      s.push(hex[Math.random() * 16 | 0])
    }
  }
  return s.join('')
}

export default {
  name: 'TmsAssistant',
  props: {
    // 表单标识：driver / vehicle
    formKey: {
      type: String,
      required: true
    },
    // 表单中文名，用于抬头展示
    formTitle: {
      type: String,
      default: ''
    },
    // 页面当前表单对象（用于「只填空」判断与 currentValues 上报）
    form: {
      type: Object,
      default: () => ({})
    },
    // 字段中文名映射：{ prop: '中文标签' }
    labels: {
      type: Object,
      default: () => ({})
    },
    // 输入框示例文案
    placeholder: {
      type: String,
      default: ''
    },
    maxlength: {
      type: Number,
      default: 500
    }
  },
  data() {
    return {
      visible: false,
      loading: false,
      text: '',
      degraded: false,
      failMsg: '',
      summary: null,
      requestId: '',
      requestText: ''
    }
  },
  computed: {
    actualPlaceholder() {
      return this.placeholder || DEFAULT_PLACEHOLDER
    }
  },
  methods: {
    open() {
      this.visible = true
    },
    close() {
      this.visible = false
    },
    clear() {
      this.text = ''
      this.summary = null
      this.degraded = false
      this.failMsg = ''
      this.requestId = ''
      this.requestText = ''
    },
    labelOf(prop) {
      const labels = this.labels || {}
      return labels[prop] || prop
    },
    hasField(prop) {
      const form = this.form || {}
      if (Object.prototype.hasOwnProperty.call(form, prop)) return true
      return Object.prototype.hasOwnProperty.call(this.labels || {}, prop)
    },
    currentValues() {
      const form = this.form || {}
      const out = {}
      Object.keys(this.labels || {}).forEach(prop => {
        const value = form[prop]
        if (!isBlank(value)) out[prop] = value
      })
      return out
    },
    // 同一段文字重试复用同一 requestId（后端幂等），改过文字才换新的
    ensureRequestId() {
      if (!this.requestId || this.requestText !== this.text) {
        this.requestId = uuid()
        this.requestText = this.text
      }
      return this.requestId
    },
    submit() {
      if (this.loading) return
      const text = (this.text || '').trim()
      if (!text) {
        uni.showToast({ title: '请先描述要填写的内容', icon: 'none' })
        return
      }
      const requestId = this.ensureRequestId()
      this.loading = true
      this.failMsg = ''
      assistantFill({
        formKey: this.formKey,
        text: text,
        currentValues: this.currentValues(),
        requestId: requestId
      }).then(data => {
        this.loading = false
        this.handleResult(data)
      }).catch(err => {
        this.loading = false
        this.handleError(err)
      })
    },
    handleResult(data) {
      if (!data) {
        this.handleError({ code: -1 })
        return
      }
      const fields = data.fields || {}
      const values = {}
      const localSkipped = []
      const unmapped = []
      Object.keys(fields).forEach(prop => {
        const label = this.labelOf(prop)
        if (!this.hasField(prop)) {
          unmapped.push(label)
          return
        }
        const current = this.form ? this.form[prop] : undefined
        if (isBlank(current)) {
          values[prop] = fields[prop]
        } else {
          localSkipped.push({ label: label, reason: '表单已有值，未覆盖' })
        }
      })

      const applied = Object.keys(values)
      if (applied.length) {
        // 只回调，不写库、不提交：由页面把值写进 form
        this.$emit('apply', values)
      }

      const serverSkipped = (data.skipped || []).map(item => ({
        label: item.label || this.labelOf(item.field),
        reason: item.reason || '表单已有值，未覆盖'
      }))
      const skipped = serverSkipped.concat(localSkipped)
      const rejected = data.rejected || []
      const missing = data.missing || []
      const low = data.lowConfidence || []

      this.degraded = data.degraded === true
      this.summary = {
        filledCount: applied.length,
        filledLabels: applied.map(prop => this.labelOf(prop)),
        skippedCount: skipped.length,
        skipped: skipped,
        rejectedCount: rejected.length,
        rejected: rejected,
        missingCount: missing.length,
        missing: missing,
        lowCount: low.length,
        low: low,
        unmapped: unmapped,
        engine: data.engine || '',
        elapsedMs: data.elapsedMs || 0,
        message: this.degraded ? (data.message || '助手暂不可用，请手工录入') : (data.message || '')
      }

      if (applied.length) {
        uni.showToast({ title: '已回填 ' + applied.length + ' 项', icon: 'none' })
      } else if (this.degraded) {
        uni.showToast({ title: '助手暂不可用，请手工录入', icon: 'none' })
      }
    },
    // 限流 / 网络异常：只提示，不阻塞表单原有手工录入与保存
    handleError(err) {
      const code = err ? err.code : -1
      this.summary = null
      if (code === 429) {
        this.failMsg = '识别过于频繁，请稍后再试'
        uni.showToast({ title: '识别过于频繁，请稍后再试', icon: 'none' })
      } else {
        this.failMsg = '助手暂不可用，请手工录入'
        uni.showToast({ title: '助手暂不可用，请手工录入', icon: 'none' })
      }
    }
  }
}
</script>

<style lang="scss" scoped>
.tms-assistant {
  /* 组件本身不占文档流 */
}

.fab {
  position: fixed;
  right: 26rpx;
  bottom: 190rpx;
  z-index: 90;
  display: flex;
  align-items: center;
  height: 84rpx;
  padding: 0 30rpx;
  border-radius: 44rpx;
  background: linear-gradient(135deg, #2b7de1 0%, #1f5fb4 100%);
  box-shadow: 0 8rpx 24rpx rgba(43, 125, 225, 0.35);
}

.fab-icon {
  font-size: 28rpx;
  margin-right: 8rpx;
}

.fab-text {
  font-size: 27rpx;
  color: #ffffff;
  font-weight: 500;
}

.mask {
  position: fixed;
  left: 0;
  right: 0;
  top: 0;
  bottom: 0;
  z-index: 100;
  background: rgba(0, 0, 0, 0.45);
}

.sheet {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 101;
  max-height: 82vh;
  display: flex;
  flex-direction: column;
  background: #ffffff;
  border-radius: 24rpx 24rpx 0 0;
  box-shadow: 0 -4rpx 20rpx rgba(0, 0, 0, 0.08);
}

.sheet-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 26rpx 28rpx 16rpx;
  border-bottom: 1rpx solid #f0f2f5;
}

.sheet-title {
  font-size: 30rpx;
  color: #303133;
  font-weight: 600;
}

.sheet-close {
  font-size: 30rpx;
  color: #a8b0bb;
  padding: 0 6rpx;
}

.sheet-body {
  flex: 1;
  max-height: 60vh;
  padding: 20rpx 28rpx 0;
  box-sizing: border-box;
}

.ta {
  width: 100%;
  height: 170rpx;
  background: #f5f7fa;
  border-radius: 14rpx;
  padding: 18rpx 20rpx;
  font-size: 27rpx;
  color: #303133;
  line-height: 1.55;
  box-sizing: border-box;
}

.ta-ph {
  color: #b6bcc6;
  font-size: 25rpx;
}

.hint-row {
  padding: 12rpx 4rpx 0;
}

.hint {
  font-size: 22rpx;
  color: #b6bcc6;
}

.btn-fill {
  margin-top: 20rpx;
  height: 84rpx;
  line-height: 84rpx;
  border-radius: 42rpx;
  font-size: 29rpx;
  color: #ffffff;
  background: linear-gradient(135deg, #2b7de1 0%, #1f5fb4 100%);
}

.btn-fill::after {
  border: none;
}

.btn-fill[disabled] {
  opacity: 0.7;
}

.note-row {
  padding: 12rpx 4rpx 0;
}

.note {
  font-size: 22rpx;
  color: #b6bcc6;
}

.banner {
  margin-top: 18rpx;
  padding: 18rpx 22rpx;
  border-radius: 12rpx;
}

.banner-warn {
  background: #fff5e6;
}

.banner-text {
  font-size: 25rpx;
  color: #b96b00;
}

.result {
  margin-top: 22rpx;
}

.stats {
  display: flex;
  flex-wrap: wrap;
}

.stat {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  width: 20%;
  padding: 10rpx 0;
}

.stat-num {
  font-size: 32rpx;
  color: #303133;
  font-weight: 600;
}

.stat-ok .stat-num {
  color: #2b7de1;
}

.stat-label {
  margin-top: 4rpx;
  font-size: 20rpx;
  color: #909399;
  text-align: center;
}

.msg {
  margin-top: 12rpx;
  padding: 16rpx 20rpx;
  background: #f5f8fd;
  border-radius: 12rpx;
}

.msg-text {
  font-size: 24rpx;
  color: #5a6a80;
  line-height: 1.5;
}

.block {
  margin-top: 20rpx;
}

.block-title {
  display: block;
  font-size: 24rpx;
  color: #606266;
  margin-bottom: 10rpx;
}

.tags {
  display: flex;
  flex-wrap: wrap;
}

.tag {
  margin: 0 12rpx 12rpx 0;
  padding: 6rpx 16rpx;
  border-radius: 20rpx;
  background: #f2f4f7;
  font-size: 22rpx;
  color: #606266;
}

.tag-ok {
  background: #e8f2fe;
  color: #2b7de1;
}

.tag-miss {
  background: #fdeceb;
  color: #d94a4a;
}

.line {
  display: flex;
  align-items: flex-start;
  padding: 8rpx 0;
  border-bottom: 1rpx solid #f6f7f9;
}

.line-label {
  width: 190rpx;
  font-size: 24rpx;
  color: #606266;
}

.line-reason {
  flex: 1;
  font-size: 22rpx;
  color: #909399;
  line-height: 1.5;
}

.meta {
  margin-top: 18rpx;
}

.meta-text {
  font-size: 20rpx;
  color: #c0c4cc;
}

.gap {
  height: 24rpx;
}

.sheet-foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  padding: 18rpx 28rpx calc(18rpx + constant(safe-area-inset-bottom));
  border-top: 1rpx solid #f0f2f5;
  padding-bottom: calc(18rpx + env(safe-area-inset-bottom));
}

.btn-ghost {
  margin: 0 0 0 18rpx;
  height: 70rpx;
  line-height: 70rpx;
  padding: 0 40rpx;
  border-radius: 35rpx;
  font-size: 26rpx;
  color: #606266;
  background: #f4f6f9;
}

.btn-ghost::after {
  border: none;
}
</style>
