<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { listNotices, runNotice } from '@/api/notice'
import { getSettings } from '@/api/setting'
import RefreshControls from '@/components/RefreshControls.vue'

const router = useRouter()
const notices = ref([])
const loading = ref(false)
const loadedOnce = ref(false)
const autoSubmit = ref(false)
const running = ref('')
const batchRunning = ref(false)
const detailVisible = ref(false)
const selectedNotice = ref(null)

const kindMap = {
  file: { text: '文件型作业', type: 'warning' },
  online: { text: '在线答题', type: 'primary' },
  other: { text: '其他通知', type: 'info' }
}

// ---- 列表筛选 / 排序 / 分页（与作业列表一致）----
const filterCourse = ref('')
const filterKind = ref('')
const filterKeyword = ref('')
const filterDate = ref([])
const noticeSort = ref('newest')
const page = ref(1)
const pageSize = ref(10)

const courseOptions = computed(() => {
  const set = new Set(notices.value.map((n) => n.course_name).filter(Boolean))
  return [...set]
})

const kindOptions = [
  { value: 'file', label: '文件型作业' },
  { value: 'online', label: '在线答题' },
  { value: 'other', label: '其他通知' }
]

const actionableCount = computed(
  () => notices.value.filter((n) => n.kind !== 'other').length
)

function noticeTime(notice) {
  return String(notice?.complete_time || notice?.publish_time || '')
}

const filteredNotices = computed(() => {
  const keyword = filterKeyword.value.trim().toLowerCase()
  const list = notices.value.filter((n) => {
    if (filterCourse.value && n.course_name !== filterCourse.value) return false
    if (filterKind.value && n.kind !== filterKind.value) return false
    if (keyword) {
      const haystack = `${n.title || ''} ${n.content || ''} ${n.course_name || ''} ${n.creator || ''}`.toLowerCase()
      if (!haystack.includes(keyword)) return false
    }
    if (filterDate.value?.length === 2) {
      const day = noticeTime(n).slice(0, 10)
      if (day && (day < filterDate.value[0] || day > filterDate.value[1])) return false
    }
    return true
  })
  const kindWeight = { file: 0, online: 1, other: 2 }
  if (noticeSort.value === 'oldest') {
    list.sort((a, b) => noticeTime(a).localeCompare(noticeTime(b)))
  } else if (noticeSort.value === 'kind') {
    list.sort((a, b) => (kindWeight[a.kind] ?? 9) - (kindWeight[b.kind] ?? 9))
  } else if (noticeSort.value === 'title') {
    list.sort((a, b) => String(a.title || '').localeCompare(String(b.title || ''), 'zh-CN'))
  } else {
    list.sort((a, b) => noticeTime(b).localeCompare(noticeTime(a)))
  }
  return list
})

const pagedNotices = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return filteredNotices.value.slice(start, start + pageSize.value)
})

watch([filterCourse, filterKind, filterKeyword, filterDate, noticeSort, pageSize], () => {
  page.value = 1
})

watch(
  () => filteredNotices.value.length,
  (len) => {
    const maxPage = Math.max(1, Math.ceil(len / pageSize.value))
    if (page.value > maxPage) page.value = maxPage
  }
)

async function load(silent = false, manual = false) {
  if (!silent) loading.value = true
  try {
    notices.value = await listNotices({ refresh: manual, silentError: silent })
  } catch (e) {
    /* 请求层已统一提示；自动刷新时静默 */
  } finally {
    if (!silent) loading.value = false
    loadedOnce.value = true
  }
}

async function loadSettings() {
  try {
    const s = await getSettings({ silentError: true })
    autoSubmit.value = s.auto_submit
  } catch (e) {
    /* 设置读取失败保留默认值，请求层已统一提示 */
  }
}

function openDetail(notice) {
  selectedNotice.value = notice
  detailVisible.value = true
}

