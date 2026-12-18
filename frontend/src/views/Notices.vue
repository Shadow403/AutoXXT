<script setup>
import { ref, computed, watch, nextTick, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { listNotices, markNoticeRead } from '@/api/notice'
import RefreshControls from '@/components/RefreshControls.vue'

const router = useRouter()
const notices = ref([])
const loading = ref(false)
const loadedOnce = ref(false)
const detailVisible = ref(false)
const selectedNotice = ref(null)

const kindMap = {
  file: { text: '文件型作业', type: 'warning' },
  online: { text: '在线作业', type: 'primary' },
  other: { text: '其他通知', type: 'info' }
}

const examStateMap = {
  ready: { text: '可作答', type: 'success' },
  not_started: { text: '尚未开始', type: 'warning' },
  mobile_only: { text: '仅手机端', type: 'danger' },
  unavailable: { text: '电脑端不可打开', type: 'warning' },
  ended: { text: '已结束', type: 'info' }
}

function isExamNotice(notice) {
  return Boolean(notice && (notice.is_exam || notice.type_name === '考试'))
}

function isHomeworkNotice(notice) {
  if (!notice || isExamNotice(notice)) return false
  return (
    notice.kind === 'file' ||
    notice.kind === 'online' ||
    notice.type_name === '作业' ||
    notice.type_name === '文件作业'
  )
}

function kindText(notice) {
  if (isExamNotice(notice)) return '考试'
  return kindMap[notice.kind]?.text || notice.type_name || notice.kind
}

function kindTagType(notice) {
  if (isExamNotice(notice)) return 'danger'
  return kindMap[notice.kind]?.type || 'info'
}

function examStateInfo(notice) {
  return examStateMap[notice?.exam_state] || { text: '待确认', type: 'info' }
}

function assignmentStatusType(status) {
  const s = String(status || '')
  if (!s) return 'info'
  if (s.includes('完成') || s.includes('已提交') || s.includes('通过')) return 'success'
  if (s.includes('批阅') || s.includes('审核') || s.includes('批改')) return 'warning'
  if (s.includes('重做') || s.includes('未通过') || s.includes('不及格')) return 'danger'
  if (s.includes('未提交') || s.includes('待提交')) return 'primary'
  return 'info'
}

// ---- 列表筛选 / 排序 / 分页（与作业列表一致）----
const filterCourse = ref('')
const filterKind = ref('')
const filterReadStatus = ref('')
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
  { value: 'online', label: '在线作业' },
  { value: 'exam', label: '考试' },
  { value: 'other', label: '其他通知' }
]

function noticeTime(notice) {
  return String(notice?.complete_time || notice?.publish_time || '')
}

const filteredNotices = computed(() => {
  const keyword = filterKeyword.value.trim().toLowerCase()
  const list = notices.value.filter((n) => {
    if (filterCourse.value && n.course_name !== filterCourse.value) return false
    if (filterKind.value === 'exam') {
      if (!isExamNotice(n)) return false
    } else if (filterKind.value === 'online') {
      if (isExamNotice(n) || n.kind !== 'online') return false
    } else if (filterKind.value && n.kind !== filterKind.value) {
      return false
    }
    if (filterReadStatus.value === 'unread' && n.is_read) return false
    if (filterReadStatus.value === 'read' && !n.is_read) return false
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
  list.sort((a, b) => {
    if (noticeSort.value === 'oldest') {
      return noticeTime(a).localeCompare(noticeTime(b))
    }
    if (noticeSort.value === 'kind') {
      return (kindWeight[a.kind] ?? 9) - (kindWeight[b.kind] ?? 9)
    }
    if (noticeSort.value === 'title') {
      return String(a.title || '').localeCompare(String(b.title || ''), 'zh-CN')
    }
    return noticeTime(b).localeCompare(noticeTime(a))
  })
  return list
})

const pagedNotices = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return filteredNotices.value.slice(start, start + pageSize.value)
})

