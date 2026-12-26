<template>
  <div class="app-container agent-page">
    <el-row :gutter="16">
      <el-col :span="16" :xs="24">
        <el-card shadow="never">
          <div slot="header" class="card-head">
            <div>
              <i class="el-icon-cpu"></i>
              <b style="margin-left:6px">智能调度 Agent 工作台</b>
              <el-tag size="mini" type="info" style="margin-left:10px">MCP 受控工具调用 · 最小权限 · 降级兜底</el-tag>
            </div>
            <el-button size="mini" type="primary" plain icon="el-icon-monitor" @click="openHarnessWorkbench">打开全屏 AI 工作台（8100）</el-button>
          </div>

          <div class="preset-box">
            <span class="preset-label">快捷任务：</span>
            <el-tag
              v-for="p in presets"
              :key="p.label"
              size="small"
              class="preset-tag"
              :effect="activePreset === p.label ? 'dark' : 'plain'"
              @click="usePreset(p)"
            >{{ p.label }}</el-tag>
          </div>

          <el-form size="small" label-width="90px" class="mt8">
            <el-form-item label="目标表单">
              <el-select v-model="formKey" clearable filterable placeholder="自动判断 / 指定表单（如 order / warehouse）" style="width: 320px">
                <el-option v-for="item in formOptions" :key="item.formKey" :label="item.formTitle || item.formKey" :value="item.formKey" />
              </el-select>
            </el-form-item>
            <el-form-item label="业务描述">
              <el-input
                v-model="text"
                type="textarea"
                :rows="4"
                maxlength="2000"
                show-word-limit
                placeholder="例如：客户华鑫化工要从浙江宁波北仑区明州路1号发 25 吨 32%液碱到江苏苏州工业园区，费用研发承担，帮我看看还缺哪些信息"
                @keyup.enter.native.ctrl.exact="invoke"
              />
            </el-form-item>
            <el-form-item label="执行上限">
              <div class="limit-row">
                <span>最大工具调用轮数</span>
                <el-input-number v-model="maxToolCalls" :min="1" :max="20" size="mini" />
                <span style="margin-left:16px">超时(秒)</span>
                <el-input-number v-model="timeoutSeconds" :min="5" :max="120" size="mini" />
                <el-button type="primary" icon="el-icon-s-promotion" :loading="running" style="margin-left:auto" @click="invoke">运行 Agent</el-button>
              </div>
            </el-form-item>
          </el-form>

          <el-divider v-if="lastResult || running || lastError" content-position="left">执行结果</el-divider>

          <div v-if="running" class="running-box" v-loading="true" element-loading-text="Agent 正在通过白名单工具查询与校验…" style="height:120px"></div>

          <template v-if="!running && lastResult">
            <el-alert
              v-if="lastResult.degraded"
              type="warning"
              :closable="false"
              show-icon
              class="mb8"
              :title="'已降级运行：' + (lastResult.degradeReason || lastResult.degradedReason || '部分模型/工具不可用，已切换规则兜底')"
            />
            <el-alert
              v-if="lastResult.error || lastResult.errorMessage"
              type="error"
              :closable="false"
              show-icon
              class="mb8"
              :title="lastResult.error || lastResult.errorMessage"
            />
            <div class="answer-card">
              <div class="answer-title">Agent 结论与建议</div>
              <div class="answer-body">{{ answerText }}</div>
            </div>
            <div class="metric-row">
              <div class="metric-item"><span>耗时</span><b>{{ lastResult.elapsedMs !== undefined ? lastResult.elapsedMs + ' ms' : '-' }}</b></div>
              <div class="metric-item"><span>工具调用次数</span><b>{{ toolTraces.length }}</b></div>
              <div class="metric-item"><span>Trace ID</span><b class="mono">{{ lastResult.traceId || lastResult.trace_id || '-' }}</b></div>
            </div>

            <div class="sub-block">
              <div class="sub-block-title">工具调用轨迹（白名单内真实执行）</div>
              <el-table v-if="toolTraces.length" :data="toolTraces" size="mini" border>
                <el-table-column type="index" label="#" width="45" align="center" />
                <el-table-column label="工具名" width="170">
                  <template slot-scope="s">{{ s.row.tool || s.row.name || s.row.toolName }}</template>
                </el-table-column>
                <el-table-column label="参数" min-width="200">
                  <template slot-scope="s"><code class="code-inline">{{ shortJson(s.row.args || s.row.input || s.row.arguments) }}</code></template>
                </el-table-column>
                <el-table-column label="结果 / 状态" min-width="240">
                  <template slot-scope="s">
                    <el-tag v-if="s.row.denied || s.row.rejected || s.row.error" type="danger" size="mini" style="margin-right:4px">拒绝/失败</el-tag>
                    <span class="trace-out">{{ shortJson(s.row.result !== undefined ? s.row.result : s.row.output) }}</span>
                  </template>
                </el-table-column>
              </el-table>
              <div v-else class="empty-hint">本次调用未记录逐步工具轨迹（模型可能直接回答，或该版本网关汇总返回）。</div>
            </div>

            <el-collapse class="mt12">
              <el-collapse-item title="查看完整原始返回 JSON（含 token / MCP 策略信息）" name="raw">
                <pre class="raw-pre">{{ JSON.stringify(lastResult, null, 2) }}</pre>
              </el-collapse-item>
            </el-collapse>
          </template>

          <el-alert v-if="!running && lastError" type="error" :closable="false" show-icon :title="lastError" />
        </el-card>
      </el-col>

      <el-col :span="8" :xs="24">
        <el-card shadow="never">
          <div slot="header" class="card-head">
            <span><i class="el-icon-lock"></i> 当前角色可用 MCP 工具白名单</span>
            <el-button type="text" size="mini" icon="el-icon-refresh" @click="loadTools">刷新</el-button>
          </div>
          <div v-loading="toolsLoading">
            <div class="policy-tip">
              角色只能调用被授权的白名单工具；普通角色调用 <code>ocr_extract</code> 或未授权工具会被策略层直接拒绝并记录降级原因。
            </div>
            <div v-for="tool in tools" :key="tool.name" class="tool-card">
              <div class="tool-name">{{ tool.name }}</div>
              <div class="tool-desc">{{ tool.description }}</div>
            </div>
            <el-empty v-if="!toolsLoading && !tools.length" description="未获取到工具列表" :image-size="60" />
          </div>
          <el-divider content-position="left">安全与权限说明</el-divider>
          <ul class="security-list">
            <li>只读工具集：查询 Schema / 字段提取 / 校验 / 候选建议，绝不直接写业务表。</li>
            <li>手机号、身份证等敏感字段返回掩码或需二次确认。</li>
            <li>后端网关按当前登录用户注入角色与权限头，越权数据源（如非本权限承运商库）返回 403。</li>
            <li>会话与单次填报设有用户级/会话级限流与超时熔断，异常时自动降级。</li>
          </ul>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script>
