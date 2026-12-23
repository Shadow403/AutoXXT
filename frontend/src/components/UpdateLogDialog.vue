<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { getUpdateLogs } from '@/api/updates'

const props = defineProps({
  modelValue: { type: Boolean, default: false }
})
const emit = defineEmits(['update:modelValue'])

const TYPE_GROUPS = [
  { key: 'feat', label: '新功能', icon: '✨' },
  { key: 'fix', label: '修复', icon: '🐛' },
  { key: 'style', label: '样式与体验', icon: '💄' },
  { key: 'perf', label: '性能', icon: '⚡' },
  { key: 'refactor', label: '重构', icon: '♻️' },
  { key: 'docs', label: '文档', icon: '📝' },
  { key: 'test', label: '测试', icon: '✅' },
  { key: 'chore', label: '配置与维护', icon: '🔧' },
  { key: 'other', label: '其他更新', icon: '📌' }
]

const loading = ref(false)
const error = ref('')
const entries = ref([])
const version = ref('')
const isAdmin = ref(false)
const activeId = ref('')
const detailScroll = ref(null)
let requestSeq = 0

const activeEntry = computed(() =>
  entries.value.find((entry) => entry.id === activeId.value) || entries.value[0] || null
)
const groupedItems = computed(() => {
  const items = activeEntry.value?.items || []
  const grouped = new Map()
  for (const item of items) {
    const key = TYPE_GROUPS.some((group) => group.key === item.type) ? item.type : 'other'
    if (!grouped.has(key)) grouped.set(key, [])
    grouped.get(key).push(item)
  }
  return TYPE_GROUPS.filter((group) => grouped.has(group.key)).map((group) => ({
    ...group,
    items: grouped.get(group.key)
  }))
})
const totalItems = computed(() =>
  entries.value.reduce((sum, entry) => sum + (Array.isArray(entry.items) ? entry.items.length : 0), 0)
)
const activeSummary = computed(() => {
  const entry = activeEntry.value
  if (!entry) return ''
  const visible = Array.isArray(entry.items) ? entry.items.length : 0
  const total = Number(entry.update_count || visible)
  if (isAdmin.value) {
    return total > visible
      ? `当天共 ${total} 次更新，其中 ${total - visible} 条仅管理员可见`
      : `当天共 ${total} 次更新`
  }
  return `当天共 ${visible} 条公开更新`
})

function formatMonthDay(dateStr) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dateStr || ''))
  if (!match) return dateStr || '更新'
  return `${Number(match[2])}月${Number(match[3])}日`
}

function weekdayLabel(dateStr) {
  const date = new Date(`${dateStr}T00:00:00`)
  if (Number.isNaN(date.getTime())) return ''
  return ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][date.getDay()]
}

