<template>
  <section class="app-main">
    <div v-if="pageMeta" class="tms-page-head">
      <div class="tms-page-head__lead">
        <span class="tms-page-head__eyebrow">TMS · {{ pageMeta.en }}</span>
        <h1>{{ pageMeta.title }}</h1>
        <p>{{ pageMeta.desc }}</p>
      </div>
      <span class="tms-page-head__side">运输调度已接入</span>
    </div>
    <transition name="fade-transform" mode="out-in">
      <keep-alive :include="cachedViews">
        <router-view v-if="!$route.meta.link" :key="key" />
      </keep-alive>
    </transition>
    <iframe-toggle />
    <copyright />
  </section>
</template>

<script>
import copyright from "./Copyright/index"
import iframeToggle from "./IframeToggle/index"

// TMS 各页面的标题区：只补充说明，不改变任何原有功能与操作位置
const TMS_PAGE_META = {
  '/tms/carrier': { title: '承运商管理', en: 'CARRIERS', desc: '维护承运商档案、合作状态与服务能力' },
  '/tms/driver': { title: '司机管理', en: 'DRIVERS', desc: '维护司机档案、证件与当前可用状态' },
  '/tms/vehicle': { title: '车辆管理', en: 'VEHICLES', desc: '登记车辆信息、载重与年检状态' },
  '/tms/order': { title: '订单管理', en: 'ORDERS', desc: '查看客户订单与配载进度，完成调度闭环' },
  '/tms/shipment': { title: '运单管理', en: 'SHIPMENTS', desc: '统一管理运输任务、派车、发车与签收' },
  '/tms/shipment-create': { title: '新建运单', en: 'NEW SHIPMENT', desc: '选择承运商与订单明细，生成新的运输任务' },
  '/tms/shipment-detail': { title: '运单详情', en: 'SHIPMENT DETAIL', desc: '查看运单全生命周期与回单凭证' },
  '/tms/pod': { title: '磅单审核', en: 'POD REVIEW', desc: '审核签收回单与磅单，确认履约结果' },
  '/tms/form-schema': { title: '表单 Schema', en: 'FORM SCHEMA', desc: '零代码配置业务表单，发布后即时生效' }
}

export default {
  name: 'AppMain',
  components: { iframeToggle, copyright },
  computed: {
    cachedViews() {
      return this.$store.state.tagsView.cachedViews
    },
    key() {
      return this.$route.path
    },
    pageMeta() {
      const path = (this.$route.path || '').replace(/\/+$/, '')
      return TMS_PAGE_META[path] || null
    }
  },
  watch: {
    $route() {
      this.addIframe()
    }
  },
  mounted() {
    this.addIframe()
  },
  methods: {
    addIframe() {
      const { name } = this.$route
      if (name && this.$route.meta.link) {
        this.$store.dispatch('tagsView/addIframeView', this.$route)
      }
    }
  }
}
</script>

<style lang="scss" scoped>
.app-main {
  /* 50= navbar  50  */
  min-height: calc(100vh - 50px);
  width: 100%;
  position: relative;
  overflow: hidden;
}

.app-main:has(.copyright) {
  padding-bottom: 36px;
}

.fixed-header + .app-main {
  padding-top: 50px;
}

.hasTagsView {
  .app-main {
    /* 84 = navbar + tags-view = 50 + 34 */
    min-height: calc(100vh - 84px);
  }

  .fixed-header + .app-main {
    padding-top: 84px;
  }
}
</style>

<style lang="scss">
// fix css style bug in open el-dialog
.el-popup-parent--hidden {
  .fixed-header {
    padding-right: 6px;
  }
}

::-webkit-scrollbar {
  width: 6px;
  height: 6px;
}

::-webkit-scrollbar-track {
  background-color: #f1f1f1;
}

::-webkit-scrollbar-thumb {
  background-color: #c0c0c0;
  border-radius: 3px;
}
</style>