import { assistantAgentInvoke, assistantAgentTools, listAssistantSchemas } from '@/api/tms/assistant'

export default {
  name: 'TmsAgentPage',
  data() {
    return {
      formKey: '',
      text: '',
      maxToolCalls: 8,
      timeoutSeconds: 60,
      running: false,
      toolsLoading: false,
      tools: [],
      formOptions: [],
      lastResult: null,
      lastError: '',
      activePreset: '',
      presets: [
        { label: '查询订单表单必填字段', formKey: 'order', text: '订单表单现在有哪些必填字段？费用承担部门支持哪些值？' },
        { label: '帮我梳理订单填报要素', formKey: 'order', text: '客户华鑫化工要从浙江宁波北仑区明州路1号发 25 吨 32%液碱到江苏苏州工业园区，费用研发承担，帮我检查还缺哪些必填信息。' },
        { label: '查询仓库表单 Schema', formKey: 'warehouse', text: '仓库表单有哪些字段？负责人电话和仓库照片附件有什么规则？' }
      ]
    }
  },
  computed: {
    toolTraces() {
      const r = this.lastResult || {}
      return r.toolCalls || r.tool_calls || r.traces || r.toolTraces || []
    },
    answerText() {
      const r = this.lastResult || {}
      if (typeof r.answer === 'string' && r.answer) return r.answer
      if (typeof r.reply === 'string' && r.reply) return r.reply
      if (typeof r.message === 'string' && r.message) return r.message
      if (r.result && typeof r.result === 'string') return r.result
      if (r.data && typeof r.data === 'string') return r.data
      return r.fillData ? ('已整理表单数据：\n' + JSON.stringify(r.fillData.fields || r.fillData, null, 2)) : JSON.stringify(r, null, 2)
    }
  },
  created() {
    this.loadTools()
    listAssistantSchemas().then(res => {
      const list = res.data || []
      this.formOptions = Array.isArray(list) ? list : (list.schemas || [])
    }).catch(() => {})
  },
  methods: {
    loadTools() {
      this.toolsLoading = true
      assistantAgentTools().then(res => {
        const data = res.data || {}
        const rawList = data.tools || (Array.isArray(data) ? data : [])
        const descMap = {
          get_form_schema: '获取表单 Schema 字段定义、必填与字典/数据源约束（只读）',
          extract_fields: '按 Schema 从自然语言抽取候选字段，只填空白、不覆盖已有值',
          validate_fields: '执行格式、字典与跨字段规则校验，返回具体错误原因',
          suggest_fill: '生成回填建议与低置信标黄说明，不直接写入业务表单',
          search_datasource: '检索字典、省市区级联与业务数据源候选（带角色权限过滤）',
          ocr_extract: '识别证件/磅单图片提取字段（需角色单独授权，未授权直接拦截）'
        }
        this.tools = rawList.map(item => {
          if (typeof item === 'string') return { name: item, description: descMap[item] || '受控只读工具' }
          const name = (item && (item.name || item.tool || item.toolName)) || ''
          return { name: name, description: (item && (item.description || item.desc)) || descMap[name] || '受控只读工具' }
        }).filter(t => t.name)
      }).catch(() => {
        this.tools = []
      }).finally(() => { this.toolsLoading = false })
    },
    usePreset(p) {
      this.activePreset = p.label
      this.formKey = p.formKey || ''
      this.text = p.text
    },
    invoke() {
      if (!this.text || !this.text.trim()) {
        this.$message.warning('请输入业务描述或问题')
        return
      }
      this.running = true
      this.lastError = ''
      assistantAgentInvoke({
        text: this.text.trim(),
        formKey: this.formKey || undefined,
        maxToolCalls: this.maxToolCalls,
        timeoutSeconds: this.timeoutSeconds,
        sessionId: undefined
      }).then(res => {
        this.lastResult = res.data || {}
      }).catch(err => {
        this.lastError = (err && (err.message || err.bizMessage)) || 'Agent 调用失败，请稍后重试'
        this.lastResult = null
      }).finally(() => { this.running = false })
    },
    shortJson(v) {
      if (v === undefined || v === null) return '-'
      const s = typeof v === 'string' ? v : JSON.stringify(v)
      return s.length > 160 ? s.slice(0, 160) + '…' : s
    },
    openHarnessWorkbench() {
      const url = (process.env.VUE_APP_WORKBENCH_URL) || (window.location.protocol + '//' + window.location.hostname + ':8100/')
      window.open(url, '_blank', 'noopener')
    }
  }
}
</script>

