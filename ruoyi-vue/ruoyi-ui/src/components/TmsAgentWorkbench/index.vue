<template>
  <div class="tms-agent-workbench">
    <!-- 悬浮入口：固定右上角（AI 填报按钮下方一列） -->
    <div
      class="agent-fab"
      :class="{ 'is-active': dialogOpen }"
      title="TMS 智能调度工作台"
      @click="open"
    >
      <i class="el-icon-cpu"></i>
      <span>AI 调度</span>
    </div>

    <el-dialog
      :visible.sync="dialogOpen"
      :fullscreen="fullscreen"
      :append-to-body="true"
      :close-on-click-modal="false"
      :close-on-press-escape="!fullscreen"
      width="96%"
      top="3vh"
      custom-class="tms-agent-dialog"
      @opened="onOpened"
      @closed="onClosed"
    >
      <div slot="title" class="agent-dialog__head">
        <span class="agent-dialog__logo"><i class="el-icon-cpu"></i></span>
        <span class="agent-dialog__title">TMS 智能调度工作台</span>
        <span class="agent-dialog__tag">DeepSeek Harness Agent 内核</span>
        <span class="agent-dialog__spacer"></span>
        <el-button type="text" class="agent-dialog__btn" @click="toggleFullscreen">
          <i :class="fullscreen ? 'el-icon-close-notification' : 'el-icon-full-screen'"></i>
          {{ fullscreen ? '退出全屏' : '全屏' }}
        </el-button>
        <el-button type="text" class="agent-dialog__btn" @click="openExternal">
          <i class="el-icon-top-right"></i>
          新窗口
        </el-button>
      </div>

      <div class="agent-dialog__body">
        <iframe
          v-if="everOpened"
          ref="frame"
          :src="src"
          class="agent-dialog__frame"
          title="TMS 智能调度工作台"
          allow="clipboard-write"
        ></iframe>
        <div v-else class="agent-dialog__loading">正在加载工作台…</div>
      </div>
    </el-dialog>
  </div>
</template>

<script>
export default {
  name: 'TmsAgentWorkbench',
  data() {
    return {
      dialogOpen: false,
      fullscreen: false,
      everOpened: false
    }
  },
  computed: {
    // 工作台地址：默认与本页同主机 8100 端口；可用 VUE_APP_WORKBENCH_URL 覆盖（如 Nginx 反代的 /agent/）
    src() {
      let base = process.env.VUE_APP_WORKBENCH_URL
      if (!base) {
        base = window.location.protocol + '//' + window.location.hostname + ':8100'
      }
      return base.replace(/\/+$/, '') + '/?embed=1'
    }
  },
  methods: {
    open() {
      this.everOpened = true
      this.dialogOpen = true
      document.body.classList.add('tms-agent-dialog-open')
    },
    onOpened() {
      // 打开后把焦点还给对话框，ESC 可关闭
      this.$nextTick(() => {
        this.$refs.frame && this.$refs.frame.focus()
      })
    },
    onClosed() {
      this.fullscreen = false
      document.body.classList.remove('tms-agent-dialog-open')
    },
    toggleFullscreen() {
      this.fullscreen = !this.fullscreen
    },
    openExternal() {
      window.open(this.src, '_blank', 'noopener')
    }
  },
  beforeDestroy() {
    document.body.classList.remove('tms-agent-dialog-open')
  }
}
</script>

<style scoped>
.tms-agent-workbench {
  position: relative;
  z-index: 3005;
}
.agent-fab {
  position: fixed;
  /* 在已有「AI 填报」悬浮球（top:84）下方，常驻布局不会压住表格操作列 */
  right: 24px;
  top: 156px;
  width: 60px;
  height: 60px;
  border-radius: 50%;
  background: linear-gradient(135deg, #2f63d9, #2450b3);
  color: #fff;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  line-height: 1.1;
  cursor: pointer;
  box-shadow: 0 6px 18px rgba(47, 99, 217, 0.42);
  /* 高于 el-dialog 遮罩，页面有弹窗时仍可点开工作台 */
  z-index: 3006;
  transition: transform 0.2s, box-shadow 0.2s;
}
.agent-fab i {
  font-size: 20px;
  margin-bottom: 2px;
}
.agent-fab:hover {
  transform: translateY(-2px);
  box-shadow: 0 10px 22px rgba(47, 99, 217, 0.5);
}
.agent-fab.is-active {
  background: linear-gradient(135deg, #2f63d9, #2450b3);
}
</style>

<style>
/* el-dialog 是 append-to-body 的，不能用 scoped，这里按自定义类名限定 */
body.tms-agent-dialog-open .assistant-fab,
body.tms-agent-dialog-open .agent-fab {
  display: none !important;
}
.tms-agent-dialog {
  background: #ffffff !important;
  border: 1px solid rgba(47, 99, 217, 0.28);
  border-radius: 14px;
  box-shadow: 0 24px 70px rgba(0, 0, 0, 0.6) !important;
  overflow: hidden;
  margin-bottom: 0 !important;
}
.tms-agent-dialog .el-dialog__header {
  padding: 10px 14px 10px 16px;
  background: linear-gradient(90deg, #f4f8ff, #eef4ff);
  border-bottom: 1px solid rgba(148, 163, 184, 0.16);
  box-sizing: border-box;
}
.tms-agent-dialog .el-dialog__headerbtn {
  top: 15px;
  right: 12px;
  width: 28px;
  height: 28px;
  font-size: 18px;
}
.tms-agent-dialog .el-dialog__headerbtn .el-dialog__close {
  color: #7c8ca4;
}
.tms-agent-dialog .el-dialog__headerbtn .el-dialog__close:hover {
  color: #2f63d9;
}
.tms-agent-dialog .el-dialog__body {
  padding: 0;
  background: #f1f5fa;
}
.agent-dialog__head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding-right: 34px;
  min-height: 30px;
}
.agent-dialog__logo {
  width: 26px;
  height: 26px;
  border-radius: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #2f63d9;
  background: rgba(47, 99, 217, 0.12);
  border: 1px solid rgba(47, 99, 217, 0.25);
  font-size: 15px;
}
.agent-dialog__title {
  color: #172b46;
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.5px;
}
.agent-dialog__tag {
  font-size: 11px;
  color: #2f63d9;
  border: 1px solid rgba(47, 99, 217, 0.28);
  background: rgba(47, 99, 217, 0.08);
  border-radius: 999px;
  padding: 1px 9px;
  line-height: 18px;
  white-space: nowrap;
}
.agent-dialog__spacer {
  flex: 1;
}
.agent-dialog__btn {
  color: #7c8ca4 !important;
  font-size: 12px !important;
  padding: 4px 6px !important;
  margin-left: 2px !important;
}
.agent-dialog__btn:hover {
  color: #2f63d9 !important;
}
.agent-dialog__body {
  height: calc(100vh - 112px);
  min-height: 520px;
  overflow: hidden;
}
.agent-dialog__frame {
  display: block;
  width: 100%;
  height: 100%;
  border: 0;
  background: #f1f5fa;
}
.agent-dialog__loading {
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #7c8ca4;
  font-size: 13px;
}
.el-dialog.is-fullscreen.tms-agent-dialog .agent-dialog__body {
  height: calc(100vh - 52px);
}
@media (max-width: 768px) {
  .tms-agent-dialog {
    width: 100% !important;
    margin-top: 0 !important;
    border-radius: 0;
  }
  .agent-dialog__body {
    height: calc(100vh - 52px);
  }
}
</style>
