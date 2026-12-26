<template>
  <el-select
    :value="value"
    size="small"
    :placeholder="placeholder || defaultPlaceholder"
    clearable
    filterable
    remote
    allow-create
    :remote-method="search"
    :loading="loading"
    style="width: 100%"
    @change="onChange"
    @focus="onFocus"
  >
    <el-option v-for="item in options" :key="item.value" :label="item.label" :value="item.value"></el-option>
  </el-select>
</template>

<script>
import { assistantDatasource } from '@/api/tms/assistant'

export default {
  name: 'RegionSelect',
  props: {
    value: { type: String, default: '' },
    level: { type: String, default: 'province' },
    parent: { type: String, default: '' },
    placeholder: { type: String, default: '' }
  },
  data() {
    return { options: [], loading: false }
  },
  computed: {
    defaultPlaceholder() {
      return this.level === 'province' ? '选择省' : (this.level === 'city' ? '选择市' : '选择区/县')
    }
  },
  watch: {
    parent() {
      this.options = []
    },
    level() {
      this.options = []
      this.search('')
    }
  },
  created() {
    this.search('')
  },
  methods: {
    search(keyword) {
      if (this.level !== 'province' && !this.parent && this.level !== 'city') {
        // 区/县无父级市时仍可全量搜索
      }
      this.loading = true
      const provider = 'region:' + this.level
      assistantDatasource({ provider: provider, keyword: keyword || '', limit: 50, parentValue: this.parent || undefined })
        .then(res => {
          const data = res.data || {}
          this.options = data.options || []
        })
        .catch(() => {
          this.options = []
        })
        .finally(() => { this.loading = false })
    },
    onFocus() {
      if (!this.options.length) this.search('')
    },
    onChange(val) {
      this.$emit('input', val)
      this.$emit('change', val)
    }
  }
}
</script>