async function load() {
  const seq = ++requestSeq
  loading.value = true
  error.value = ''
  entries.value = []
  activeId.value = ''
  try {
    const data = await getUpdateLogs({ silentError: true })
    if (seq !== requestSeq) return
    entries.value = Array.isArray(data?.entries) ? data.entries : []
    version.value = String(data?.version || '')
    isAdmin.value = Boolean(data?.is_admin)
    activeId.value = entries.value[0]?.id || ''
  } catch (e) {
    if (seq !== requestSeq) return
    error.value = '更新日志读取失败，请稍后重试'
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function selectDay(entry) {
  activeId.value = entry.id
  nextTick(() => {
    if (detailScroll.value) detailScroll.value.scrollTop = 0
  })
}

function close() {
  emit('update:modelValue', false)
}

watch(
  () => props.modelValue,
  (visible) => {
    if (visible) load()
  }
)
onMounted(() => {
  if (props.modelValue) load()
})
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    width="min(980px, 94vw)"
    top="5vh"
    append-to-body
    class="update-log-dialog"
    :close-on-click-modal="true"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #header>
      <div class="ul-head">
        <div class="ul-eyebrow"><span class="ul-eyebrow-dot"></span>更新日志</div>
        <div class="ul-title-row">
          <h3>版本更新记录</h3>
          <span class="ul-current-version">v{{ version || '—' }}</span>
        </div>
        <p class="ul-subtitle">
          {{ isAdmin ? '管理员视图 · 包含仅管理员可见的更新内容' : '为你展示平台公开更新内容' }}
        </p>
      </div>
    </template>

    <div class="ul-body">
      <div v-if="loading" class="ul-loading-layout">
        <div class="ul-loading-side"><el-skeleton animated :rows="8" /></div>
        <div class="ul-loading-main"><el-skeleton animated :rows="11" /></div>
      </div>
      <div v-else-if="error" class="ul-error">
        <span>{{ error }}</span>
        <el-button size="small" plain @click="load">重试</el-button>
      </div>
      <div v-else-if="!entries.length" class="ul-empty">暂无更新日志</div>
      <div v-else class="ul-layout">
        <aside class="ul-timeline" aria-label="版本时间线">
          <div class="ul-timeline-label">版本时间线</div>
          <button
            v-for="entry in entries"
            :key="entry.id || entry.version"
            type="button"
            class="ul-day"
            :class="{ active: activeEntry && entry.id === activeEntry.id }"
            @click="selectDay(entry)"
          >
            <span class="ul-day-indicator" aria-hidden="true"></span>
            <span class="ul-day-info">
              <strong>{{ formatMonthDay(entry.date) }}</strong>
              <small><span class="ul-day-weekday">{{ weekdayLabel(entry.date) }} · </span>{{ entry.items.length }} 条更新</small>
              <code>v{{ entry.version }}</code>
            </span>
          </button>
          <div class="ul-timeline-foot">共 {{ entries.length }} 个版本</div>
        </aside>

        <section v-if="activeEntry" class="ul-detail">
          <header class="ul-detail-head">
            <div class="ul-detail-date">
              <span class="ul-detail-date-text">{{ activeEntry.date }}</span>
              <span class="ul-detail-weekday">{{ weekdayLabel(activeEntry.date) }} · 当日更新</span>
            </div>
            <div class="ul-detail-version">
              <span>版本</span>
              <code>v{{ activeEntry.version }}</code>
            </div>
          </header>
          <div class="ul-detail-title-row">
            <h4>{{ formatMonthDay(activeEntry.date) }}更新记录</h4>
            <span class="ul-detail-count">{{ activeEntry.items.length }} 条{{ isAdmin ? '' : '公开' }}更新</span>
          </div>
          <p v-if="activeSummary" class="ul-detail-summary">{{ activeSummary }}</p>

          <div ref="detailScroll" class="ul-detail-scroll">
            <div class="ul-type-summary">
              <span v-for="group in groupedItems" :key="group.key">
                <em aria-hidden="true">{{ group.icon }}</em>{{ group.label }} {{ group.items.length }}
              </span>
            </div>

            <section v-for="group in groupedItems" :key="group.key" class="ul-group">
              <header class="ul-group-head">
                <span class="ul-group-icon" :class="`is-${group.key}`" aria-hidden="true">{{ group.icon }}</span>
                <h5>{{ group.label }}</h5>
                <span class="ul-group-count">{{ group.items.length }} 项</span>
                <span class="ul-group-line" aria-hidden="true"></span>
              </header>
              <ul class="ul-items">
                <li
                  v-for="(item, index) in group.items"
                  :key="index"
                  :class="{ 'is-admin': item.admin_only }"
                >
                  <span class="ul-item-glyph" :class="`is-${group.key}`" aria-hidden="true">
                    {{ item.icon || group.icon }}
                  </span>
                  <div class="ul-item-content">
                    <span class="ul-item-text">{{ item.text }}</span>
                    <div v-if="item.scope || item.admin_only" class="ul-item-meta">
                      <code v-if="item.scope" class="ul-scope">{{ item.scope }}</code>
                      <span v-if="item.admin_only" class="ul-admin-badge">仅管理员可见</span>
                    </div>
                  </div>
                </li>
              </ul>
            </section>
          </div>
        </section>
      </div>
    </div>

    <template #footer>
      <div class="dialog-footer ul-footer">
        <el-button class="dialog-close-btn" @click="close">关闭</el-button>
        <span v-if="entries.length" class="ul-footer-note">
          共 {{ entries.length }} 个版本 · {{ totalItems }} 条更新
        </span>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.ul-head { display: flex; flex-direction: column; gap: 5px; text-align: left; }
.ul-eyebrow { display: inline-flex; align-items: center; gap: 6px; font-size: 10px; font-weight: 700; letter-spacing: 0.12em; color: var(--el-color-primary); text-transform: uppercase; }
.ul-eyebrow-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--el-color-primary); box-shadow: 0 0 0 3px var(--el-color-primary-light-9); }
.ul-title-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.ul-title-row h3 { margin: 0; font-size: 21px; font-weight: 700; color: var(--el-text-color-primary); letter-spacing: -0.01em; }
.ul-current-version { padding: 2px 9px; border: 1px solid var(--el-color-primary-light-7); border-radius: 999px; background: var(--el-color-primary-light-9); color: var(--el-color-primary); font-size: 11px; font-weight: 600; line-height: 1.55; font-variant-numeric: tabular-nums; }
.ul-subtitle { margin: 0; font-size: 12px; line-height: 1.6; color: var(--el-text-color-secondary); }
.ul-body { min-height: 360px; }
.ul-layout { display: grid; grid-template-columns: 192px minmax(0, 1fr); gap: 16px; height: min(64vh, 610px); }
.ul-timeline { display: flex; flex-direction: column; gap: 5px; min-height: 0; overflow-y: auto; padding: 11px 9px 9px; border: 1px solid var(--el-border-color-lighter); border-radius: 14px; background: var(--el-fill-color-lighter); }
.ul-timeline-label { padding: 1px 7px 7px; font-size: 10px; font-weight: 700; letter-spacing: 0.08em; color: var(--el-text-color-placeholder); }
.ul-day { display: flex; align-items: flex-start; gap: 8px; width: 100%; padding: 10px 9px 9px; border: 1px solid transparent; border-radius: 11px; background: transparent; color: inherit; text-align: left; cursor: pointer; transition: background 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease; }
.ul-day:hover { background: var(--el-fill-color); }
.ul-day.active { border-color: var(--el-color-primary-light-5); background: var(--el-bg-color); box-shadow: 0 5px 16px rgba(79, 70, 229, 0.12); }
.ul-day-indicator { width: 7px; height: 7px; flex: 0 0 7px; margin-top: 5px; border-radius: 50%; background: var(--el-border-color-darker); transition: background 0.18s ease, box-shadow 0.18s ease; }
.ul-day.active .ul-day-indicator { background: var(--el-color-primary); box-shadow: 0 0 0 3px var(--el-color-primary-light-9); }
.ul-day-info { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.ul-day-info strong { font-size: 13px; font-weight: 600; line-height: 1.4; color: var(--el-text-color-primary); }
.ul-day.active .ul-day-info strong { color: var(--el-color-primary); }
.ul-day-info small { font-size: 10px; line-height: 1.55; color: var(--el-text-color-secondary); white-space: nowrap; }
.ul-day-info code { margin-top: 3px; padding: 0; background: transparent; font-size: 9.5px; line-height: 1.45; color: var(--el-text-color-placeholder); font-variant-numeric: tabular-nums; }
.ul-day.active .ul-day-info code { color: var(--el-color-primary); }
.ul-timeline-foot { margin-top: auto; padding: 10px 7px 2px; font-size: 10px; color: var(--el-text-color-placeholder); }
.ul-detail { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.ul-detail-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.ul-detail-date { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
.ul-detail-date-text { font-size: 12px; font-weight: 600; color: var(--el-text-color-primary); font-variant-numeric: tabular-nums; }
.ul-detail-weekday { font-size: 10.5px; color: var(--el-text-color-secondary); }
.ul-detail-version { display: inline-flex; align-items: center; gap: 6px; flex-shrink: 0; font-size: 10px; color: var(--el-text-color-secondary); }
.ul-detail-version code { padding: 2px 8px; border-radius: 999px; background: var(--el-fill-color-lighter); color: var(--el-color-primary); font-size: 10.5px; font-weight: 600; font-variant-numeric: tabular-nums; }
.ul-detail-title-row { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; margin-top: 5px; }
.ul-detail-title-row h4 { margin: 0; font-size: 19px; font-weight: 700; line-height: 1.4; color: var(--el-text-color-primary); letter-spacing: -0.01em; }
.ul-detail-count { padding: 1px 8px; border-radius: 999px; background: var(--el-fill-color-lighter); color: var(--el-text-color-secondary); font-size: 10px; line-height: 1.65; }
.ul-detail-summary { margin: 5px 0 0; font-size: 11.5px; line-height: 1.6; color: var(--el-text-color-secondary); }
.ul-detail-scroll { flex: 1; min-height: 0; margin-top: 12px; padding-right: 5px; overflow-y: auto; overscroll-behavior: contain; scrollbar-gutter: stable; }
.ul-type-summary { display: flex; flex-wrap: wrap; gap: 4px 12px; padding: 0 1px 11px; font-size: 10.5px; line-height: 1.6; color: var(--el-text-color-secondary); }
.ul-type-summary span { display: inline-flex; align-items: center; gap: 3px; white-space: nowrap; }
.ul-type-summary em { font-style: normal; font-size: 11px; }
.ul-group + .ul-group { margin-top: 15px; }
.ul-group-head { display: flex; align-items: center; gap: 6px; margin-bottom: 6px; }
.ul-group-icon { display: inline-flex; align-items: center; justify-content: center; width: 22px; height: 22px; flex: 0 0 22px; border-radius: 7px; background: var(--el-fill-color); font-size: 12px; }
.ul-group-head h5 { margin: 0; font-size: 11.5px; font-weight: 700; line-height: 1.5; color: var(--el-text-color-primary); }
.ul-group-count { font-size: 10px; color: var(--el-text-color-placeholder); white-space: nowrap; }
.ul-group-line { flex: 1; height: 1px; margin-left: 3px; background: var(--el-border-color-lighter); }
.ul-items { display: flex; flex-direction: column; gap: 4px; margin: 0; padding: 0; list-style: none; }
.ul-items li { display: flex; align-items: flex-start; gap: 9px; padding: 7px 9px; border: 1px solid transparent; border-radius: 9px; background: var(--el-fill-color-lighter); transition: border-color 0.18s ease, background 0.18s ease; }
.ul-items li:hover { border-color: var(--el-border-color-lighter); background: var(--el-fill-color); }
.ul-items li.is-admin { border-color: var(--el-color-warning-light-7); background: var(--el-color-warning-light-9); }
.ul-item-glyph { display: inline-flex; align-items: center; justify-content: center; width: 23px; height: 23px; flex: 0 0 23px; border-radius: 7px; background: var(--el-bg-color); font-size: 12px; line-height: 1; }
.ul-item-glyph.is-fix { background: var(--el-color-danger-light-9); }
.ul-item-glyph.is-feat { background: var(--el-color-success-light-9); }
.ul-item-glyph.is-style { background: var(--el-color-primary-light-9); }
.ul-item-glyph.is-perf { background: var(--el-color-warning-light-9); }
.ul-item-glyph.is-refactor { background: var(--el-color-info-light-9); }
.ul-item-glyph.is-docs { background: var(--el-color-primary-light-9); }
.ul-item-glyph.is-test { background: var(--el-color-success-light-9); }
.ul-item-content { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.ul-item-text { font-size: 12.5px; line-height: 1.65; color: var(--el-text-color-regular); overflow-wrap: anywhere; }
.ul-item-meta { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.ul-scope { padding: 0; border: 0; background: transparent; color: var(--el-text-color-placeholder); font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 9.5px; line-height: 1.5; }
.ul-scope::before { content: '#'; opacity: 0.7; }
.ul-admin-badge { display: inline-flex; align-items: center; padding: 0 6px; border: 1px solid var(--el-color-warning-light-5); border-radius: 999px; background: var(--el-bg-color); color: var(--el-color-warning-dark-2); font-size: 9.5px; font-weight: 600; line-height: 1.65; white-space: nowrap; }
.ul-footer { display: flex; align-items: center; width: 100%; gap: 12px; }
.ul-footer-note { margin-left: auto; font-size: 10.5px; color: var(--el-text-color-placeholder); font-variant-numeric: tabular-nums; }
.ul-loading-layout { display: grid; grid-template-columns: 192px minmax(0, 1fr); gap: 16px; height: min(64vh, 610px); }
.ul-loading-side, .ul-loading-main { padding: 14px; border: 1px solid var(--el-border-color-lighter); border-radius: 14px; background: var(--el-fill-color-lighter); }
.ul-error, .ul-empty { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; min-height: 360px; font-size: 12.5px; color: var(--el-text-color-secondary); }
.ul-error { color: var(--el-color-danger); }
@media (max-width: 760px) {
  .ul-head { gap: 3px; }
  .ul-eyebrow { font-size: 9.5px; }
  .ul-title-row h3 { font-size: 18px; }
  .ul-subtitle { display: none; }
  .ul-body { flex: 1; min-height: 0; display: flex; flex-direction: column; overflow: hidden; }
  .ul-layout, .ul-loading-layout { grid-template-columns: 1fr; height: auto; flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 10px; }
  .ul-loading-side { display: none; }
  .ul-loading-main { flex: 1; overflow: auto; }
  .ul-timeline { flex-direction: row; flex-shrink: 0; overflow-x: auto; padding: 7px; gap: 6px; scrollbar-width: none; }
  .ul-timeline::-webkit-scrollbar { display: none; }
  .ul-timeline-label, .ul-timeline-foot { display: none; }
  .ul-day { flex: 0 0 auto; width: auto; min-width: 0; align-items: center; gap: 5px; padding: 7px 10px; border-radius: 999px; }
  .ul-day-indicator { margin-top: 0; }
  .ul-day-info { flex-direction: row; align-items: center; gap: 5px; }
  .ul-day-info strong { font-size: 12px; white-space: nowrap; }
  .ul-day-info small { font-size: 10px; white-space: nowrap; }
  .ul-day-info code, .ul-day-weekday { display: none; }
  .ul-detail { flex: 1; min-height: 0; max-height: none; overflow: hidden; }
  .ul-detail-head { display: none; }
  .ul-detail-title-row { margin-top: 0; gap: 6px; }
  .ul-detail-title-row h4 { font-size: 17px; }
  .ul-detail-summary { margin-top: 2px; font-size: 11px; }
  .ul-detail-scroll { flex: 1; margin-top: 8px; padding-right: 2px; scrollbar-gutter: auto; }
  .ul-type-summary { display: none; }
  .ul-group + .ul-group { margin-top: 12px; }
  .ul-items { gap: 5px; }
  .ul-items li { padding: 8px 8px; gap: 7px; border-radius: 9px; }
  .ul-item-glyph { width: 21px; height: 21px; flex-basis: 21px; font-size: 11px; }
  .ul-item-text { font-size: 12.5px; line-height: 1.62; }
  .ul-item-meta .ul-scope { display: none; }
  .ul-footer-note { display: none; }
  .ul-footer { justify-content: flex-end; }
}
</style>
