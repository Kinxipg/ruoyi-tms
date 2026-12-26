<template>
  <div v-if="visible" class="tms-assistant">
    <!-- 悬浮入口（PRD §6：右下角） -->
    <div class="assistant-fab" :class="{ 'is-active': drawerOpen }" @click="toggleDrawer">
      <i class="el-icon-magic-stick"></i>
      <span>AI 填报</span>
      <em v-if="sessionId && !drawerOpen" class="fab-dot"></em>
    </div>

    <transition name="assistant-pop">
      <section v-if="drawerOpen" class="assistant-panel" :style="panelStyle" aria-label="AI 填报助手">
        <div class="assistant-wrap">
        <!-- 顶栏 -->
        <div class="assistant-header" title="按住空白处可拖动窗口" @mousedown="startPanelDrag">
          <div class="assistant-title">
            <span class="title-icon"><i class="el-icon-magic-stick"></i></span>
            <div>
              <div class="title-main">AI 填报助手</div>
              <div class="title-sub">只填空不覆盖 · 永不替你点保存 · 可拖动</div>
            </div>
          </div>
          <div class="header-btns">
            <el-tooltip content="新开会话（结束当前并清空对话）" placement="bottom">
              <el-button size="mini" type="text" icon="el-icon-refresh-left" @click="startFreshSession">新会话</el-button>
            </el-tooltip>
            <el-button size="mini" type="text" icon="el-icon-close" @click="drawerOpen = false"></el-button>
          </div>
        </div>

        <!-- 固定状态区 -->
        <div class="assistant-top">
          <el-alert
            v-if="!noticeAccepted"
            class="assistant-notice"
            title="首次使用须知"
            type="warning"
            :closable="false"
            show-icon
          >
            <div class="notice-text">
              输入内容将发送至智能识别服务用于抽取字段；识别副本与照片 30 分钟后自动删除，审计只记字段名不记值。
              中间轮仅预览，点「填入表单」才写入空白字段，<b>永不代提交</b>。
            </div>
            <el-button type="warning" size="mini" plain @click="acceptNotice">我已知晓，开始使用</el-button>
          </el-alert>

          <div class="context-bar">
            <i class="el-icon-document"></i>
            <span v-if="openForm" class="ctx-text">当前表单：<b>{{ openForm.title }}</b></span>
            <span v-else class="ctx-text">目标表单：</span>
            <el-select
              v-model="targetFormKey"
              size="mini"
              clearable
              filterable
              placeholder="自动识别"
              class="ctx-select"
              @change="onTargetFormChange"
            >
              <el-option v-for="f in schemaOptions" :key="f.formKey" :label="f.formTitle || f.formKey" :value="f.formKey"></el-option>
            </el-select>
            <el-select
              v-if="attachmentFieldOptions.length > 1"
              v-model="selectedAttachProp"
              size="mini"
              clearable
              placeholder="附件槽位自动"
              class="ctx-attach-select"
              title="选择附件槽位后，识别结果优先定向到该附件声明的 extractTo 字段"
            >
              <el-option v-for="opt in attachmentFieldOptions" :key="opt.prop" :label="opt.label" :value="opt.prop"></el-option>
            </el-select>
          </div>

          <!-- 会话状态条 -->
          <div v-if="sessionId" class="session-bar" :class="{ 'is-urgent': sessionExpiringSoon }">
            <div class="session-bar__row">
              <span>目标：<b>{{ sessionFormTitle }}</b></span>
              <span>必填 {{ requiredCollected }}/{{ requiredTotal }}</span>
              <span>第 {{ turn }}/20 轮</span>
            </div>
            <div class="session-bar__row session-bar__sub">
              <span v-if="expiresAt">剩余 {{ remainingMinutes }} 分钟<em v-if="sessionExpiringSoon">（会话即将过期）</em></span>
              <span v-else>会话进行中</span>
              <a v-if="!sessionClosed" @click="endSession">结束会话</a>
            </div>
          </div>

          <div class="input-box">
            <el-input
              v-model="text"
              type="textarea"
              :rows="batchMode ? 5 : 3"
              maxlength="500"
              show-word-limit
              resize="none"
              :placeholder="batchMode ? batchPlaceholder : '输入一句话即可，例如：客户万华化学，联系人孙经理，电话13812345678，发货浙江省宁波市北仑区新碶街道1号'"
              @keyup.ctrl.enter.native="submit()"
            />
            <div class="input-tools">
              <el-checkbox v-model="batchMode" class="batch-check">批量</el-checkbox>
              <div class="send-btns">
                <el-upload
                  action=""
                  :show-file-list="false"
                  :http-request="uploadPhoto"
                  accept="image/jpeg,image/png,image/webp"
                >
                  <el-button size="small" icon="el-icon-camera" :loading="ocrLoading" :disabled="!noticeAccepted">拍照</el-button>
                </el-upload>
                <el-button
                  type="primary"
                  size="small"
                  icon="el-icon-s-promotion"
                  :loading="loading"
                  :disabled="!noticeAccepted || !text.trim()"
                  @click="submit()"
                >{{ sessionId && question ? '补充回答' : '识别' }}</el-button>
              </div>
            </div>
          </div>
        </div>

        <!-- 对话流（所有追问、候选卡、回填预览/结果卡都在流内） -->
        <div ref="chatStream" class="chat-stream" @dragover.prevent @drop.prevent="onDropFile">
          <div v-if="!feed.length" class="chat-empty">
            <div class="empty-hero"><i class="el-icon-chat-dot-round"></i></div>
            <div class="empty-title">说一句话，让助手帮你填表</div>
            <div class="empty-sub">可拖拽照片到此处，或点击「拍照」识别证件、磅单</div>
            <div class="example-list">
              <div v-for="(item, idx) in examples" :key="idx" class="example-chip" @click="useExample(item)">
                <i class="el-icon-magic-stick"></i> {{ item }}
              </div>
            </div>
          </div>

          <div v-for="msg in feed" :key="msg.id" class="feed-item">
            <!-- 用户文字 -->
            <div v-if="msg.role === 'user' && msg.kind === 'text'" class="bubble-row is-user">
              <div class="bubble bubble-user">{{ msg.text }}</div>
            </div>

            <!-- 用户图片 -->
            <div v-else-if="msg.role === 'user' && msg.kind === 'image'" class="bubble-row is-user">
              <div class="bubble-user-img">
                <el-image :src="msg.url" :preview-src-list="[msg.url]" fit="cover" lazy />
                <span>{{ msg.name }}</span>
              </div>
            </div>

            <!-- 助手文字/提示 -->
            <div v-else-if="msg.role === 'assistant' && msg.kind === 'text'" class="bubble-row is-assistant">
              <div class="bubble" :class="'bubble-' + (msg.tone || 'normal')">{{ msg.text }}</div>
            </div>

            <!-- 表单候选卡（US8 / 歧义） -->
            <div v-else-if="msg.kind === 'candidates'" class="bubble-row is-assistant">
              <div class="card">
                <div class="card-title"><i class="el-icon-share"></i> {{ msg.title || '请选择要填写的表单' }}</div>
                <div
                  v-for="cand in msg.candidates"
                  :key="cand.formKey"
                  class="cand-row"
                  :class="{ 'is-disabled': msg.used }"
                  @click="!msg.used && chooseForm(cand)"
                >
                  <div class="cand-info">
                    <div class="cand-name">{{ cand.formTitle || cand.title || cand.formKey }}</div>
                    <div v-if="cand.reason" class="cand-reason">{{ cand.reason }}</div>
                  </div>
                  <i class="el-icon-arrow-right"></i>
                </div>
              </div>
            </div>

            <!-- 追问卡（缺必填 / 低置信 / 多候选 / 敏感确认） -->
            <div v-else-if="msg.kind === 'question'" class="bubble-row is-assistant">
              <div class="card" :class="{ 'is-resolved': msg.resolved }">
                <div class="card-title">
                  <i class="el-icon-question"></i> {{ msg.data.question }}
                  <el-tag v-if="msg.resolved" size="mini" type="info">已回答</el-tag>
                </div>
                <template v-if="!msg.resolved">
                  <!-- 缺必填：展示缺失字段标签 -->
                  <div v-if="msg.data.type === 'missing_fields'" class="chip-wrap">
                    <el-tag
                      v-for="item in msg.data.fields || []"
                      :key="item.prop"
                      size="mini"
                      type="warning"
                      :title="item.reason || item.hint || ''"
                    >{{ item.label }}{{ item.reason ? '（' + item.reason + '）' : '' }}</el-tag>
                  </div>

                  <!-- 字段枚举选项（如费用承担部门） -->
                  <div v-for="item in (msg.data.fields || [])" :key="'enum-' + item.prop">
                    <div v-if="msg.data.type !== 'ambiguous' && msg.data.type !== 'low_confidence' && item.enum && item.enum.length" class="field-block">
                      <div class="field-label">{{ item.label }}</div>
                      <div class="chip-wrap">
                        <el-tag
                          v-for="opt in item.enum"
                          :key="opt"
                          size="mini"
                          type="primary"
                          class="click-tag"
                          @click="chooseOption(item, opt, -1)"
                        >{{ opt }}</el-tag>
                      </div>
                    </div>

                    <!-- 多候选：点选真实 value + extra 摘要 -->
                    <div v-if="msg.data.type === 'ambiguous' && (item.enum || item.optionValues) && (item.enum || item.optionValues).length" class="field-block">
                      <div class="field-label">{{ item.label }}<span v-if="item.reason" class="field-reason">（{{ item.reason }}）</span></div>
                      <div class="cand-value-list">
                        <div
                          v-for="(opt, oi) in (item.enum && item.enum.length ? item.enum : item.optionValues)"
                          :key="oi"
                          class="cand-value-item"
                          @click="chooseOption(item, opt, item.optionValues && item.optionValues.length ? oi : -1)"
                        >
                          <div class="cv-label"><i class="el-icon-check"></i> {{ opt }}</div>
                          <div v-if="extraSummary(item, oi)" class="cv-extra">{{ extraSummary(item, oi) }}</div>
                        </div>
                      </div>
                    </div>

                    <!-- 低置信：建议值 + 显式确认按钮 -->
                    <div v-if="msg.data.type === 'low_confidence' || item.kind === 'low_confidence'" class="field-block">
                      <div class="field-label">{{ item.label }} 的建议值</div>
                      <div class="suggest-row">
                        <span class="suggest-value">{{ formatValue(item.suggested) || '（识别不完整）' }}</span>
                        <el-button
                          v-if="item.suggested !== undefined && item.suggested !== null && item.suggested !== ''"
                          size="mini"
                          type="warning"
                          plain
                          :loading="loading"
                          @click="confirmSuggested(item)"
                        >确认采用</el-button>
                      </div>
                    </div>
                  </div>

                  <!-- 敏感字段确认 -->
                  <div v-if="msg.data.type === 'confirm'" class="field-block">
                    <div class="field-label">待确认字段</div>
                    <div class="chip-wrap">
                      <el-tag v-for="item in msg.data.fields || []" :key="'cf-' + item.prop" size="mini" type="danger" effect="plain">
                        {{ item.label }}
                      </el-tag>
                    </div>
                    <el-button size="mini" type="success" :loading="loading" class="confirm-all-btn" @click="confirmSensitive">确认无误，采用当前识别值</el-button>
                  </div>

                  <div class="card-foot-tip">可直接在输入框打字补充，也可点上方选项一键回答</div>
                </template>
              </div>
            </div>

            <!-- 回填结果 / 预览卡 -->
            <div v-else-if="msg.kind === 'result'" class="bubble-row is-assistant">
              <div class="card result-card">
                <div class="card-title">
                  <i class="el-icon-tickets"></i>
                  {{ msg.previewPending ? '回填预览（未写入表单）' : '回填结果' }}
                  <el-tag size="mini" :type="msg.previewPending ? 'warning' : 'success'">
                    {{ msg.previewPending ? '预览中' : (msg.appliedToForm ? '已填入表单' : '已结束') }}
                  </el-tag>
                </div>

                <div class="result-summary" :class="msg.result.degraded ? 'is-warn' : 'is-ok'">
                  {{ msg.result.message || '已处理' }}
                  <span v-if="msg.result.degraded" class="degrade-tip">（已启用本地降级识别）</span>
                </div>

                <!-- 操作条 -->
                <div class="preview-actions">
                  <template v-if="msg.previewPending">
                    <el-button type="primary" size="mini" icon="el-icon-edit-outline" @click="confirmApply(msg)">填入表单</el-button>
                    <el-button size="mini" icon="el-icon-tickets" @click="openDetail(msg)">详细填报</el-button>
                    <el-button size="mini" @click="discardPreview(msg)">放弃预览</el-button>
                    <span class="action-hint">只填空，不覆盖已有值</span>
                  </template>
                  <template v-else-if="msg.appliedToForm">
                    <span class="applied-tip"><i class="el-icon-success"></i> 已写入表单，可继续说「手机号改成…」修改</span>
                    <el-button size="mini" icon="el-icon-tickets" @click="openDetail(msg)">详细填报</el-button>
                  </template>
                </div>

                <!-- 表单未打开引导跳转 -->
                <div v-if="msg.pendingGuide" class="pending-guide">
                  <span>目标表单「{{ msg.pendingGuide.title }}」尚未打开：</span>
                  <el-button type="primary" size="mini" plain @click="gotoAndApply(msg)">前往并填入</el-button>
                </div>

                <!-- 已/将 填入字段 -->
                <div v-if="filledListOf(msg).length" class="field-list">
                  <div class="sub-title">{{ msg.previewPending ? '将填入' : '已回填' }}（{{ filledListOf(msg).length }}）</div>
                  <div v-for="item in filledListOf(msg)" :key="item.field" class="filled-row">
                    <span class="fr-label">{{ item.label }}</span>
                    <span class="fr-value" :title="item.value">
                      <template v-if="isImageUrl(item.rawValue)">
                        <el-image :src="item.rawValue" :preview-src-list="[item.rawValue]" class="att-thumb" fit="cover" />
                        <span class="att-name">图片附件</span>
                      </template>
                      <template v-else>{{ item.value }}</template>
                    </span>
                  </div>
                </div>

                <!-- 还需上传附件（未上传） -->
                <div v-if="msg.result.attachments && msg.result.attachments.length" class="field-list">
                  <div class="sub-title warn-text">还需手工上传附件（{{ msg.result.attachments.length }}）</div>
                  <div v-for="(item, idx) in msg.result.attachments" :key="'att-' + idx" class="issue-row is-warn">
                    <b>{{ item.label }}</b>：{{ item.reason || '请上传附件' }}
                  </div>
                </div>

                <!-- 跳过（已有值） -->
                <div v-if="msg.result.skipped && msg.result.skipped.length" class="field-list">
                  <div class="sub-title">已跳过 · 表单已有值不覆盖（{{ msg.result.skipped.length }}）</div>
                  <div class="chip-wrap">
                    <el-tag v-for="(item, idx) in msg.result.skipped" :key="'sk-' + idx" size="mini" type="info">
                      {{ item.label }}：{{ formatValue(item.value) }}
                    </el-tag>
                  </div>
                </div>

                <!-- 校验未通过 -->
                <div v-if="msg.result.rejected && msg.result.rejected.length" class="field-list">
                  <div class="sub-title danger-text">校验未通过 · 未回填（{{ msg.result.rejected.length }}）</div>
                  <div v-for="(item, idx) in msg.result.rejected" :key="'rj-' + idx" class="issue-row is-danger">
                    <b>{{ item.label }}</b><span v-if="item.value">（{{ item.value }}）</span>：{{ item.reason }}
                  </div>
                </div>

                <!-- 低置信项 -->
                <div v-if="msg.result.lowConfidence && msg.result.lowConfidence.length" class="field-list">
                  <div class="sub-title warn-text">置信度不足 · 请核对（{{ msg.result.lowConfidence.length }}）</div>
                  <div v-for="(item, idx) in msg.result.lowConfidence" :key="'lc-' + idx" class="issue-row is-warn">
                    <b>{{ item.label }}</b><span v-if="item.value !== undefined && item.value !== null">：{{ formatValue(item.value) }}</span>
                    <span v-if="item.confidence !== undefined" class="conf-pct">（{{ percent(item.confidence) }}）</span>
                    <el-button
                      v-if="item.value !== undefined && item.value !== null && item.value !== ''"
                      size="mini"
                      type="text"
                      :loading="loading"
                      @click="applyCandidateToForm(msg, item.field || item.prop, item.value, item.label)"
                    >采用</el-button>
                  </div>
                </div>

                <!-- 结果内候选点选 -->
                <div v-if="msg.result.ambiguousFields && msg.result.ambiguousFields.length" class="field-list">
                  <div class="sub-title warn-text">存在多个候选，点选填入</div>
                  <div v-for="item in msg.result.ambiguousFields" :key="'fc-' + (item.field || item.prop)" class="field-block">
                    <div class="field-label">{{ item.label }}</div>
                    <div class="chip-wrap">
                      <el-tag
                        v-for="(opt, oi) in (item.options || [])"
                        :key="oi"
                        size="mini"
                        class="click-tag"
                        type="primary"
                        effect="plain"
                        :title="extraSummary(item, oi)"
                        @click="applyFieldCandidate(msg, item, opt, oi)"
                      >{{ opt }}</el-tag>
                    </div>
                  </div>
                </div>

                <!-- 缺失 -->
                <div v-if="msg.result.missing && msg.result.missing.length" class="field-list">
                  <div class="sub-title">仍缺必填</div>
                  <div class="chip-wrap">
                    <el-tag v-for="(item, idx) in msg.result.missing" :key="'ms-' + idx" size="mini" type="danger" effect="plain">
                      {{ item.label }}
                    </el-tag>
                  </div>
                </div>

                <div class="result-meta">
                  <span v-if="msg.result.engine">引擎 {{ msg.result.engine }}</span>
                  <span v-if="msg.result.elapsedMs !== undefined">{{ msg.result.elapsedMs }}ms</span>
                  <span>请核对后手动点击页面保存</span>
                </div>
              </div>
            </div>
          </div>

          <!-- 批量识别面板 -->
          <div v-if="batchData && batchData.records.length" class="batch-panel">
            <div class="batch-head">
              <b>批量识别（共 {{ batchData.total }} 条）</b>
              <el-tag v-if="batchData.crossForm" size="mini" type="warning">跨表单拆分</el-tag>
            </div>
            <div class="batch-msg">{{ batchData.message }}</div>
            <div
              v-for="(rec, idx) in batchData.records"
              :key="rec.index"
              class="batch-row"
              :class="{ 'is-current': idx === batchIndex, 'is-done': batchData.applied.indexOf(idx) >= 0 }"
              @click="previewBatchItem(idx)"
            >
              <span class="b-idx">#{{ rec.index }}</span>
              <span class="b-form">{{ batchFormTitle(rec) }}</span>
              <span class="b-hint">{{ batchRecordSummary(rec) }}</span>
              <i v-if="batchData.applied.indexOf(idx) >= 0" class="el-icon-circle-check"></i>
            </div>
            <el-button size="mini" :disabled="batchData.total <= 1" @click="nextBatch">下一条未处理</el-button>
          </div>

          <div v-if="loading || ocrLoading" class="loading-row">
            <i class="el-icon-loading"></i> {{ ocrLoading ? '正在上传照片并识别字段…' : '智能识别中，请稍候…' }}
          </div>
        </div>
      </div>
      </section>
    </transition>

    <!-- 详细数据填报弹窗：悬浮在对话窗左侧，不遮挡聊天 -->
    <transition name="assistant-pop">
      <section v-if="detailOpen && detailMsg" class="detail-pop" role="dialog" aria-label="详细数据填报">
        <div class="detail-head">
          <div class="detail-title">
            <i class="el-icon-edit-outline"></i>
            <span>详细数据填报</span>
            <em>{{ detailTitle }} · {{ detailRows.length }} 项</em>
          </div>
          <el-button type="text" icon="el-icon-close" aria-label="关闭详细数据填报" @click="closeDetail"></el-button>
        </div>
        <div class="detail-tip">逐项核对、直接修改识别值，勾选后点「确认填入」；只写空白字段，不覆盖已有值，不代提交。</div>
        <div class="detail-body">
          <div v-for="row in detailRows" :key="row.key" class="detail-row" :class="'is-' + row.state">
            <el-checkbox v-model="row.checked" :disabled="row.disabled" class="detail-check"></el-checkbox>
            <div class="detail-main">
              <div class="detail-label">
                <span class="dl-name">{{ row.label }}</span>
                <el-tag size="mini" :type="detailTagType(row.state)" effect="plain">{{ detailStateText(row.state) }}</el-tag>
                <span v-if="row.confidence !== undefined && row.confidence !== null" class="dl-conf">置信度 {{ percent(row.confidence) }}</span>
              </div>
              <el-input
                v-if="!row.disabled"
                v-model="row.text"
                size="mini"
                :type="row.multiline ? 'textarea' : 'text'"
                :rows="row.multiline ? 3 : 1"
                resize="none"
                :placeholder="'填写' + row.label"
              />
              <div v-else class="detail-readonly" :title="row.text">{{ row.text || '—' }}</div>
              <div v-if="row.reason" class="detail-reason">{{ row.reason }}</div>
              <div v-if="row.options && row.options.length" class="detail-options">
                <el-tag v-for="(opt, oi) in row.options" :key="oi" size="mini" class="click-tag" @click="pickDetailOption(row, oi)">{{ opt }}</el-tag>
              </div>
            </div>
          </div>
          <div v-if="!detailRows.length" class="detail-empty">本次没有可填报的字段</div>
        </div>
        <div class="detail-foot">
          <el-checkbox v-model="detailAllChecked">全选可填项</el-checkbox>
          <span class="detail-count">已勾选 {{ detailCheckedCount }} 项</span>
          <div class="detail-actions">
            <el-button size="mini" @click="closeDetail">取消</el-button>
            <el-button type="primary" size="mini" :disabled="!detailCheckedCount" @click="confirmDetail">确认填入（{{ detailCheckedCount }}）</el-button>
          </div>
        </div>
      </section>
    </transition>
  </div>