async function onRun(notice) {
  if (!notice || notice.kind === 'other') {
    ElMessage.info('该通知非作业，无需自动化处理')
    return
  }
  running.value = notice.notice_id
  try {
    await runNotice(notice.notice_id, autoSubmit.value ? true : false)
    ElMessage.success(`已发起自动化处理：${notice.title}`)
    detailVisible.value = false
    router.push('/')
  } catch (e) {
    /* 错误已统一处理 */
  } finally {
    running.value = ''
  }
}

async function onRunAll() {
  const targets = notices.value.filter((n) => n.kind !== 'other')
  if (!targets.length) {
    ElMessage.info('暂无可处理的作业通知')
    return
  }
  batchRunning.value = true
  let started = 0
  try {
    for (const notice of targets) {
      running.value = notice.notice_id
      try {
        await runNotice(notice.notice_id, autoSubmit.value ? true : false)
        started += 1
      } catch (e) {
        /* 单条失败不阻断其余通知 */
      }
    }
  } finally {
    running.value = ''
    batchRunning.value = false
  }
  if (started) {
    ElMessage.success(`已发起 ${started} 条作业通知的处理任务`)
    router.push('/')
  } else {
    ElMessage.info('暂无可发起的通知处理任务')
  }
}

function attachmentCount(notice) {
  return notice.attachments?.length || 0
}

function openNoticeUrl(url) {
  if (!url) return
  window.open(url, '_blank', 'noopener,noreferrer')
}

function timeText(notice) {
  return noticeTime(notice) || '—'
}

onMounted(() => {
  load()
  loadSettings()
})
</script>

