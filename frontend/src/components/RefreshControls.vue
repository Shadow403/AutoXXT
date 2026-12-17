<script setup>
import { ref, watch, onMounted, onUnmounted } from 'vue'

const props = defineProps({
  onRefresh: { type: Function, required: true }
})

const INTERVAL_KEY = 'xxt_refresh_interval'
const INTERVAL_OPTIONS = [
  { label: '5 秒', value: 5 },
  { label: '10 秒', value: 10 },
  { label: '30 秒', value: 30 },
  { label: '60 秒', value: 60 },
  { label: '关闭', value: 0 }
]

// 全局共享刷新间隔（localStorage 持久化，跨页面一致）
const interval = ref(Number(localStorage.getItem(INTERVAL_KEY)) || 5)
let timer = null
let refreshing = false
const busy = ref(false)

// 自动刷新静默执行（不触发加载遮罩），手动刷新正常执行
async function doRefresh(silent) {
  if (refreshing) return
  refreshing = true
  if (!silent) busy.value = true
  try {
    // 手动点击刷新时告知页面强制拉取远端；自动刷新走本地缓存 + 后台更新
    await props.onRefresh(silent, !silent)
  } catch (e) {
    /* 请求层已统一规范化并提示，这里避免产生未处理异常 */
  } finally {
    refreshing = false
    if (!silent) busy.value = false
  }
}

function apply() {
  if (timer) clearInterval(timer)
  timer = null
  localStorage.setItem(INTERVAL_KEY, String(interval.value))
  if (interval.value > 0) {
    timer = setInterval(() => doRefresh(true), interval.value * 1000)
  }
}

watch(interval, apply)

onMounted(apply)
onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <div class="refresh-controls">
    <el-tooltip content="自动刷新间隔" placement="top">
      <el-select v-model="interval" class="refresh-select" size="default">
        <el-option v-for="o in INTERVAL_OPTIONS" :key="o.value" :label="o.label" :value="o.value" />
      </el-select>
    </el-tooltip>
    <el-button class="refresh-btn" :loading="busy" @click="doRefresh(false)">
      <el-icon v-if="!busy"><Refresh /></el-icon>
      <span class="refresh-btn-text">刷新</span>
    </el-button>
  </div>
</template>

<style scoped>
.refresh-controls {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 11px;
  background: var(--el-fill-color-lighter);
}
.refresh-select {
  width: 88px;
}
.refresh-select :deep(.el-select__wrapper) {
  min-height: 30px;
  border-radius: 8px;
  background: transparent;
  box-shadow: none;
  font-size: 12.5px;
}
.refresh-btn {
  height: 30px;
  padding: 0 10px;
  border-color: transparent;
  border-radius: 8px;
  background: transparent;
  color: var(--el-text-color-regular);
  font-size: 12.5px;
}
.refresh-btn:hover {
  background: var(--el-bg-color);
  color: var(--brand-primary);
}
.refresh-btn-text {
  margin-left: 3px;
}
</style>