</template>

<script>
import {
  assistantFill, assistantBatch, assistantChat, assistantResume, assistantSession, assistantEndSession,
  assistantOcr, assistantAttachment, uploadAssistantFile, listAssistantSchemas, getAssistantSchema
} from '@/api/tms/assistant'
import { getForm, getOpenForm, listForms } from '@/utils/assistantRegistry'

const NOTICE_KEY = 'tms_assistant_notice_ack_v1'
const PENDING_TTL = 120000
const SESSION_STORE_KEY = 'tms_assistant_sessions_v2'
const SESSION_MAX_TURNS = 20

export default {
  name: 'TmsAssistant',
  data() {
    return {
      drawerOpen: false,
      detailOpen: false,
      detailMsgId: null,
      detailRows: [],
      panelPos: null,
      dragState: null,
      noticeAccepted: false,
      text: '',
      loading: false,
      ocrLoading: false,
      // 对话流：全部消息与卡片按顺序存放在这里
      feed: [],
      idSeq: 1,
      lastSubmittedText: '',
      autoRetried: false,
      question: null,
      activeQuestionMsgId: null,
      candidates: [],
      resolvedFormKey: '',
      targetFormKey: '',
      schemaOptions: [],
      attachmentFieldOptions: [],
      selectedAttachProp: '',
      // 当前最新结果卡片消息 id（revision 局部更新它）
      activeResultMsgId: null,
      openForm: null,
      // 会话
      sessionId: '',
      turn: 0,
      expiresAt: 0,
      requiredTotal: 0,
      requiredCollected: 0,
      sessionClosed: false,
      nowMs: Date.now(),
      clockTimer: null,
      ocrCount: 0,
      singleTurnFallback: false,
      pending: null,
      pendingTimer: null,
      batchMode: false,
      batchData: null,
      batchIndex: 0,
      examplesByForm: {
        driver: [
          '司机张伟，手机13900001111，身份证330203199001011236，A2驾照，默认浙B12345',
          '司机李娜，联系电话13900002222，准驾B2，身份证330203199201012345'
        ],
        vehicle: ['新增一台车，浙B88899，黄牌，重型厢式货车，9米6，载重25吨，车主李强'],
        order: [
          '客户名称：万华化学集团股份有限公司，联系人：孙经理，电话13812345678，原始地址：浙江省宁波市北仑区新碶街道1号，卸货：江苏省苏州市工业园区星湖街2号，费用部门：研发'
        ],
        default: [
          '司机张伟，手机13900001111，身份证330203199001011236，A2驾照，浙B12345',
          '新增一台车，浙B88899，黄牌，重型厢式货车，9米6，载重25吨，车主李强'
        ]
      }
    }
  },
  computed: {
    permissions() {
      return this.$store.getters.permissions || []
    },
    visible() {
      return this.permissions.includes('*:*:*') || this.permissions.includes('tms:assistant:fill')
    },
    currentUserTag() {
      const getters = this.$store.getters || {}
      return String(getters.id || getters.name || getters.userId || 'default')
    },
    examples() {
      const key = this.targetFormKey || (this.openForm && this.openForm.formKey) || this.resolvedFormKey
      return this.examplesByForm[key] || this.examplesByForm.default
    },
    batchPlaceholder() {
      return '每行一条记录，例如：\n司机张伟，手机13800001111，身份证330203199001011236，A2驾照，浙B12345\n司机李娜，手机13900002222，身份证330203199201012345，C1驾照，浙B54321'
    },
    sessionFormTitle() {
      const key = this.resolvedFormKey || this.targetFormKey
      const form = key && getForm(key)
      if (form) return form.title
      const opt = this.schemaOptions.find(item => item.formKey === key)
      if (opt) return opt.formTitle || opt.formKey
      return (this.openForm && this.openForm.title) || key || '自动识别'
    },
    remainingMinutes() {
      if (!this.expiresAt) return 0
      return Math.max(0, Math.ceil((this.expiresAt * 1000 - this.nowMs) / 60000))
    },
    sessionExpiringSoon() {
      return !!this.expiresAt && this.expiresAt * 1000 - this.nowMs < 5 * 60 * 1000
    },
    panelStyle() {
      if (this.panelPos) {
        return {
          left: this.panelPos.left + 'px',
          top: this.panelPos.top + 'px',
          right: 'auto',
          bottom: 'auto',
          width: this.panelPos.width + 'px'
        }
      }
      return {}
    },
    detailMsg() {
      if (!this.detailMsgId) return null
      return this.feed.find(item => item.id === this.detailMsgId) || null
    },
    detailTitle() {
      const r = this.detailMsg && this.detailMsg.result
      return (r && (r.formTitle || r.formKey)) || ''
    },
    detailCheckedCount() {
      return this.detailRows.filter(row => row.checked && !row.disabled).length
    },
    detailAllChecked: {
      get() {
        const usable = this.detailRows.filter(row => !row.disabled)
        return usable.length > 0 && usable.every(row => row.checked)
      },
      set(val) {
        this.detailRows.forEach(row => { if (!row.disabled) row.checked = !!val })
      }
    }
  },
  watch: {
    drawerOpen(open) {
      if (open) this.refreshContext()
      else this.onClosed()
    }
  },
  mounted() {
    this.noticeAccepted = localStorage.getItem(NOTICE_KEY) === '1'
    this.clockTimer = setInterval(() => { this.nowMs = Date.now() }, 1000)
    this.refreshContext()
    this.loadSchemaOptions()
    this.restoreSession()
  },
  beforeDestroy() {
    this.clearPendingTimer()
    this.stopPanelDrag()
    if (this.clockTimer) clearInterval(this.clockTimer)
  },
  methods: {
    nextId() {
      this.idSeq += 1
      return 'm-' + Date.now().toString(36) + '-' + this.idSeq
    },
    pushMsg(item) {
      const msg = Object.assign({ id: this.nextId() }, item)
      this.feed.push(msg)
      this.scrollToBottom()
      return msg
    },
    pushAssistantText(text, tone) {
      if (!text) return null
      return this.pushMsg({ role: 'assistant', kind: 'text', text: text, tone: tone || 'normal' })
    },
    scrollToBottom() {
      this.$nextTick(() => {
        const el = this.$refs.chatStream
        if (el) el.scrollTop = el.scrollHeight
      })
    },
    toggleDrawer() {
      this.drawerOpen = !this.drawerOpen
      if (this.drawerOpen) {
        this.refreshContext()
        if (!this.openForm) this.openPageForm()
      }
    },
    openPageForm() {
      const target = listForms().find(item => item.routePath && this.$route.path.indexOf(item.routePath) === 0)
      if (!target) return
      try { target.open() } catch (e) { /* ignore */ }
      this.$nextTick(() => this.refreshContext())
    },
    refreshContext() {
      this.openForm = getOpenForm()
    },
    onClosed() {
      this.loading = false
      this.detailOpen = false
    },
    // ------------------- 悬浮窗拖动 -------------------
    startPanelDrag(e) {
      if (e.button !== 0) return
      if (e.target && e.target.closest && e.target.closest('button, input, textarea, select, a, .el-checkbox, .el-upload')) return
      const panel = e.currentTarget.closest('.assistant-panel')
      if (!panel) return
      const rect = panel.getBoundingClientRect()
      this.dragState = { startX: e.clientX, startY: e.clientY, left: rect.left, top: rect.top, width: rect.width }
      document.addEventListener('mousemove', this.onPanelDrag)
      document.addEventListener('mouseup', this.stopPanelDrag)
      e.preventDefault()
    },
    onPanelDrag(e) {
      const s = this.dragState
      if (!s) return
      const maxLeft = Math.max(0, window.innerWidth - s.width)
      const maxTop = Math.max(0, window.innerHeight - 60)
      const left = Math.min(maxLeft, Math.max(0, s.left + e.clientX - s.startX))
      const top = Math.min(maxTop, Math.max(0, s.top + e.clientY - s.startY))
      this.panelPos = { left: left, top: top, width: s.width }
    },
    stopPanelDrag() {
      this.dragState = null
      document.removeEventListener('mousemove', this.onPanelDrag)
      document.removeEventListener('mouseup', this.stopPanelDrag)
    },
    acceptNotice() {
      this.noticeAccepted = true
      localStorage.setItem(NOTICE_KEY, '1')
    },
    useExample(item) {
      this.text = item
    },
    percent(value) {
      if (value === undefined || value === null) return '-'
      return Math.round(Number(value) * 100) + '%'
    },
    formatValue(value) {
      if (value === undefined || value === null) return ''
      if (Array.isArray(value)) return '共 ' + value.length + ' 行明细'
      if (typeof value === 'object') {
        if (value.name) return value.name
        if (value.label) return value.label
        return JSON.stringify(value)
      }
      return String(value)
    },
    isImageUrl(value) {
      return typeof value === 'string' && /^(\/|https?:\/\/)/.test(value) && /\.(png|jpe?g|webp)(\?|$)/i.test(value)
    },
    extraSummary(item, index) {
      const extras = item.optionExtras || []
      const extra = index >= 0 ? extras[index] : null
      if (!extra || typeof extra !== 'object') return ''
      const parts = []
      if (extra.code) parts.push('编码 ' + extra.code)
      if (extra.contact || extra.contactPerson) parts.push('联系人 ' + (extra.contact || extra.contactPerson))
      if (extra.phone) parts.push('电话 ' + extra.phone)
      if (extra.detail && !extra.phone) parts.push(String(extra.detail).slice(0, 40))
      return parts.join(' · ')
    },
    loadSchemaOptions() {
      listAssistantSchemas().then(res => {
        const data = res.data || res || []
        const list = Array.isArray(data) ? data : (data.list || data.schemas || [])
        this.schemaOptions = list.map(item => ({
          formKey: item.formKey || item.key,
          formTitle: item.formTitle || item.title || item.formKey
        })).filter(item => item.formKey)
      }).catch(() => { this.schemaOptions = [] })
    },
    onTargetFormChange() {
      this.loadAttachmentFields(this.targetFormKey)
      // 切换目标表单时，尝试恢复该表单专属的会话（按用户 + formKey 隔离）
      this.tryRestoreFormSession(this.targetFormKey)
    },
    loadAttachmentFields(formKey) {
      if (!formKey) { this.attachmentFieldOptions = []; return }
      getAssistantSchema(formKey).then(res => {
        const data = res.data || {}
        const fields = data.fields || (data.schema && data.schema.fields) || []
        this.attachmentFieldOptions = (fields || [])
          .filter(f => f.type === 'attachment')
          .map(f => ({ prop: f.prop || f.name, label: f.label || f.prop || f.name }))
      }).catch(() => { this.attachmentFieldOptions = [] })
    },

    // ------------------- 会话存储：按 用户 + 目标表单 隔离 -------------------
    readSessionMap() {
      try { return JSON.parse(localStorage.getItem(SESSION_STORE_KEY) || '{}') || {} } catch (e) { return {} }
    },
    sessionStoreKey(formKey) {
      return this.currentUserTag + '::' + (formKey || this.targetFormKey || this.openForm && this.openForm.formKey || this.resolvedFormKey || 'auto')
    },
    saveStoredSession() {
      if (!this.sessionId) return
      const map = this.readSessionMap()
      const key = this.sessionStoreKey()
      map[key] = {
        sessionId: this.sessionId,
        formKey: this.resolvedFormKey || this.targetFormKey || '',
        updatedAt: Date.now(),
        requiredTotal: this.requiredTotal,
        requiredCollected: this.requiredCollected
      }
      // 清理 24 小时前的陈旧本地索引（后端真实 TTL 30 分钟，这里只防脏数据无限堆积）
      Object.keys(map).forEach(k => {
        if (!map[k] || Date.now() - (map[k].updatedAt || 0) > 24 * 3600 * 1000) delete map[k]
      })
      localStorage.setItem(SESSION_STORE_KEY, JSON.stringify(map))
    },
    clearStoredSession(sessionIdToClear) {
      const map = this.readSessionMap()
      Object.keys(map).forEach(k => {
        if (!sessionIdToClear || (map[k] && map[k].sessionId === sessionIdToClear)) delete map[k]
      })
      localStorage.setItem(SESSION_STORE_KEY, JSON.stringify(map))
    },
    restoreSession() {
      // 优先恢复当前已打开表单对应的会话；没有则恢复最近一次的会话（仅限 30 分钟内）
      const map = this.readSessionMap()
      const openKey = this.openForm && this.openForm.formKey
      let candidates = Object.keys(map).map(k => map[k]).filter(item => item && item.sessionId && Date.now() - (item.updatedAt || 0) < 30 * 60 * 1000)
      candidates.sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0))
      const saved = (openKey && candidates.find(item => item.formKey === openKey)) || candidates[0]
      if (!saved) return
      this.applySnapshot(saved.sessionId, saved.formKey)
    },
    tryRestoreFormSession(formKey) {
      if (!formKey) return
      if (this.sessionId && this.resolvedFormKey === formKey) return
      const map = this.readSessionMap()
      const saved = map[this.sessionStoreKey(formKey)]
      if (saved && saved.sessionId && Date.now() - (saved.updatedAt || 0) < 30 * 60 * 1000) {
        this.applySnapshot(saved.sessionId, formKey)
      }
    },
    applySnapshot(sessionId, fallbackFormKey) {
      assistantSession(sessionId).then(res => {
        const body = res.data || {}
        const data = (body && body.sessionId) ? body : ((body && body.data) || {})
        if (!data.sessionId || data.sessionId !== sessionId) return
        this.sessionId = sessionId
        this.sessionClosed = data.status === 'done' && !data.question
        this.turn = data.turn || 0
        this.expiresAt = data.expiresAt || 0
        this.requiredTotal = data.requiredTotal || 0
        this.requiredCollected = data.requiredCollected || 0
        this.resolvedFormKey = data.formKey || fallbackFormKey || ''
        this.pushAssistantText('已恢复上次未完成的会话，可继续补充。', 'normal')
        if (data.question) {
          this.showQuestion(data.question)
        } else if (data.fillData) {
          this.showResultCard(data.fillData, true)
        }
      }).catch(err => {
        const code = this.errCode(err)
        if (code === 404) {
          // 过期会话：静默清理索引（用户主动打开会话时再提示，不骚扰刷新页面）
          this.clearStoredSession(sessionId)
          if (this.sessionId === sessionId) this.resetSessionStateOnly()
        }
      })
    },
    resetSessionStateOnly() {
      this.sessionId = ''
      this.turn = 0
      this.question = null
      this.activeQuestionMsgId = null
      this.expiresAt = 0
      this.requiredTotal = 0
      this.requiredCollected = 0
      this.sessionClosed = false
    },
    clearActiveSession(callRemote) {
      const sid = this.sessionId
      if (callRemote && sid) {
        assistantEndSession(sid).catch(() => {})
      }
      if (sid) this.clearStoredSession(sid)
      this.resetSessionStateOnly()
    },
    startFreshSession() {
      this.clearActiveSession(true)
      this.feed = []
      this.text = ''
      this.batchData = null
      this.autoRetried = false
      this.singleTurnFallback = false
      this.pushAssistantText('已开启新会话，请告诉我您要填写什么。', 'normal')
    },
    endSession() {
      if (!this.sessionId) { this.startFreshSession(); return }
      const sid = this.sessionId
      assistantEndSession(sid).then(() => {
        this.$message.success('会话已结束')
      }).catch(() => {
        this.$message.info('会话已结束')
      }).finally(() => {
        this.clearStoredSession(sid)
        this.resetSessionStateOnly()
        this.sessionClosed = true
      })
    },

    // ------------------- 错误工具 -------------------
    errCode(err) {
      if (!err) return 0
      if (err.code) return Number(err.code)
      if (err.bizCode) return Number(err.bizCode)
      if (err.response && err.response.status) return Number(err.response.status)
      return 0
    },
    errMessage(err, fallback) {
      if (!err) return fallback
      return err.message || err.bizMessage || fallback
    },

    // ------------------- 主发送入口 -------------------
    submit(valueOverride, options) {
      const opts = options || {}
      const value = String(valueOverride !== undefined ? valueOverride : this.text || '').trim()
      if (!value || this.loading) return
      if (!this.noticeAccepted) { this.$message.warning('请先阅读并确认首次使用须知'); return }
      if (value.length > 500) { this.$message.warning('输入内容过长（最多 500 字）'); return }
      if (this.batchMode && !opts.forceSingle) {
        this.text = ''
        this.submitBatch(value)
        return
      }
      this.lastSubmittedText = value
      if (!opts.skipUserBubble) {
        this.pushMsg({ role: 'user', kind: 'text', text: value })
      }
      if (!opts.keepInput) this.text = ''
      this.loading = true
      this.doSend(value, opts).finally(() => {
        this.loading = false
        this.scrollToBottom()
      })
    },
    shouldUseSession(value, opts) {
      if (opts.forceNew || this.singleTurnFallback || !this.sessionId || this.sessionClosed) return false
      // 有待答问题 → resume；修正语句 → resume；其它已结束会话的新描述 → 新起会话
      if (this.question) return true
      if (this.isRevisionText(value)) {
        // 会话给出结论后 resume 修正：若 Python 报 ChatSessionClosed(409 已给出结论)，会自动新开会话
        return true
      }
      return false
    },
    isRevisionText(text) {
      return /(改成|改为|换成|修正为|修改为|更新为|设为|设置为|改到)/.test(String(text || ''))
    },
    doSend(value, opts) {
      const form = getOpenForm()
      const formKey = this.targetFormKey || (form && form.formKey) || this.resolvedFormKey || ''
      if (form) this.openForm = form
      if (this.shouldUseSession(value, opts)) {
        return assistantResume(this.sessionId, { answer: { type: 'text', text: value } })
          .then(res => this.handleReply(res.data || {}, formKey))
          .catch(err => this.handleChatError(err, value, opts, 'resume'))
      }
      // 新建会话
      if (!this.sessionId || opts.forceNew) this.resetSessionStateOnly()
      const currentValues = Object.assign({}, form ? form.getValues() : {}, opts.previewBaseValues || {})
      return assistantChat({
        text: value,
        formKey: formKey || undefined,
        currentValues: currentValues,
        requestId: this.uuid()
      })
        .then(res => this.handleReply(res.data || {}, formKey))
        .catch(err => this.handleChatError(err, value, opts, 'chat'))
    },
    sendResumeAnswer(answerPayload, bubbleText, fallbackText) {
      if (this.loading) return
      if (!this.sessionId) {
        if (fallbackText) this.submit(fallbackText)
        else this.$message.info('会话已结束，请重新描述')
        return
      }
      if (bubbleText) this.pushMsg({ role: 'user', kind: 'text', text: bubbleText })
      this.loading = true
      assistantResume(this.sessionId, { answer: answerPayload })
        .then(res => this.handleReply(res.data || {}, this.resolvedFormKey))
        .catch(err => this.handleChatError(err, fallbackText || this.lastSubmittedText, {}, 'resume'))
        .finally(() => { this.loading = false })
    },
    /**
     * 会话异常统一处理（FR17 / §6）：
     * - 404（过期/不存在）：提示后端原文「会话已过期，已开启新会话，请重新描述」，自动开新会话重发最后那句话；
     * - 409「会话过长」：明确提示并清空 sessionId，保留原话在输入框便于新会话发送；
     * - 409「已给出结论」：自动开新会话重发（修正场景不卡死）；
     * - 503/网络/超时：降级 v1 一次性 /fill 进预览；两者都不可用才提示手工录入。
     */
    handleChatError(err, value, opts, mode) {
      const code = this.errCode(err)
      const msg = this.errMessage(err, '识别失败')
      if (mode === 'resume' || (this.sessionId && (code === 404 || code === 409))) {
        if (code === 404 || msg.indexOf('会话已过期') >= 0 || msg.indexOf('会话不存在') >= 0) {
          const toastMsg = msg.indexOf('会话已过期') >= 0 ? msg : '会话已过期，已开启新会话，请重新描述'
          this.clearActiveSession(false)
          this.clearStoredSession()
          this.$message.warning(toastMsg)
          this.pushAssistantText(toastMsg + '正在自动重发您刚才的内容…', 'warn')
          if (!opts.retried && value) {
            return this.submit(value, { forceNew: true, retried: true, skipUserBubble: true })
          }
          return null
        }
        if (code === 409 && msg.indexOf('会话过长') >= 0) {
          this.clearActiveSession(false)
          this.$message.warning('会话过长，请新开会话')
          this.pushAssistantText('会话过长，请新开会话。您刚才输入的内容已保留在输入框，点击「识别」即可在新会话中继续。', 'warn')
          this.text = value || ''
          return null
        }
        if (code === 409) {
          // 「该会话已给出结论，没有待回答的问题」或其它冲突：自动新开会话重发一次
          this.clearActiveSession(false)
          this.pushAssistantText('上一段会话已结束，已自动为您开启新会话继续。', 'normal')
          if (!opts.retried && value) {
            return this.submit(value, { forceNew: true, retried: true, skipUserBubble: true })
          }
          return null
        }
      }
      if (code === 429) {
        const tip = msg && msg !== '识别失败' ? msg : '识别过于频繁，请稍后再试'
        this.$message.warning(tip)
        this.pushAssistantText(tip, 'warn')
        return null
      }
      // 多轮接口不可用 → 自动降级一次性 /fill（FR17 降级红线）
      if (opts && opts.degradedFallbackTried) {
        this.pushAssistantText('识别失败，请手工录入（您表单里已填写的内容不会丢失）。', 'warn')
        this.$message.warning('识别失败，请手工录入')
        return Promise.resolve()
      }
      return this.runSingleTurnFallback(value, opts)
    },
    runSingleTurnFallback(value, opts) {
      const form = getOpenForm()
      const formKey = this.targetFormKey || (form && form.formKey) || this.resolvedFormKey || ''
      this.pushAssistantText('多轮会话暂不可用，已自动切换单轮识别预览；也可直接手工录入。', 'warn')
      this.clearActiveSession(false)
      this.singleTurnFallback = true
      return assistantFill({
        text: value,
        formKey: formKey || undefined,
        currentValues: Object.assign({}, form ? form.getValues() : {}, this.collectPreviewFields()),
        requestId: this.uuid()
      }).then(res => {
        const data = res.data || {}
        if (data.degraded && data.engine === 'gateway-degraded') {
          this.$message.warning('识别失败，请手工录入')
        }
        this.showResultCard(data, true)
      }).catch(fbErr => {
        if (this.errCode(fbErr) === 429) {
          this.$message.warning(this.errMessage(fbErr, '操作过于频繁，请稍后再试'))
          return
        }
        this.pushAssistantText('识别失败，请手工录入（表单已有内容不会丢失）。', 'warn')
        this.$message.warning('识别失败，请手工录入')
      })
    },
    collectPreviewFields() {
      const msg = this.activeResultMsg()
      return msg && msg.result && msg.result.fields ? msg.result.fields : {}
    },

    // ------------------- 统一回包处理 -------------------
    handleReply(reply, fallbackFormKey) {
      if (reply.sessionId) {
        this.sessionId = reply.sessionId
      }
      this.singleTurnFallback = false
      this.sessionClosed = false
      if (reply.expiresAt) this.expiresAt = reply.expiresAt
      if (reply.requiredTotal !== undefined) this.requiredTotal = reply.requiredTotal || 0
      if (reply.requiredCollected !== undefined) this.requiredCollected = reply.requiredCollected || 0
      if (reply.turn !== undefined) this.turn = reply.turn || 0
      this.saveStoredSession()

      const question = reply.status === 'need_input' ? (reply.question || null) : null
      if (question) {
        this.text = ''
        this.showQuestion(question)
        return
      }
      this.question = null
      this.activeQuestionMsgId = null
      const fillData = reply.fillData || null
      if (fillData) {
        const merged = Object.assign({}, fillData, { message: fillData.message || reply.message || '' })
        this.resolvedFormKey = merged.formKey || fallbackFormKey || this.resolvedFormKey
        this.text = ''
        if (merged.revision) {
          this.handleRevision(merged)
          return
        }
        this.sessionClosed = true
        // 首次/后续非 revision 结论：进入预览，等用户点「填入表单」（§6 回填时机）
        this.showResultCard(merged, true)
        return
      }
      // 无结论无追问（如 no_form 未识别到表单）
      this.text = ''
      const msg = reply.message || '本轮没有可回填的内容，请补充描述或先打开目标表单'
      this.pushAssistantText(msg, 'warn')
      if (!this.targetFormKey) this.$message.info(msg)
    },
    showQuestion(question) {
      this.question = question
      this.markOpenQuestionsResolved()
      const qType = question.type || ''
      // form_choice 时把候选表单渲染成候选卡
      if (qType === 'form_choice' && (question.formCandidates && question.formCandidates.length)) {
        this.pushMsg({
          role: 'assistant',
          kind: 'candidates',
          title: question.question || '请选择要填写的表单',
          candidates: question.formCandidates,
          used: false
        })
      }
      const card = this.pushMsg({ role: 'assistant', kind: 'question', data: question, resolved: false })
      this.activeQuestionMsgId = card.id
    },
    markOpenQuestionsResolved() {
      this.feed.forEach(item => {
        if (item.kind === 'question' && !item.resolved) item.resolved = true
      })
      this.feed.forEach(item => {
        if (item.kind === 'candidates' && !item.used && !this.candidatesHasActiveChoice(item)) {
          // 候选表单卡只有在新一轮开始时或在点选后关闭；不自动关闭刚推出的同轮候选
        }
      })
    },
    candidatesHasActiveChoice() { return true },
    showResultCard(data, preview) {
      // 清理未答追问状态
      this.question = null
      this.activeQuestionMsgId = null
      // 关闭旧的「未应用」预览卡标记，避免多张旧预览卡同时点填入造成混淆（保留历史卡片只读可查）
      this.feed.forEach(item => {
        if (item.kind === 'result' && item.previewPending) {
          item.previewPending = false
        }
      })
      const msg = this.pushMsg({
        role: 'assistant',
        kind: 'result',
        result: data,
        previewPending: !!preview,
        appliedToForm: false,
        pendingGuide: null
      })
      this.activeResultMsgId = msg.id
      this.resolvedFormKey = data.formKey || this.resolvedFormKey
      const form = getForm(data.formKey)
      if (form && !form.isOpen()) {
        msg.pendingGuide = {
          formKey: data.formKey,
          formTitle: data.formTitle,
          title: form.title || data.formTitle || '表单'
        }
      }
      this.scrollToBottom()
      if (preview && msg.result && msg.result.fields && Object.keys(msg.result.fields).length) {
        this.openDetail(msg)
      }
    },
    activeResultMsg() {
      if (this.activeResultMsgId) {
        const found = this.feed.find(item => item.id === this.activeResultMsgId)
        if (found) return found
      }
      for (let i = this.feed.length - 1; i >= 0; i--) {
        if (this.feed[i].kind === 'result') return this.feed[i]
      }
      return null
    },
    filledListOf(msg) {
      const result = msg && msg.result
      if (!result || !result.fields) return []
      const fields = result.fields
      const labels = result.labels || {}
      return Object.keys(fields).map(prop => {
        const meta = this.fieldMeta(prop)
        const value = fields[prop]
        return {
          field: prop,
          label: meta ? meta.label : prop,
          rawValue: value,
          value: labels[prop] && typeof labels[prop] === 'string' ? labels[prop] : this.formatValue(value)
        }
      })
    },
    fieldMeta(prop) {
      const form = getForm(this.resolvedFormKey) || this.openForm || getOpenForm()
      if (!form || !form.fields) return null
      return form.fields.find(item => item.prop === prop) || null
    },

    // ------------------- 追问交互 -------------------
    chooseOption(item, option, index) {
      if (this.loading || !this.sessionId) return
      const optVals = item.optionValues || []
      const extras = item.optionExtras || []
      let rawValue = index >= 0 && index < optVals.length && optVals[index] !== undefined ? optVals[index] : option
      const extraObj = index >= 0 ? extras[index] : null
      let value = rawValue === undefined || rawValue === null ? option : rawValue
      // datasource / 带 extra 的候选传 {value, label, extra}，让 Python 解析真实外键并自动补齐父级省市区
      if (item.type === 'datasource' || (extraObj && typeof extraObj === 'object' && Object.keys(extraObj).length)) {
        value = { value: value, label: option, extra: extraObj && typeof extraObj === 'object' ? extraObj : {} }
      }
      const values = {}
      values[item.prop] = value
      this.sendResumeAnswer({ type: 'fields', values: values }, item.label + '：' + option)
    },
    confirmSuggested(item) {
      if (this.loading || !this.sessionId) return
      const values = {}
      values[item.prop] = item.suggested
      this.sendResumeAnswer({ type: 'fields', values: values }, '确认' + item.label + '：' + this.formatValue(item.suggested))
    },
    confirmSensitive() {
      if (this.loading || !this.sessionId) return
      this.sendResumeAnswer({ type: 'text', text: '确认无误' }, '确认无误')
    },
    chooseForm(candidate) {
      if (this.loading) return
      // 找到对应的候选卡标记 used
      this.feed.forEach(item => { if (item.kind === 'candidates') item.used = true })
      this.question = null
      const chosenKey = candidate.formKey
      this.targetFormKey = chosenKey
      this.resolvedFormKey = chosenKey
      this.pushMsg({ role: 'user', kind: 'text', text: '选择表单：' + (candidate.formTitle || candidate.title || chosenKey) })
      this.loading = true
      if (this.sessionId && !this.sessionClosed) {
        assistantResume(this.sessionId, {
          answer: { formKey: chosenKey, text: this.lastSubmittedText || '' }
        }).then(res => this.handleReply(res.data || {}, chosenKey))
          .catch(err => this.handleChatError(err, this.lastSubmittedText || '', { forceNew: true }, 'resume'))
          .finally(() => { this.loading = false })
      } else {
        this.resetSessionStateOnly()
        const form = getForm(chosenKey)
        assistantChat({
          text: this.lastSubmittedText || (form && form.title) || chosenKey,
          formKey: chosenKey,
          currentValues: form && form.isOpen() ? form.getValues() : {},
          requestId: this.uuid()
        }).then(res => this.handleReply(res.data || {}, chosenKey))
          .catch(err => this.handleChatError(err, this.lastSubmittedText || '', { forceNew: true }, 'chat'))
          .finally(() => { this.loading = false })
      }
    },

    // ------------------- 回填与修正（§6） -------------------
    applyRevisionToFields(baseFields, revision) {
      const next = Object.assign({}, baseFields || {})
      ;((revision && revision.applied) || []).forEach(change => {
        if (!change || !change.prop) return
        if (change.kind === 'row') {
          const rows = Array.isArray(next[change.prop]) ? JSON.parse(JSON.stringify(next[change.prop])) : []
          const row = rows[change.rowIndex]
          if (row && change.key) { row[change.key] = change.value; next[change.prop] = rows }
          return
        }
        next[change.prop] = change.value
      })
      return next
    },
    handleRevision(data) {
      const applied = (data.revision && data.revision.applied) || []
      const cur = this.activeResultMsg()
      const form = getForm(data.formKey)
      // 已确认填入表单过 → 直接局部覆盖表单目标格并提示「已更新 N 项」
      if (cur && cur.appliedToForm && form && form.isOpen()) {
        const outcome = form.setRevision(applied)
        const changed = (outcome && outcome.applied) || []
        cur.result = Object.assign({}, cur.result, {
          fields: this.applyRevisionToFields(cur.result.fields, data.revision),
          message: data.message || ('已更新 ' + changed.length + ' 项')
        })
        if (changed.length) {
          form.highlight(changed)
          this.pushAssistantText('已更新 ' + changed.length + ' 项，请核对后手动保存。', 'success')
          this.$message.success('已更新 ' + changed.length + ' 项，请核对')
        } else {
          this.pushAssistantText(data.message || '没有改成，请换个说法（例如：联系电话改成 13900001111）。', 'warn')
          this.$message.warning(data.message || '没有改成，请换个说法')
        }
        this.sessionClosed = true
        return
      }
      // 尚未填入表单 → 只更新预览数据，保持「未写入表单」预览态
      const nextFields = this.applyRevisionToFields(cur ? cur.result.fields : (data.fields || {}), data.revision)
      if (cur) {
        cur.result = Object.assign({}, cur.result, { fields: nextFields, message: data.message || '预览已更新' })
      } else {
        this.showResultCard(Object.assign({}, data, { fields: nextFields }), true)
      }
      this.pushAssistantText(
        applied.length
          ? '预览已更新 ' + applied.length + ' 项（尚未写入表单），确认无误后请点击卡片上的「填入表单」。'
          : (data.message || '没有改成，请换个说法'),
        applied.length ? 'success' : 'warn'
      )
      this.sessionClosed = true
    },
    confirmApply(msg) {
      const card = msg || this.activeResultMsg()
      if (!card || !card.result) return
      const values = card.result.fields || {}
      const form = getForm(card.result.formKey)
      card.previewPending = false
      if (!form) {
        this.$message.info('该表单暂不支持自动回填，请参照卡片内容手工填写')
        return
      }
      if (!form.isOpen()) {
        card.pendingGuide = { formKey: card.result.formKey, formTitle: card.result.formTitle, title: form.title || card.result.formTitle || '表单' }
        this.pending = { formKey: card.result.formKey, formTitle: card.result.formTitle, values: values, at: Date.now() }
        this.$message.info('识别结果已就绪，请先打开「' + (card.result.formTitle || '目标表单') + '」或点击跳转回填')
        return
      }
      card.pendingGuide = null
      card.appliedToForm = true
      this.writeIntoForm(form, values)
      if (this.batchData && this.batchData.applied.indexOf(this.batchIndex) < 0) {
        this.batchData.applied.push(this.batchIndex)
      }
    },
    // ------------------- 详细数据填报弹窗 -------------------
    detailTagType(state) {
      if (state === 'ok') return 'success'
      if (state === 'check') return 'warning'
      if (state === 'skip') return 'info'
      if (state === 'missing') return 'info'
      return 'danger'
    },
    detailStateText(state) {
      if (state === 'ok') return '将填入'
      if (state === 'check') return '待确认'
      if (state === 'skip') return '已有值·不覆盖'
      if (state === 'rejected') return '校验未通过'
      if (state === 'missing') return '未识别'
      return '不可填'
    },
    detailTextOf(value) {
      if (value === undefined || value === null) return ''
      if (Array.isArray(value)) {
        try { return JSON.stringify(value, null, 2) } catch (e) { return this.formatValue(value) }
      }
      if (typeof value === 'object') {
        if (value.name) return String(value.name)
        if (value.label) return String(value.label)
        try { return JSON.stringify(value) } catch (e) { return String(value) }
      }
      return String(value)
    },
    buildDetailRows(msg) {
      const result = (msg && msg.result) || {}
      const fields = result.fields || {}
      const labels = result.labels || {}
      const rows = []
      Object.keys(fields).forEach(prop => {
        const meta = this.fieldMeta(prop)
        const text = labels[prop] && typeof labels[prop] === 'string' ? labels[prop] : this.detailTextOf(fields[prop])
        rows.push({
          key: 'f-' + prop, prop: prop, label: (meta && meta.label) || prop,
          text: text, originalText: text, value: fields[prop],
          state: 'ok', checked: true, disabled: false,
          multiline: !!(meta && meta.blankRow) || text.length > 40
        })
      })
      ;(result.lowConfidence || []).forEach((item, i) => {
        const prop = item.field || item.prop
        if (fields[prop] !== undefined) return
        const text = this.detailTextOf(item.value)
        rows.push({
          key: 'l-' + prop + '-' + i, prop: prop, label: item.label || prop,
          text: text, originalText: text, value: item.value,
          state: 'check', checked: false, disabled: false,
          confidence: item.confidence, reason: item.reason || '置信度不足，请核对后勾选采用', multiline: false
        })
      })
      ;(result.rejected || []).forEach((item, i) => {
        rows.push({
          key: 'r-' + (item.field || i) + '-' + i, prop: item.field,
          label: item.label || item.field || '字段', text: this.detailTextOf(item.value),
          originalText: '', state: 'rejected', checked: false, disabled: true,
          confidence: item.confidence, reason: item.reason || '校验未通过', multiline: false
        })
      })
      ;(result.skipped || []).forEach((item, i) => {
        rows.push({
          key: 's-' + (item.field || i) + '-' + i, prop: item.field,
          label: item.label || item.field || '字段', text: this.detailTextOf(item.value),
          originalText: '', state: 'skip', checked: false, disabled: true,
          reason: '表单已有值，不覆盖', multiline: false
        })
      })
      ;(result.missing || []).forEach((item, i) => {
        const isStr = typeof item === 'string'
        rows.push({
          key: 'm-' + i, prop: isStr ? item : (item.field || item.prop),
          label: isStr ? item : (item.label || item.field), text: '', originalText: '',
          state: 'missing', checked: false, disabled: true,
          reason: '未识别，请补充描述或手工填写', multiline: false
        })
      })
      ;(result.ambiguousFields || []).forEach((item, i) => {
        const prop = item.field || item.prop
        if (fields[prop] !== undefined) return
        rows.push({
          key: 'a-' + prop + '-' + i, prop: prop, label: item.label || prop,
          text: '', originalText: '', value: undefined,
          state: 'check', checked: false, disabled: false,
          reason: item.hint || '存在多个候选，请点选一个',
          options: item.options || [], optionValues: item.optionValues || [],
          multiline: false
        })
      })
      return rows
    },
    openDetail(msg) {
      const card = msg || this.activeResultMsg()
      if (!card || !card.result) return
      this.detailMsgId = card.id
      this.detailRows = this.buildDetailRows(card)
      this.detailOpen = true
    },
    closeDetail() {
      this.detailOpen = false
      this.detailMsgId = null
      this.detailRows = []
    },
    pickDetailOption(row, oi) {
      const opt = (row.options || [])[oi]
      if (opt === undefined) return
      row.text = opt
      row.originalText = opt
      const vals = row.optionValues || []
      row.value = (oi < vals.length && vals[oi] !== undefined) ? vals[oi] : opt
      row.checked = true
    },
    confirmDetail() {
      const card = this.detailMsg
      if (!card || !card.result) return this.closeDetail()
      const values = {}
      this.detailRows.forEach(row => {
        if (row.disabled || !row.checked || !row.prop) return
        const value = row.text !== row.originalText ? row.text : row.value
        if (value === undefined || value === null || value === '') return
        values[row.prop] = value
      })
      if (!Object.keys(values).length) {
        this.$message.warning('请至少勾选一项要填入的字段')
        return
      }
      const next = Object.assign({}, card.result.fields || {}, values)
      card.result = Object.assign({}, card.result, { fields: next })
      this.closeDetail()
      this.confirmApply(card)
    },
    discardPreview(msg) {
      const card = msg || this.activeResultMsg()
      if (card) card.previewPending = false
      this.pushAssistantText('已放弃本次预览，表单内容未做任何修改。', 'normal')
    },
    applyCandidateToForm(card, prop, value, label) {
      if (!prop || value === undefined || value === null || value === '') return
      const next = Object.assign({}, card.result.fields || {}, { [prop]: value })
      card.result = Object.assign({}, card.result, { fields: next })
      // 若卡片已确认落表，同步局部写值（用户显式点击采用视为明确意图）
      if (card.appliedToForm) {
        const form = getForm(card.result.formKey)
        if (form && form.isOpen()) form.setRevision([{ kind: 'field', prop: prop, value: value }])
      }
      if (label) this.$message.success('已采用「' + label + '」候选值')
    },
    applyFieldCandidate(card, item, option, optionIndex) {
      const prop = item.field || item.prop
      const vals = item.optionValues || []
      let value = (optionIndex >= 0 && optionIndex < vals.length && vals[optionIndex] !== undefined) ? vals[optionIndex] : option
      // 若会话仍开着且处于追问阶段，优先走 resume 以保留多轮状态
      if (this.sessionId && this.question && !this.sessionClosed) {
        this.chooseOption({ prop: prop, label: item.label, type: item.type, optionValues: item.optionValues, optionExtras: item.optionExtras }, option, optionIndex)
        return
      }
      if (value && typeof value === 'object' && 'value' in value) value = value.value
      this.applyCandidateToForm(card, prop, value, item.label)
    },
    writeIntoForm(form, values) {
      const outcome = form.setValues(values || {})
      if (outcome && outcome.applied && outcome.applied.length) form.highlight(outcome.applied)
      const applied = outcome && outcome.applied ? outcome.applied.length : 0
      const skipped = outcome && outcome.skipped ? outcome.skipped.length : 0
      if (!applied && !skipped) {
        this.$message.info('没有可回填的空白字段（已有值不覆盖）')
        return
      }
      this.$message.success('已自动填写 ' + applied + ' 个字段' + (skipped ? '，跳过 ' + skipped + ' 个（已有值）' : '') + '，请核对后保存')
    },
    gotoAndApply(msg) {
      const targetKey = (msg.pendingGuide && msg.pendingGuide.formKey) || (msg.result && msg.result.formKey)
      const values = (msg.result && msg.result.fields) || {}
      if (!targetKey) return
      const finish = () => {
        let waited = 0
        const timer = setInterval(() => {
          const form = getForm(targetKey)
          waited += 120
          if (form) {
            clearInterval(timer)
            form.open()
            this.$nextTick(() => {
              setTimeout(() => {
                this.writeIntoForm(form, values)
                msg.pendingGuide = null
                msg.previewPending = false
                msg.appliedToForm = true
              }, 300)
            })
            return
          }
          if (waited > 5000) {
            clearInterval(timer)
            this.$message.warning('未找到该表单页面，请手动打开后点击「填入表单」')
          }
        }, 120)
      }
      const existing = getForm(targetKey)
      const routePath = (existing && existing.routePath) || (msg.result && msg.result.routePath) || ''
      if (routePath && this.$route.path !== routePath && this.$route.path.indexOf(routePath) !== 0) {
        const ret = this.$router.push(routePath)
        if (ret && typeof ret.then === 'function') ret.then(finish).catch(() => finish())
        else setTimeout(finish, 320)
      } else {
        finish()
      }
      this.clearPendingTimer()
      this.pendingTimer = setTimeout(() => this.clearPendingTimer(), PENDING_TTL)
    },
    clearPendingTimer() {
      if (this.pendingTimer) { clearTimeout(this.pendingTimer); this.pendingTimer = null }
    },

    // ------------------- 拍照识别（FR14） -------------------
    async uploadPhoto(option) {
      const file = option && option.file
      if (!file || !this.noticeAccepted) return
      if (!/^image\/(jpeg|jpg|png|webp)$/.test(file.type || '')) {
        this.$message.warning('只支持 jpg / png / webp 图片')
        return
      }
      if (file.size > 8 * 1024 * 1024) {
        this.$message.warning('图片不能超过 8MB')
        return
      }
      if (this.ocrCount >= 10 && this.sessionId) {
        this.$message.warning('本会话最多上传 10 张图片，请点击「新会话」后再传')
        return
      }
      const form = getOpenForm()
      const formKey = this.targetFormKey || (form && form.formKey) || this.resolvedFormKey || 'driver'
      const uploadData = new FormData()
      uploadData.append('file', file)
      const ocrData = new FormData()
      ocrData.append('file', file)
      this.ocrLoading = true
      try {
        // 1) 先走通用上传通道拿 URL（附件回填与 OCR 解耦，OCR 挂了 URL 也不丢）
        const uploadRes = await uploadAssistantFile(uploadData)
        const url = uploadRes && (uploadRes.url || (uploadRes.data && uploadRes.data.url))
        if (!url) throw new Error('上传接口未返回图片地址')
        this.messagesImageBubble(url, file.name || '照片')
        if (this.sessionId) this.ocrCount += 1

        // 2) 附件回填 + OCR 字段抽取（两条链路互不阻断）
        let attachmentData = null
        try {
          const attPayload = { formKey: formKey, url: url }
          if (this.selectedAttachProp) attPayload.field = this.selectedAttachProp
          const attRes = await assistantAttachment(attPayload)
          attachmentData = attRes.data || null
        } catch (e) { attachmentData = null }

        let ocrResult = null
        let ocrFailed = false
        try {
          const ocrRes = await assistantOcr(ocrData, formKey, this.sessionId, this.selectedAttachProp || undefined)
          ocrResult = ocrRes.data || null
        } catch (e) {
          ocrFailed = true
        }

        if (!attachmentData && !ocrResult) {
          this.pushAssistantText('照片已上传成功，但文字识别暂不可用，您可以在表单附件栏手动选择该文件或重新拍照。', 'warn')
          this.$message.warning('照片已上传，文字识别暂不可用')
          return
        }
        const base = ocrResult || attachmentData
        const mergedFields = Object.assign({}, (base && base.fields) || {}, (attachmentData && attachmentData.fields) || {})
        const attachFieldKeys = attachmentData && attachmentData.fields ? Object.keys(attachmentData.fields) : []
        const data = Object.assign({}, base, {
          fields: mergedFields,
          labels: Object.assign({}, (base && base.labels) || {}, (attachmentData && attachmentData.labels) || {}),
          confidence: Object.assign({}, (base && base.confidence) || {}, (attachmentData && attachmentData.confidence) || {}),
          attachments: ((base && base.attachments) || []).filter(item => attachFieldKeys.indexOf(item.field) < 0),
          message: (ocrFailed ? '照片已上传为附件，文字识别暂不可用；' : '') + ((base && base.message) || '识别完成，请核对预览')
        })
        this.resolvedFormKey = data.formKey || formKey
        // 首次或未确认落表 → 先预览，用户点「填入表单」后落表；已落表过的会话补拍新证件 → 自动填空同步
        const activeCard = this.activeResultMsg()
        if (activeCard && activeCard.appliedToForm) {
          data.fields = Object.assign({}, activeCard.result.fields || {}, data.fields)
          this.showResultCard(data, false)
          const targetForm = getForm(formKey)
          if (targetForm && targetForm.isOpen()) {
            this.writeIntoForm(targetForm, mergedFields)
            const lastCard = this.activeResultMsg()
            if (lastCard) lastCard.appliedToForm = true
          }
          this.$message.success('新照片已识别并同步到空白字段')
        } else {
          this.showResultCard(data, true)
          if (ocrFailed) {
            this.$message.warning('照片已作为附件保留并进入预览，文字识别降级，请核对')
          } else if ((data.needsConfirm || []).length) {
            this.$message.info('部分敏感字段建议核对后再保存')
          }
        }
      } catch (e) {
        this.pushAssistantText('照片上传失败（可能是网络或图片大小问题），请重试或手工上传。', 'warn')
        this.$message.error(this.errMessage(e, '照片上传失败，请重试'))
      } finally {
        this.ocrLoading = false
      }
    },
    messagesImageBubble(url, name) {
      this.pushMsg({ role: 'user', kind: 'image', url: url, name: name })
    },
    onDropFile(event) {
      const files = event.dataTransfer && event.dataTransfer.files
      if (!files || !files.length) return
      if (files.length > 1) this.$message.warning('一次处理一张图片，请逐张上传')
      this.uploadPhoto({ file: files[0] })
    },

    // ------------------- 批量模式（保留并打磨） -------------------
    submitBatch(value) {
      this.loading = true
      this.pushMsg({ role: 'user', kind: 'text', text: value })
      assistantBatch({ text: value, currentValues: {}, requestId: this.uuid() })
        .then(res => {
          const data = res.data || {}
          const records = data.records || []
          this.batchData = {
            total: data.total || records.length,
            crossForm: !!data.crossForm,
            message: data.message || '',
            records: records,
            applied: []
          }
          this.batchIndex = 0
          if (!records.length) {
            this.pushAssistantText(data.message || '未识别到可填写的记录', 'warn')
            return
          }
          this.pushAssistantText(this.batchData.message || ('识别出 ' + records.length + ' 条记录，请逐条预览并点「填入表单」'), 'normal')
          this.previewBatchItem(0)
        })
        .catch(err => {
          this.$message.warning(this.errMessage(err, '批量识别失败，请检查后重试'))
        })
        .finally(() => { this.loading = false })
    },
    previewBatchItem(index) {
      if (!this.batchData) return
      const rec = this.batchData.records[index]
      if (!rec || !rec.fill) return
      this.batchIndex = index
      this.resolvedFormKey = rec.fill.formKey || ''
      this.showResultCard(Object.assign({}, rec.fill), true)
    },
    nextBatch() {
      if (!this.batchData) return
      const total = this.batchData.records.length
      for (let step = 1; step <= total; step++) {
        const idx = (this.batchIndex + step) % total
        if (this.batchData.applied.indexOf(idx) < 0) { this.previewBatchItem(idx); return }
      }
      this.$message.info('所有条目都已处理过')
    },
    batchFormTitle(rec) {
      const fill = rec.fill || {}
      if (fill.formTitle) return fill.formTitle
      const form = getForm(fill.formKey)
      return form ? form.title : (fill.formKey || '未知表单')
    },
    batchRecordSummary(rec) {
      const fill = rec.fill || {}
      const keys = Object.keys(fill.fields || {})
      if (!keys.length) return fill.message || '无可填字段'
      const first = (fill.labels && fill.labels[keys[0]]) || fill.fields[keys[0]]
      return String(first) + ' 等 ' + keys.length + ' 个字段'
    },
    uuid() {
      return 'req-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10)
    }
  }
}
</script>