<template>
  <div class="page-shell">
    <div class="page-hero">
      <div>
        <div class="page-eyebrow">Inbox</div>
        <h2 class="page-hero-title">收件中心</h2>
        <div class="page-hero-sub">
          自动识别「文件型作业 / 在线答题」并一键发起 AI 处理，非作业通知自动忽略；点击任意通知可查看完整内容与附件。
        </div>
      </div>
      <div class="page-actions">
        <div class="switch-pill">
          <span class="switch-pill-label">提交策略</span>
          <el-switch v-model="autoSubmit" active-text="自动提交" inactive-text="人工审核" />
        </div>
        <RefreshControls :on-refresh="load" />
        <el-button
          type="primary"
          :loading="batchRunning"
          :disabled="!actionableCount || batchRunning"
          @click="onRunAll"
        >
          一键处理全部
        </el-button>
      </div>
    </div>

    <section class="surface-card">
      <div class="filter-panel">
        <div class="filter-grid">
          <div class="filter-field">
            <span class="filter-label">课程</span>
            <el-select v-model="filterCourse" placeholder="全部课程" clearable>
              <el-option v-for="c in courseOptions" :key="c" :label="c" :value="c" />
            </el-select>
          </div>
          <div class="filter-field">
            <span class="filter-label">通知类型</span>
            <el-select v-model="filterKind" placeholder="全部类型" clearable>
              <el-option v-for="k in kindOptions" :key="k.value" :label="k.label" :value="k.value" />
            </el-select>
          </div>
          <div class="filter-field filter-field-wide">
            <span class="filter-label">搜索</span>
            <el-input v-model="filterKeyword" placeholder="搜索标题 / 内容 / 课程 / 发送人" clearable>
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
          </div>
          <div class="filter-field filter-field-wide">
            <span class="filter-label">时间范围</span>
            <el-date-picker
              v-model="filterDate"
              type="daterange"
              range-separator="至"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
              value-format="YYYY-MM-DD"
            />
          </div>
          <div class="filter-field">
            <span class="filter-label">排序方式</span>
            <el-select v-model="noticeSort">
              <el-option label="最新通知" value="newest" />
              <el-option label="最早通知" value="oldest" />
              <el-option label="按类型排序" value="kind" />
              <el-option label="按标题排序" value="title" />
            </el-select>
          </div>
        </div>
      </div>

      <div class="list-table-head">
        <div>
          <div class="surface-title">全部通知</div>
          <div class="surface-sub">点击任意一行查看通知详情；作业类通知可直接发起 AI 处理</div>
        </div>
        <span class="list-count">
          {{ loading && !loadedOnce ? '加载中…' : `共 ${filteredNotices.length} 条` }}
        </span>
      </div>
      <div v-if="loading && !loadedOnce" class="table-skeleton">
        <div v-for="n in 8" :key="n" class="skeleton-row">
          <span class="skeleton-block" style="width: 82px"></span>
          <span class="skeleton-block" style="width: 24%; margin-left: 20px"></span>
          <span class="skeleton-block" style="width: 11%; margin-left: auto"></span>
          <span class="skeleton-block" style="width: 8%"></span>
          <span class="skeleton-block" style="width: 11%"></span>
          <span class="skeleton-block" style="width: 8%"></span>
        </div>
      </div>
      <el-table
        v-else
        :data="pagedNotices"
        empty-text="暂无通知"
        row-class-name="clickable-row"
        class="content-fade"
        @row-click="openDetail"
      >
        <el-table-column label="类型" width="135">
          <template #default="{ row }">
            <span class="notice-kind">
              <span v-if="!row.is_read" class="notice-unread-dot" title="未读"></span>
              <el-tag :type="kindMap[row.kind]?.type || 'info'" size="small" effect="plain">
                {{ kindMap[row.kind]?.text || row.kind }}
              </el-tag>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="通知标题" min-width="280" show-overflow-tooltip>
          <template #default="{ row }">
            <el-link type="primary" :underline="false" @click.stop="openDetail(row)">
              {{ row.title || '（无标题通知）' }}
            </el-link>
            <div v-if="row.content" class="notice-content-preview">{{ row.content }}</div>
          </template>
        </el-table-column>
        <el-table-column label="课程" width="170" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="course-cell">{{ row.course_name || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="creator" label="发送人" width="110" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="text-muted">{{ row.creator || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="附件 / 链接" width="135">
          <template #default="{ row }">
            <span v-if="attachmentCount(row)" class="notice-meta">
              <el-icon><Paperclip /></el-icon>
              {{ attachmentCount(row) }} 个附件
            </span>
            <span v-else-if="row.url" class="notice-meta">
              <el-icon><Link /></el-icon>
              答题链接
            </span>
            <span v-else class="text-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="时间" width="165" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="table-time">{{ timeText(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="130" fixed="right" align="right">
          <template #default="{ row }">
            <el-button
              v-if="row.kind !== 'other'"
              type="primary"
              link
              size="small"
              :loading="running === row.notice_id"
              @click.stop="onRun(row)"
            >
              自动完成
            </el-button>
            <span v-else class="text-muted">无需处理</span>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="filteredNotices.length" class="list-pagination">
        <span class="list-count">共 {{ filteredNotices.length }} 条</span>
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :page-sizes="[10, 20, 50]"
          :total="filteredNotices.length"
          layout="sizes, prev, pager, next, jumper"
          background
          small
        />
      </div>
    </section>

    <el-dialog
      v-model="detailVisible"
      width="720px"
      align-center
      class="notice-detail-dialog"
      :close-on-click-modal="false"
    >
      <template #header>
        <div v-if="selectedNotice" class="notice-detail-head">
          <div class="notice-detail-top">
            <el-tag :type="kindMap[selectedNotice.kind]?.type || 'info'" size="small" effect="plain">
              {{ kindMap[selectedNotice.kind]?.text || selectedNotice.kind }}
            </el-tag>
            <span class="notice-detail-title">{{ selectedNotice.title || '（无标题通知）' }}</span>
          </div>
          <div class="notice-detail-sub">
            <span v-if="selectedNotice.course_name">{{ selectedNotice.course_name }}</span>
            <span v-if="selectedNotice.course_name && selectedNotice.creator" class="notice-detail-dot">·</span>
            <span v-if="selectedNotice.creator">{{ selectedNotice.creator }}</span>
            <span v-if="selectedNotice.creator && timeText(selectedNotice) !== '—'" class="notice-detail-dot">·</span>
            <span v-if="timeText(selectedNotice) !== '—'">{{ timeText(selectedNotice) }}</span>
          </div>
        </div>
      </template>
      <div v-if="selectedNotice" class="notice-detail-body">
        <div v-if="selectedNotice.content" class="notice-detail-content">{{ selectedNotice.content }}</div>
        <div v-else class="notice-detail-empty">该通知没有正文内容</div>
        <div v-if="selectedNotice.attachments?.length" class="notice-detail-section">
          <div class="notice-detail-label">附件（{{ selectedNotice.attachments.length }}）</div>
          <div v-for="(att, idx) in selectedNotice.attachments" :key="idx" class="notice-detail-attachment">
            <el-icon><Paperclip /></el-icon>
            <span class="notice-detail-attachment-name">{{ att.name || '未命名附件' }}</span>
            <el-button v-if="att.url" type="primary" link size="small" @click="openNoticeUrl(att.url)">
              打开
            </el-button>
          </div>
        </div>
        <div v-if="selectedNotice.url" class="notice-detail-section">
          <el-button type="primary" link @click="openNoticeUrl(selectedNotice.url)">
            <el-icon><Link /></el-icon>
            打开学习通原页面
          </el-button>
        </div>
      </div>
      <template #footer>
        <el-button @click="detailVisible = false">关闭</el-button>
        <el-button
          v-if="selectedNotice && selectedNotice.kind !== 'other'"
          type="primary"
          :loading="running === selectedNotice.notice_id"
          @click="onRun(selectedNotice)"
        >
          自动完成
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.switch-pill {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  height: 38px;
  padding: 0 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 11px;
  background: var(--el-fill-color-lighter);
}
.switch-pill-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.switch-pill :deep(.el-switch__label) {
  font-size: 12.5px;
  font-weight: 500;
}
.filter-panel {
  padding: 18px 20px 6px;
}
.filter-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px;
}
.filter-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}
.filter-field :deep(.el-select),
.filter-field :deep(.el-date-editor),
.filter-field :deep(.el-input) {
  width: 100%;
}
.filter-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}
.list-table-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 20px 12px;
}
.list-count {
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--el-fill-color-lighter);
  color: var(--el-text-color-secondary);
  font-size: 12px;
  white-space: nowrap;
}
.list-pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 20px 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}
:deep(.clickable-row) {
  cursor: pointer;
}
.course-cell {
  color: var(--el-text-color-regular);
}
.table-time {
  color: var(--el-text-color-secondary);
}
.notice-meta {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  color: var(--el-text-color-secondary);
}
.notice-kind {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.notice-unread-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--el-color-danger);
  flex-shrink: 0;
}
.notice-content-preview {
  margin-top: 3px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.notice-detail-head {
  min-width: 0;
  padding-right: 28px;
}
.notice-detail-top {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.notice-detail-title {
  font-size: 17px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--el-text-color-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.notice-detail-sub {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  font-size: 12.5px;
  color: var(--el-text-color-secondary);
}
.notice-detail-dot {
  color: var(--el-text-color-placeholder);
}
.notice-detail-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-height: 60vh;
  overflow-y: auto;
}
.notice-detail-content {
  font-size: 14px;
  line-height: 1.85;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
  word-break: break-word;
}
.notice-detail-empty {
  padding: 24px 0;
  text-align: center;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.notice-detail-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}
.notice-detail-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}
.notice-detail-attachment {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 12px;
  border-radius: 10px;
  background: var(--el-fill-color-lighter);
  font-size: 13px;
  color: var(--el-text-color-regular);
}
.notice-detail-attachment-name {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
@media (max-width: 1200px) {
  .filter-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@media (max-width: 760px) {
  .filter-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .list-pagination {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