function onPageChange() {}

watch([filterCourse, filterKind, filterReadStatus, filterKeyword, filterDate, noticeSort, pageSize], () => {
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

async function markRead(notice) {
  if (!notice || notice.is_read) return
  // 先乐观更新界面，再持久化到当前账号；失败则恢复未读
  notice.is_read = true
  try {
    await markNoticeRead(notice.notice_id)
  } catch (e) {
    notice.is_read = false
  } finally {
    clearTableHover()
  }
}

function clearTableHover() {
  // Element Plus 在弹窗打开/关闭时可能残留 hover-row 状态，导致已读行仍显示为高亮选中样式
  nextTick(() => {
    document
      .querySelectorAll('.page-shell .el-table__body tr.hover-row')
      .forEach((tr) => tr.classList.remove('hover-row'))
  })
}

function openDetail(notice) {
  markRead(notice)
  selectedNotice.value = notice
  detailVisible.value = true
}

function goAssignment(notice) {
  markRead(notice)
  if (!notice?.assignment_id) {
    ElMessage.warning('未在作业列表中找到对应作业，请先到作业列表刷新后重试')
    return
  }
  detailVisible.value = false
    router.push({ path: '/assignments', query: { assignment: notice.assignment_id } })
}

function openExam(notice) {
  markRead(notice)
  if (!notice || notice.exam_state !== 'ready') {
    openDetail(notice)
    return
  }
  if (!notice.url) {
    ElMessage.warning(notice.exam_message || '该考试暂不支持在电脑端打开，请前往学习通查看')
    return
  }
  window.open(notice.url, '_blank', 'noopener,noreferrer')
}

function handleExamAction(notice) {
  if (notice.exam_state === 'ready') {
    openExam(notice)
  } else {
    openDetail(notice)
  }
}

function handleRowClick(notice) {
  // 所有通知点击后先进入详情面板查看完整内容；操作按钮再执行跳转/开始作答
  openDetail(notice)
}

function noticeRowStyle({ row }) {
  // 使用行内样式的背景色，翻页/数据重排后随 row 对象稳定刷新
  return row && !row.is_read ? { backgroundColor: 'rgba(129, 140, 248, 0.065)' } : {}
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
})
</script>

<template>
  <div class="page-shell">
    <div class="page-hero">
      <div>
        <div class="page-eyebrow">Inbox</div>
        <h2 class="page-hero-title">收件中心</h2>
        <div class="page-hero-sub">
          作业通知可直接跳转到作业列表查看对应作业与状态；考试通知可在电脑端打开时开始作答，时间未到或仅支持手机端作答时会显示提示。
        </div>
      </div>
      <div class="page-actions">
        <RefreshControls :on-refresh="load" />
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
          <div class="filter-field">
            <span class="filter-label">消息状态</span>
            <el-select v-model="filterReadStatus" placeholder="全部状态" clearable>
              <el-option label="未读" value="unread" />
              <el-option label="已读" value="read" />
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
          <div class="surface-sub">作业通知点击后跳转到作业列表对应作业；考试通知按当前是否可作答显示操作或提示</div>
        </div>
        <span class="list-count">
          {{ loading && !loadedOnce ? '加载中…' : `共 ${filteredNotices.length} 条` }}
        </span>
      </div>
      <div v-if="loading && !loadedOnce" class="table-skeleton">
        <div v-for="n in 8" :key="n" class="skeleton-row">
          <span class="skeleton-block" style="width: 82px"></span>
          <span class="skeleton-block" style="width: 22%; margin-left: 20px"></span>
          <span class="skeleton-block" style="width: 11%; margin-left: auto"></span>
          <span class="skeleton-block" style="width: 12%"></span>
          <span class="skeleton-block" style="width: 11%"></span>
          <span class="skeleton-block" style="width: 8%"></span>
        </div>
      </div>
      <el-table
        v-else
        :data="pagedNotices"
        empty-text="暂无通知"
        row-key="notice_id"
        row-class-name="clickable-row"
        :row-style="noticeRowStyle"
        class="content-fade"
        @row-click="handleRowClick"
      >
        <el-table-column label="类型" width="118">
          <template #default="{ row }">
            <el-tag :type="kindTagType(row)" size="small" effect="plain">
              {{ kindText(row) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="通知标题" min-width="320">
          <template #default="{ row }">
            <div class="notice-title-row">
              <el-link
                type="primary"
                :underline="false"
                :class="{ 'notice-title-unread': !row.is_read }"
                @click.stop="handleRowClick(row)"
              >
                {{ row.title || '（无标题通知）' }}
              </el-link>
              <span v-if="!row.is_read" class="notice-unread-badge">未读</span>
            </div>
            <div
              v-if="row.creator || attachmentCount(row) || row.url"
              class="notice-subline"
            >
              <span v-if="row.creator">{{ row.creator }}</span>
              <span v-if="attachmentCount(row)" class="notice-subline-item">
                <el-icon><Paperclip /></el-icon>
                {{ attachmentCount(row) }} 个附件
              </span>
              <span v-else-if="row.url" class="notice-subline-item">
                <el-icon><Link /></el-icon>
                含链接
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="课程" width="190" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="course-cell">{{ row.course_name || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态 / 提示" width="185">
          <template #default="{ row }">
            <template v-if="isExamNotice(row)">
              <el-tag :type="examStateInfo(row).type" size="small" effect="plain">
                {{ examStateInfo(row).text }}
              </el-tag>
              <div v-if="row.exam_message" class="notice-state-hint" :title="row.exam_message">
                {{ row.exam_message }}
              </div>
            </template>
            <template v-else-if="isHomeworkNotice(row)">
              <el-tag
                v-if="row.assignment_status"
                :type="assignmentStatusType(row.assignment_status)"
                size="small"
                effect="plain"
              >
                {{ row.assignment_status }}
              </el-tag>
              <span v-else class="text-muted">未同步</span>
              <div v-if="row.assignment_deadline" class="notice-state-hint">
                截止：{{ row.assignment_deadline }}
              </div>
            </template>
            <span v-else class="text-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="时间" width="175" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="table-time">{{ timeText(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="105" align="right">
          <template #default="{ row }">
            <el-button
              v-if="isExamNotice(row)"
              :type="row.exam_state === 'ready' ? 'primary' : 'warning'"
              link
              size="small"
              @click.stop="handleExamAction(row)"
            >
              {{ row.exam_state === 'ready' ? '开始作答' : '查看提示' }}
            </el-button>
            <el-button
              v-else-if="isHomeworkNotice(row)"
              type="primary"
              link
              size="small"
              :disabled="!row.assignment_id"
              @click.stop="goAssignment(row)"
            >
              {{ row.assignment_id ? '查看作业' : '未匹配' }}
            </el-button>
            <el-button v-else type="primary" link size="small" @click.stop="openDetail(row)">
              查看
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="filteredNotices.length" class="list-pagination">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="filteredNotices.length"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="onPageChange"
          @size-change="onPageChange"
        />
      </div>
    </section>

    <el-dialog
      v-model="detailVisible"
      width="720px"
      align-center
      class="notice-detail-dialog"
      :close-on-click-modal="true"
      @closed="clearTableHover"
    >
      <template #header>
        <div v-if="selectedNotice" class="notice-detail-head">
          <div class="notice-detail-top">
            <el-tag :type="kindTagType(selectedNotice)" size="small" effect="plain">
              {{ kindText(selectedNotice) }}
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
        <div
          v-if="isExamNotice(selectedNotice)"
          class="notice-exam-alert"
          :class="`is-${selectedNotice.exam_state || 'unavailable'}`"
        >
          <div class="notice-exam-alert-title">
            {{ selectedNotice.exam_state === 'ready' ? '考试已开始，可在电脑端作答' : '考试作答提示' }}
          </div>
          <div class="notice-exam-alert-text">
            {{ selectedNotice.exam_message || '请前往学习通查看考试详情' }}
          </div>
        </div>
        <div v-if="isHomeworkNotice(selectedNotice)" class="notice-homework-alert">
          <div class="notice-homework-title">
            <template v-if="selectedNotice.assignment_status">对应作业状态：{{ selectedNotice.assignment_status }}</template>
            <template v-else>暂未在作业列表中找到对应的作业</template>
          </div>
          <div v-if="selectedNotice.assignment_status" class="notice-homework-text">
            该通知对应「作业列表」中的作业，点击下方「查看作业」可直接打开对应作业。
          </div>
          <div v-else class="notice-homework-text">
            请先到作业列表刷新同步后再查看该作业。
          </div>
        </div>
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
        <div v-if="selectedNotice.url && !isHomeworkNotice(selectedNotice)" class="notice-detail-section">
          <el-button type="primary" link @click="openNoticeUrl(selectedNotice.url)">
            <el-icon><Link /></el-icon>
            打开学习通原页面
          </el-button>
        </div>
      </div>
      <template #footer>
        <div class="dialog-footer">
          <el-button class="dialog-close-btn" @click="detailVisible = false">关闭</el-button>
          <div class="dialog-footer-actions">
            <el-button
              v-if="selectedNotice && isExamNotice(selectedNotice) && selectedNotice.exam_state === 'ready'"
              type="primary"
              @click="openExam(selectedNotice)"
            >
              开始作答
            </el-button>
            <el-button
              v-if="selectedNotice && isHomeworkNotice(selectedNotice) && selectedNotice.assignment_id"
              type="primary"
              @click="goAssignment(selectedNotice)"
            >
              查看作业
            </el-button>
          </div>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.dialog-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  width: 100%;
}
.dialog-footer-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  flex-wrap: wrap;
  margin-left: auto;
}
.dialog-footer .el-button {
  margin-left: 0;
}
.filter-panel {
  padding: 18px 20px 6px;
}
.filter-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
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
  justify-content: flex-end;
  padding: 14px 20px 16px;
}
:deep(.clickable-row) {
  cursor: pointer;
}
:deep(.el-table__body tr:hover > td.el-table__cell),
:deep(.el-table__body tr.hover-row > td.el-table__cell),
:deep(.el-table__body tr.current-row > td.el-table__cell) {
  background-color: transparent !important;
}
.course-cell {
  color: var(--el-text-color-regular);
}
.table-time {
  color: var(--el-text-color-secondary);
}
.notice-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  max-width: 100%;
}
.notice-title-row :deep(.el-link) {
  min-width: 0;
  max-width: 100%;
}
.notice-title-row :deep(.el-link__inner) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.notice-subline {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 4px;
  min-width: 0;
  font-size: 12px;
  line-height: 1.4;
  color: var(--el-text-color-secondary);
}
.notice-subline-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}
.notice-title-unread {
  font-weight: 600;
}
.notice-unread-badge {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--brand-primary);
  background: rgba(129, 140, 248, 0.14);
}
.notice-state-hint {
  margin-top: 4px;
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--el-text-color-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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
.notice-exam-alert,
.notice-homework-alert {
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
}
.notice-exam-alert.is-ready {
  border-color: rgba(52, 211, 153, .35);
  background: rgba(52, 211, 153, .08);
}
.notice-exam-alert.is-not_started,
.notice-exam-alert.is-unavailable {
  border-color: rgba(251, 191, 36, .35);
  background: rgba(251, 191, 36, .08);
}
.notice-exam-alert.is-mobile_only {
  border-color: rgba(248, 113, 113, .35);
  background: rgba(248, 113, 113, .08);
}
.notice-exam-alert-title,
.notice-homework-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.notice-exam-alert-text,
.notice-homework-text {
  margin-top: 5px;
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--el-text-color-secondary);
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
}
</style>
