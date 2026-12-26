<template>
  <div class="sidebar-logo-container" :class="{'collapse':collapse}">
    <transition name="sidebarLogoFade">
      <router-link v-if="collapse" key="collapse" class="sidebar-logo-link" to="/">
        <span class="tms-brand-mark" aria-hidden="true">T</span>
      </router-link>
      <router-link v-else key="expand" class="sidebar-logo-link" to="/">
        <span class="tms-brand-mark" aria-hidden="true">T</span>
        <span class="tms-brand-copy">
          <strong class="tms-brand-title">TMS <em>运输管理</em></strong>
          <small>TRANSPORT OPERATIONS</small>
        </span>
      </router-link>
    </transition>
  </div>
</template>

<script>
export default {
  name: 'SidebarLogo',
  props: {
    collapse: {
      type: Boolean,
      required: true
    }
  }
}
</script>

<style lang="scss" scoped>
.sidebarLogoFade-enter-active {
  transition: opacity 0.8s;
}

.sidebarLogoFade-enter,
.sidebarLogoFade-leave-to {
  opacity: 0;
}

.sidebar-logo-container {
  position: relative;
  width: 100%;
  height: 58px;
  text-align: left;
  overflow: hidden;
  background: transparent !important;

  .sidebar-logo-link {
    display: flex;
    align-items: center;
    height: 100%;
    width: 100%;
    padding: 0 18px;

    .tms-brand-mark {
      flex: none;
      display: grid;
      place-items: center;
      width: 30px;
      height: 30px;
      border-radius: 9px;
      color: #fff;
      font-family: "Segoe UI", Arial, sans-serif;
      font-size: 19px;
      font-weight: 800;
      letter-spacing: -1px;
      background: linear-gradient(135deg, #5b8ef2 0%, #2f63d9 100%);
      box-shadow: 0 6px 16px rgba(47, 99, 217, 0.32);
    }

    .tms-brand-copy {
      display: flex;
      flex-direction: column;
      margin-left: 10px;
      line-height: 1.15;
      white-space: nowrap;
    }

    .tms-brand-title {
      color: #fff;
      font-size: 14px;
      font-weight: 600;
      letter-spacing: 0.3px;

      em {
        font-style: normal;
        font-weight: 400;
        color: #c6d7ee;
        font-size: 13px;
      }
    }

    small {
      margin-top: 4px;
      color: #7793b6;
      font-size: 9px;
      letter-spacing: 1.4px;
    }
  }

  &.collapse {
    .sidebar-logo-link {
      justify-content: center;
      padding: 0;
    }

    .tms-brand-copy {
      display: none;
    }
  }
}
</style>