<style>
.assistant-filled .el-input__inner,
.assistant-filled .el-textarea__inner {
  background-color: #f0f9eb !important;
  border-color: #67c23a !important;
  transition: all 0.3s;
}
</style>

<style scoped>
.tms-assistant { position: relative; z-index: 3006; }
.assistant-fab {
  position: fixed; right: 24px; bottom: 24px; width: 62px; height: 62px; border-radius: 50%;
  background: linear-gradient(135deg, #2b7de1, #6a5cf5); color: #fff;
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  font-size: 11px; cursor: pointer; z-index: 3006;
  box-shadow: 0 8px 22px rgba(43, 125, 225, 0.38); transition: all 0.2s;
}
.assistant-fab i { font-size: 22px; margin-bottom: 3px; }
.assistant-fab:hover { transform: translateY(-2px); box-shadow: 0 10px 26px rgba(43, 125, 225, 0.5); }
.assistant-fab.is-active { background: linear-gradient(135deg, #6a5cf5, #2b7de1); }
.fab-dot { position: absolute; top: 4px; right: 4px; width: 9px; height: 9px; border-radius: 50%; background: #67c23a; border: 2px solid #fff; }

.assistant-panel {
  position: fixed; right: 24px; bottom: 96px; z-index: 3010;
  width: 392px; height: 600px; max-width: calc(100vw - 32px); max-height: calc(100vh - 116px);
  display: flex; flex-direction: column; overflow: hidden; border-radius: 16px;
  background: #f7f9fc;
  box-shadow: 0 18px 48px rgba(31, 45, 61, 0.22), 0 0 0 1px rgba(43, 125, 225, 0.08);
}
.assistant-pop-enter-active, .assistant-pop-leave-active { transition: opacity 0.18s ease, transform 0.18s ease; }
.assistant-pop-enter, .assistant-pop-leave-to { opacity: 0; transform: translateY(12px) scale(0.98); }

.detail-pop {
  position: fixed; right: 432px; bottom: 96px; z-index: 3011;
  width: 460px; height: 600px; max-width: calc(100vw - 470px); max-height: calc(100vh - 116px);
  display: flex; flex-direction: column; overflow: hidden; border-radius: 16px;
  background: #fff; border: 1px solid #e6ecf7;
  box-shadow: 0 18px 48px rgba(31, 45, 61, 0.22);
}
.detail-head { display: flex; align-items: center; justify-content: space-between; padding: 12px 14px; border-bottom: 1px solid #eef0f5; background: linear-gradient(135deg, #eef5ff, #f6f3ff); }
.detail-title { display: flex; align-items: center; gap: 6px; font-size: 14px; font-weight: 600; color: #1f2d3d; }
.detail-title em { font-style: normal; font-size: 11px; font-weight: 400; color: #909399; margin-left: 4px; }
.detail-tip { padding: 8px 14px; font-size: 11px; line-height: 1.55; color: #909399; background: #f7f9fc; border-bottom: 1px solid #f0f2f5; }
.detail-body { flex: 1; overflow-y: auto; padding: 6px 12px 10px; }
.detail-row { display: flex; gap: 8px; padding: 8px 4px; border-bottom: 1px dashed #eef0f5; }
.detail-row.is-rejected, .detail-row.is-skip, .detail-row.is-missing { opacity: 0.78; }
.detail-check { padding-top: 2px; }
.detail-main { flex: 1; min-width: 0; }
.detail-label { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; font-size: 12px; flex-wrap: wrap; }
.dl-name { font-weight: 600; color: #303133; }
.dl-conf { font-size: 11px; color: #909399; }
.detail-readonly { font-size: 12px; color: #606266; background: #f8f9fb; border: 1px solid #ebeef5; border-radius: 4px; padding: 4px 8px; word-break: break-all; }
.detail-reason { font-size: 11px; color: #e6a23c; margin-top: 4px; line-height: 1.5; }
.detail-options { margin-top: 5px; display: flex; flex-wrap: wrap; gap: 5px; }
.detail-foot { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-top: 1px solid #eef0f5; background: #fff; }
.detail-count { font-size: 12px; color: #909399; }
.detail-actions { margin-left: auto; display: flex; gap: 6px; }
.detail-empty { text-align: center; color: #909399; font-size: 12px; padding: 30px 0; }

.assistant-wrap { display: flex; flex-direction: column; height: 100%; background: #f7f9fc; }
.assistant-header {
  display: flex; align-items: center; justify-content: space-between; padding: 12px 14px;
  background: linear-gradient(135deg, #eef5ff, #f6f3ff); border-bottom: 1px solid #e6ecf7;
}
.assistant-title { display: flex; align-items: center; gap: 10px; }
.title-icon {
  width: 34px; height: 34px; border-radius: 10px; background: linear-gradient(135deg, #2b7de1, #6a5cf5);
  color: #fff; display: flex; align-items: center; justify-content: center; font-size: 18px;
}
.title-main { font-size: 15px; font-weight: 600; color: #1f2d3d; }
.title-sub { font-size: 11px; color: #8492a6; margin-top: 1px; }
.header-btns { display: flex; align-items: center; gap: 4px; }

.assistant-top { padding: 8px 10px 0; background: #fff; border-bottom: 1px solid #eef0f5; }
.assistant-notice { margin-bottom: 8px; }
.notice-text { font-size: 12px; line-height: 1.6; margin: 4px 0 8px; }

.context-bar { display: flex; align-items: center; gap: 6px; font-size: 12px; color: #606266; margin-bottom: 6px; flex-wrap: wrap; }
.ctx-text { white-space: nowrap; }
.ctx-select { width: 120px; }
.ctx-attach-select { width: 130px; }

.session-bar {
  margin: 4px 0 8px; padding: 6px 10px; border-radius: 8px; background: #eef5ff; color: #2b7de1; font-size: 12px;
}
.session-bar.is-urgent { background: #fdf6ec; color: #e6a23c; }
.session-bar__row { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.session-bar__sub { margin-top: 3px; font-size: 11px; opacity: 0.9; }
.session-bar__sub a { cursor: pointer; text-decoration: underline; }

.input-box { padding-bottom: 8px; }
.input-tools { display: flex; justify-content: space-between; align-items: center; margin-top: 6px; }
.batch-check { margin: 0; font-size: 12px; }
.send-btns { display: flex; align-items: center; gap: 8px; }
.send-btns .el-upload { display: block; }

.chat-stream { flex: 1; overflow-y: auto; padding: 10px 10px 18px; }
.chat-empty { text-align: center; padding: 18px 6px; color: #909399; }
.empty-hero {
  width: 52px; height: 52px; border-radius: 50%; margin: 0 auto 10px;
  background: #eef5ff; color: #2b7de1; font-size: 26px; display: flex; align-items: center; justify-content: center;
}
.empty-title { font-size: 14px; font-weight: 600; color: #303133; }
.empty-sub { font-size: 12px; margin: 6px 0 14px; }
.example-list { display: flex; flex-direction: column; gap: 8px; align-items: stretch; }
.example-chip {
  text-align: left; background: #fff; border: 1px solid #e8eef8; border-radius: 8px; padding: 8px 10px;
  font-size: 12px; color: #4a5b7c; cursor: pointer; transition: all 0.2s;
}
.example-chip:hover { border-color: #2b7de1; background: #f4f8ff; }

.feed-item { margin-bottom: 10px; }
.bubble-row { display: flex; }
.bubble-row.is-user { justify-content: flex-end; }
.bubble { max-width: 92%; padding: 8px 11px; border-radius: 10px; font-size: 13px; line-height: 1.55; word-break: break-word; }
.bubble-user { background: #2b7de1; color: #fff; border-bottom-right-radius: 2px; }
.bubble-normal { background: #fff; color: #303133; border-bottom-left-radius: 2px; box-shadow: 0 1px 3px rgba(0,0,0,0.04); }
.bubble-warn { background: #fdf6ec; color: #b88230; border: 1px solid #faecd8; }
.bubble-success { background: #f0f9eb; color: #529b2e; border: 1px solid #e1f3d8; }

.bubble-user-img { max-width: 70%; background: #fff; border-radius: 10px; padding: 6px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }
.bubble-user-img .el-image { width: 160px; height: 120px; border-radius: 6px; display: block; }
.bubble-user-img span { display: block; font-size: 11px; color: #909399; margin-top: 4px; }

.card { width: 100%; background: #fff; border: 1px solid #e6ecf7; border-radius: 10px; padding: 10px 11px; box-shadow: 0 2px 6px rgba(31,45,61,0.03); }
.card.is-resolved { opacity: 0.72; }
.card-title { font-size: 13px; font-weight: 600; color: #1f2d3d; margin-bottom: 8px; display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }
.chip-wrap { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 4px; }
.click-tag { cursor: pointer; }
.field-block { margin-top: 8px; }
.field-label { font-size: 12px; color: #606266; margin-bottom: 5px; font-weight: 600; }
.field-reason { color: #e6a23c; font-weight: 400; }
.cand-value-list { display: flex; flex-direction: column; gap: 5px; }
.cand-value-item { padding: 7px 9px; border: 1px solid #e8eef8; border-radius: 7px; cursor: pointer; background: #fbfcfe; transition: all 0.2s; }
.cand-value-item:hover { border-color: #2b7de1; background: #f0f7ff; }
.cv-label { font-size: 12px; color: #2b7de1; font-weight: 500; }
.cv-extra { font-size: 11px; color: #909399; margin-top: 2px; }
.suggest-row { display: flex; align-items: center; justify-content: space-between; background: #fffaf2; border-radius: 6px; padding: 6px 8px; }
.suggest-value { font-size: 13px; color: #303133; font-weight: 500; }
.confirm-all-btn { margin-top: 8px; }
.card-foot-tip { font-size: 11px; color: #909399; margin-top: 8px; }

.cand-row { display: flex; align-items: center; justify-content: space-between; padding: 8px 10px; border: 1px solid #ebeef5; border-radius: 8px; margin-bottom: 6px; cursor: pointer; transition: all 0.2s; }
.cand-row:hover:not(.is-disabled) { border-color: #2b7de1; background: #f2f7ff; }
.cand-row.is-disabled { opacity: 0.55; cursor: default; }
.cand-name { font-size: 13px; font-weight: 600; color: #303133; }
.cand-reason { font-size: 11px; color: #909399; margin-top: 2px; }

.result-summary { border-radius: 6px; padding: 7px 9px; font-size: 12px; line-height: 1.55; margin-bottom: 8px; }
.result-summary.is-ok { background: #f0f9eb; color: #529b2e; }
.result-summary.is-warn { background: #fdf6ec; color: #b88230; }
.degrade-tip { font-size: 11px; opacity: 0.85; }
.preview-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-bottom: 6px; }
.action-hint { font-size: 11px; color: #909399; }
.applied-tip { font-size: 12px; color: #67c23a; }
.pending-guide { display: flex; align-items: center; justify-content: space-between; background: #f4f8ff; border-radius: 6px; padding: 6px 8px; font-size: 12px; color: #4a5b7c; margin: 6px 0; }

.field-list { margin-top: 8px; border-top: 1px dashed #eef0f5; padding-top: 6px; }
.sub-title { font-size: 12px; color: #606266; font-weight: 600; margin-bottom: 5px; }
.filled-row { display: flex; justify-content: space-between; align-items: center; font-size: 12px; padding: 4px 0; border-bottom: 1px solid #fafbfd; gap: 8px; }
.fr-label { color: #909399; flex-shrink: 0; }
.fr-value { color: #303133; text-align: right; word-break: break-all; display: flex; align-items: center; gap: 6px; }
.att-thumb { width: 42px; height: 32px; border-radius: 4px; }
.att-name { font-size: 11px; color: #2b7de1; }
.issue-row { font-size: 12px; line-height: 1.6; }
.issue-row.is-warn { color: #b88230; }
.issue-row.is-danger { color: #f56c6c; }
.warn-text { color: #e6a23c; }
.danger-text { color: #f56c6c; }
.conf-pct { color: #909399; font-size: 11px; }
.result-meta { display: flex; flex-wrap: wrap; gap: 10px; font-size: 11px; color: #b0b6c3; margin-top: 8px; }

.batch-panel { background: #fff; border: 1px solid #e6ecf7; border-radius: 10px; padding: 10px; margin-top: 6px; }
.batch-head { display: flex; justify-content: space-between; align-items: center; font-size: 12px; margin-bottom: 4px; }
.batch-msg { font-size: 11px; color: #909399; margin-bottom: 6px; }
.batch-row { display: flex; align-items: center; gap: 6px; border: 1px solid #eef0f5; border-radius: 6px; padding: 5px 7px; margin-bottom: 4px; font-size: 12px; cursor: pointer; }
.batch-row.is-current { border-color: #2b7de1; background: #f2f7ff; }
.batch-row.is-done { background: #f5f7fa; color: #909399; }
.b-idx { font-weight: 600; }
.b-form { color: #606266; white-space: nowrap; }
.b-hint { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #909399; }
.loading-row { text-align: center; color: #2b7de1; font-size: 12px; padding: 8px 0; }
</style>
