<template>
  <div id="app">
    <router-view />
    <theme-picker />
    <tms-assistant v-if="assistantEnabled" />
    <tms-agent-workbench v-if="workbenchEnabled" />
  </div>
</template>

<script>
import ThemePicker from "@/components/ThemePicker"
import TmsAssistant from "@/components/TmsAssistant"
import TmsAgentWorkbench from "@/components/TmsAgentWorkbench"
import { mapGetters } from "vuex"

export default {
  name: "App",
  components: { ThemePicker, TmsAssistant, TmsAgentWorkbench },
  computed: {
    ...mapGetters(["token", "permissions"]),
    // 只在登录后、并且具备对应权限时才挂载入口
    assistantEnabled() {
      const permissions = this.permissions || []
      return !!this.token && (permissions.includes('*:*:*') || permissions.includes('tms:assistant:fill'))
    },
    workbenchEnabled() {
      const permissions = this.permissions || []
      return !!this.token && (permissions.includes('*:*:*') || permissions.includes('tms:agent:use'))
    }
  }
}
</script>
<style scoped>
#app .theme-picker {
  display: none;
}
</style>