<style scoped>
.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.preset-box { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 14px; }
.preset-label { font-size: 13px; color: #606266; }
.preset-tag { cursor: pointer; }
.limit-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12px; color: #606266; }
.answer-card {
  background: linear-gradient(135deg, #f0f7ff 0%, #f6fffb 100%);
  border: 1px solid #d6e8ff;
  border-radius: 8px;
  padding: 14px 16px;
  margin-bottom: 12px;
}
.answer-title { font-weight: 600; color: #1f4e8c; font-size: 14px; margin-bottom: 8px; }
.answer-body { white-space: pre-wrap; font-size: 13px; line-height: 1.7; color: #303133; word-break: break-word; }
.metric-row { display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 14px; }
.metric-item { background: #f5f7fa; padding: 8px 14px; border-radius: 6px; font-size: 12px; display: flex; gap: 10px; align-items: center; }
.metric-item span { color: #909399; }
.mono { font-family: Consolas, monospace; font-size: 11px; }
.sub-block-title { font-size: 13px; font-weight: 600; margin-bottom: 8px; color: #303133; }
.code-inline { font-family: Consolas, monospace; font-size: 11px; color: #476582; }
.trace-out { font-size: 11px; color: #606266; word-break: break-all; }
.empty-hint { font-size: 12px; color: #909399; padding: 8px 0; }
.raw-pre { background: #f5f7fa; padding: 10px; border-radius: 4px; max-height: 380px; overflow: auto; font-size: 12px; }
.policy-tip { font-size: 12px; color: #606266; line-height: 1.6; background: #fdf6ec; border: 1px solid #faecd8; padding: 8px 10px; border-radius: 4px; margin-bottom: 12px; }
.tool-card { border: 1px solid #ebeef5; border-radius: 6px; padding: 10px 12px; margin-bottom: 8px; }
.tool-name { font-family: Consolas, monospace; font-size: 13px; font-weight: 600; color: #2f54eb; }
.tool-desc { font-size: 12px; color: #606266; margin-top: 4px; }
.security-list { font-size: 12px; color: #606266; line-height: 1.8; padding-left: 18px; margin: 0; }
</style>
