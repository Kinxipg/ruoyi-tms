<template>
  <div v-loading="loading" class="assistant-metrics">
    <el-row :gutter="16">
      <el-col :span="6" v-for="card in cards" :key="card.label">
        <el-card shadow="hover" class="metrics-card">
          <div class="metrics-card__label">{{ card.label }}</div>
          <div class="metrics-card__value">{{ card.value }}</div>
          <div class="metrics-card__hint">{{ card.hint }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="metrics-panel">
      <div slot="header" class="metrics-panel__header">
        <span>填报助手观测（近 {{ days }} 天）</span>
        <div>
          <el-select v-model="days" size="small" style="width: 110px" @change="load">
            <el-option :value="1" label="近 1 天" />
            <el-option :value="7" label="近 7 天" />
            <el-option :value="30" label="近 30 天" />
          </el-select>
          <el-button size="small" icon="el-icon-refresh" @click="load">刷新</el-button>
        </div>
      </div>

      <el-row :gutter="16">
        <el-col :span="12">
          <div class="metrics-chart__title">调用量按小时分布</div>
          <div ref="hourChart" class="metrics-chart"></div>
        </el-col>
        <el-col :span="12">
          <div class="metrics-chart__title">模型调用与 token</div>
          <div ref="modelChart" class="metrics-chart"></div>
        </el-col>
      </el-row>

      <el-row :gutter="16" class="metrics-row">
        <el-col :span="10">
          <div class="metrics-chart__title">请求状态分布</div>
          <div ref="statusChart" class="metrics-chart"></div>
        </el-col>
        <el-col :span="14">
          <div class="metrics-chart__title">Top 失败原因</div>
          <el-table :data="summary.topFailures || []" size="mini" border height="240" empty-text="没有失败记录">
            <el-table-column prop="code" label="错误码" min-width="160" />
            <el-table-column prop="count" label="次数" width="90" align="right" />
          </el-table>
        </el-col>
      </el-row>
    </el-card>
  </div>
</template>

<script>
import * as echarts from 'echarts'
import { assistantMetrics } from '@/api/tms/assistant'

export default {
  name: 'TmsAssistantMetrics',
  data() {
    return {
      loading: false,
      days: 7,
      summary: {}
    }
  },
  computed: {
    cards() {
      const latency = this.summary.latency || {}
      const tokens = this.summary.tokens || {}
      return [
        {
          label: '调用次数',
          value: this.summary.calls || 0,
          hint: '会话 ' + (this.summary.sessions || 0) + ' 个 / 平均 ' + (this.summary.avgTurns || 0) + ' 轮'
        },
        {
          label: 'P50 响应耗时',
          value: (latency.p50 || 0) + ' ms',
          hint: 'P95 ' + (latency.p95 || 0) + ' ms / 最慢 ' + (latency.max || 0) + ' ms'
        },
        {
          label: 'Token 用量',
          value: tokens.total || 0,
          hint: '输入 ' + (tokens.prompt || 0) + ' / 输出 ' + (tokens.completion || 0)
        },
        {
          label: '降级率',
          value: ((this.summary.degradeRate || 0) * 100).toFixed(1) + '%',
          hint: '缺字段 ' + (this.summary.missingTotal || 0) + ' 次 / 拒绝 ' + (this.summary.rejectedTotal || 0) + ' 次'
        }
      ]
    }
  },
  mounted() {
    this.load()
  },
  beforeDestroy() {
    this.disposeCharts()
  },
  methods: {
    load() {
      this.loading = true
      assistantMetrics(this.days)
        .then(res => {
          const data = res.data || {}
          // Java 网关原样透传侧车 JSON：{days, summary, rawCount}
          this.summary = data.summary || data || {}
          this.$nextTick(this.renderCharts)
        })
        .catch(() => {
          this.summary = {}
          this.$message.error('观测数据加载失败')
        })
        .finally(() => {
          this.loading = false
        })
    },
    disposeCharts() {
      ['hourChart', 'modelChart', 'statusChart'].forEach(key => {
        if (this[key]) {
          this[key].dispose()
          this[key] = null
        }
      })
    },
    renderCharts() {
      this.renderHour()
      this.renderModel()
      this.renderStatus()
    },
    renderHour() {
      const byHour = this.summary.byHour || {}
      const hours = Object.keys(byHour).sort()
      const calls = hours.map(h => byHour[h].calls || 0)
      const p95 = hours.map(h => byHour[h].p95_ms || 0)
      const chart = this.chart('hourChart')
      const fmtInt = function(v) { return String(Math.round(Number(v) || 0)) }
      chart.setOption({
        grid: { left: 56, right: 62, top: 40, bottom: 32 },
        tooltip: { trigger: 'axis' },
        legend: { data: ['调用量', 'P95(ms)'], right: 0, top: 0 },
        xAxis: { type: 'category', data: hours.map(h => h + ':00') },
        yAxis: [
          { type: 'value', name: '次数', min: 0, position: 'left', axisLabel: { formatter: fmtInt } },
          { type: 'value', name: 'ms', min: 0, position: 'right', axisLabel: { formatter: fmtInt } }
        ],
        series: [
          { name: '调用量', type: 'bar', data: calls, barMaxWidth: 18 },
          { name: 'P95(ms)', type: 'line', yAxisIndex: 1, data: p95, smooth: true }
        ]
      })
    },
    renderModel() {
      const byModel = this.summary.byModel || {}
      const models = Object.keys(byModel)
      const chart = this.chart('modelChart')
      const fmtInt = function(v) { return String(Math.round(Number(v) || 0)) }
      chart.setOption({
        grid: { left: 56, right: 62, top: 40, bottom: 50 },
        tooltip: { trigger: 'axis' },
        legend: { data: ['调用次数', 'token', 'P95(ms)'], right: 0, top: 0 },
        xAxis: { type: 'category', data: models.length ? models : ['暂无数据'] },
        yAxis: [
          { type: 'value', name: '次数', min: 0, position: 'left', axisLabel: { formatter: fmtInt } },
          { type: 'value', name: 'ms', min: 0, position: 'right', axisLabel: { formatter: fmtInt } }
        ],
        series: [
          { name: '调用次数', type: 'bar', data: models.map(m => byModel[m].calls || 0), barMaxWidth: 18 },
          { name: 'token', type: 'bar', data: models.map(m => byModel[m].tokens || 0), barMaxWidth: 18 },
          { name: 'P95(ms)', type: 'line', yAxisIndex: 1, data: models.map(m => byModel[m].p95_ms || 0) }
        ]
      })
    },
    renderStatus() {
      const codes = this.summary.statusCodes || {}
      const data = Object.keys(codes).map(key => ({ name: key, value: codes[key] }))
      const chart = this.chart('statusChart')
      chart.setOption({
        tooltip: { trigger: 'item' },
        legend: { bottom: 0 },
        series: [{
          type: 'pie',
          radius: ['42%', '68%'],
          avoidLabelOverlap: true,
          data: data.length ? data : [{ name: '暂无数据', value: 1 }]
        }]
      })
    },
    chart(refKey) {
      if (!this[refKey]) {
        this[refKey] = echarts.init(this.$refs[refKey])
      }
      return this[refKey]
    }
  }
}
</script>

<style scoped>
.assistant-metrics {
  padding: 16px;
}
.metrics-card__label {
  color: #909399;
  font-size: 13px;
}
.metrics-card__value {
  margin: 6px 0;
  font-size: 24px;
  font-weight: 600;
}
.metrics-card__hint {
  color: #909399;
  font-size: 12px;
}
.metrics-panel {
  margin-top: 16px;
}
.metrics-panel__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.metrics-chart {
  height: 240px;
}
.metrics-chart__title {
  margin-bottom: 8px;
  color: #606266;
  font-size: 13px;
}
.metrics-row {
  margin-top: 8px;
}
</style>
