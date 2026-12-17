<script setup>
import { computed } from 'vue'

const props = defineProps({
  status: { type: String, required: true }
})

const MAP = {
  pending: { text: '排队中', type: 'info' },
  running: { text: '代做中', type: 'warning' },
  done: { text: '待审核', type: 'primary' },
  approved: { text: '已通过', type: 'success' },
  submitting: { text: '提交中', type: 'warning' },
  submitted: { text: '已提交', type: 'success' },
  failed: { text: '失败', type: 'danger' }
}

const tag = computed(() => MAP[props.status] || { text: props.status, type: 'info' })
</script>

<template>
  <el-tag :type="tag.type" size="small">{{ tag.text }}</el-tag>
</template>
