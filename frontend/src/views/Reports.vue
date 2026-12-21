<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  listReports,
  getReport,
  downloadReportDocx,
  getReportPreviewHtml,
  getSubmissionFilePreview,
  downloadSubmissionFile
} from '@/api/report'
import RefreshControls from '@/components/RefreshControls.vue'
import FilePreviewDialog from '@/components/FilePreviewDialog.vue'
import { renderMarkdown } from '@/utils/markdown'

const route = useRoute()
const router = useRouter()
const reports = ref([])
const loading = ref(false)
const loadedOnce = ref(false)
const detailVisible = ref(false)
const detail = ref(null)
const detailLoading = ref(false)
const activeTab = ref('answers')
const previewHtml = ref('')
const sourcePreviewHtml = ref('')
const previewLoading = ref(false)
const hasSource = ref(false)
const filePreviewVisible = ref(false)
const filePreviewFile = ref(null)
const filePreviewIndex = ref(0)
const reportFileIndex = ref(0)
const submissionPreviewLoading = ref(false)
const submissionPreviewError = ref('')
const submissionPreviewUrl = ref('')
const submissionPreviewKind = ref('') // pdf | image
let submissionPreviewSeq = 0
const documentsVisible = ref(false)
const documentsLoading = ref(false)
const documentsError = ref('')
const documentsList = ref([])

const DOCUMENT_PREVIEW_FORMATS = [
  'pdf', 'docx', 'txt', 'md', 'markdown', 'csv', 'json', 'html', 'htm', 'xlsx', 'pptx'
]
const IMAGE_PREVIEW_FORMATS = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp']

const currentPreviewFile = computed(() => {
  const files = detail.value?.submission_files || []
  return files[reportFileIndex.value] || null
})
const renderedMarkdown = computed(() => renderMarkdown(detail.value?.markdown || ''))

// ---- 列表筛选 / 排序 / 分页（与作业列表一致）----
const filterCourse = ref('')
const filterFormat = ref('')
const filterType = ref('')
const filterKeyword = ref('')
const filterDate = ref([])
const reportSort = ref('newest')
const page = ref(1)
const pageSize = ref(10)

const courseOptions = computed(() => {
  const set = new Set(reports.value.map((r) => r.course_name).filter(Boolean))
  return [...set]
})

const formatOptions = computed(() => {
  const set = new Set()
  for (const r of reports.value) {
    for (const f of r.submission_formats || []) {
      if (f) set.add(String(f).toLowerCase())
    }
  }
  return [...set].sort()
})

const reportStats = computed(() => {
  const total = reports.value.length
  const courses = new Set(reports.value.map((r) => r.course_name).filter(Boolean)).size
  const formatCounts = {}
  let documentTotal = 0
  for (const report of reports.value) {
    const formats = new Set(
      (report.submission_formats || [])
        .map((f) => String(f || '').toLowerCase())
        .filter(Boolean)
    )
    // docx_path 表示附带生成的文档；若提交格式里已有 docx 则不重复计数
    if (report.docx_path) formats.add('docx')
    for (const fmt of formats) {
      formatCounts[fmt] = (formatCounts[fmt] || 0) + 1
      documentTotal += 1
    }
  }
  const documentFormats = documentTotal
    ? Object.entries(formatCounts)
        .sort((a, b) => b[1] - a[1])
        .map(([fmt, count]) => `${fmt.toUpperCase()} ${count}`)
        .join(' · ')
    : '暂无生成文档'
  const scores = reports.value
    .map((r) => r.score)
    .filter((v) => typeof v === 'number' && Number.isFinite(v))
  const avgScore = scores.length
    ? `${(scores.reduce((sum, value) => sum + value, 0) / scores.length).toFixed(1)}%`
    : '—'
  return { total, courses, documentTotal, documentFormats, avgScore }
})

const filteredReports = computed(() => {
  const keyword = filterKeyword.value.trim().toLowerCase()
  const list = reports.value.filter((r) => {
    if (filterCourse.value && r.course_name !== filterCourse.value) return false
    if (filterFormat.value) {
      const formats = (r.submission_formats || []).map((f) => String(f).toLowerCase())
      if (filterFormat.value === '__none__') {
        if (formats.length) return false
      } else if (!formats.includes(filterFormat.value)) {
        return false
      }
    }
    if (filterType.value === 'online') {
      if ((r.submission_formats || []).length || r.docx_path) return false
    } else if (filterType.value === 'docx') {
      if (!r.docx_path) return false
    } else if (filterType.value === 'submission') {
      if (!(r.submission_formats || []).length) return false
    }
    if (keyword) {
      const haystack = `${r.assignment_title || ''} ${r.course_name || ''}`.toLowerCase()
      if (!haystack.includes(keyword)) return false
    }
    if (filterDate.value?.length === 2 && r.created_at) {
      const day = String(r.created_at).slice(0, 10)
      if (day < filterDate.value[0] || day > filterDate.value[1]) return false
    }
    return true
  })
  const ts = (r) => {
    const t = new Date(r.created_at).getTime()
    return Number.isNaN(t) ? 0 : t
  }
  if (reportSort.value === 'oldest') {
    list.sort((a, b) => ts(a) - ts(b))
  } else if (reportSort.value === 'score') {
    list.sort((a, b) => (b.score ?? -1) - (a.score ?? -1))
  } else if (reportSort.value === 'title') {
    list.sort((a, b) => String(a.assignment_title || '').localeCompare(String(b.assignment_title || ''), 'zh-CN'))
  } else {
    list.sort((a, b) => ts(b) - ts(a))
  }
  return list
})

const pagedReports = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return filteredReports.value.slice(start, start + pageSize.value)
})

function onPageChange() {}

watch([filterCourse, filterFormat, filterType, filterKeyword, filterDate, reportSort, pageSize], () => {
  page.value = 1
})

async function loadReports(silent = false) {
  if (!silent) loading.value = true
  try {
    reports.value = await listReports({ silentError: silent })
  } catch (e) {
    /* 请求层已统一提示；自动刷新时静默 */
  } finally {
    if (!silent) loading.value = false
    loadedOnce.value = true
  }
}

async function openDetail(row) {
  cleanupSubmissionPreview()
  reportFileIndex.value = 0
  detailVisible.value = true
  detailLoading.value = true
  detail.value = null
  activeTab.value = 'answers'
  previewHtml.value = ''
  sourcePreviewHtml.value = ''
  hasSource.value = false
  try {
    detail.value = await getReport(row.report_id)
    if (detail.value?.submission_files?.length) {
      // 文件型提交作业：右侧直接展示文件的预览与预览超链接
      activeTab.value = 'file'
      loadSubmissionPreview(0)
    } else {
      activeTab.value = detail.value?.answers?.length ? 'answers' : 'markdown'
    }
    // 有 docx 时自动预加载预览（完成文件 + 源模板）
    if (detail.value?.docx_path) {
      hasSource.value = !!detail.value?.source_docx_path
      loadPreview()
    }
  } catch (e) {
    if (!detail.value) detailVisible.value = false
  } finally {
    detailLoading.value = false
  }
}

async function loadPreview() {
  if (!detail.value?.docx_path) return
  previewLoading.value = true
  try {
    const jobs = [getReportPreviewHtml(detail.value.report_id, 0)]
    if (hasSource.value) {
      jobs.push(getReportPreviewHtml(detail.value.report_id, 1))
    }
    const results = await Promise.all(jobs)
    previewHtml.value = results[0]
    if (hasSource.value) sourcePreviewHtml.value = results[1] || ''
  } catch (e) {
    /* 错误已统一处理 */
  } finally {
    previewLoading.value = false
  }
}

function downloadMarkdown() {
  if (!detail.value) return
  const blob = new Blob([detail.value.markdown], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${detail.value.assignment_title || '报告'}.md`
  a.click()
  URL.revokeObjectURL(url)
  ElMessage.success('报告已下载')
}

async function downloadDocx() {
  if (!detail.value || !detail.value.docx_path) {
    ElMessage.warning('该报告未生成 docx 文件')
    return
  }
  try {
    const blob = await downloadReportDocx(detail.value.report_id)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    // 后端 filename 已带学号-姓名-实验N，取 report 里记录的文件名
    a.download = detail.value.docx_path.split(/[\\/]/).pop() || '报告.docx'
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success('实验报告 docx 已下载')
  } catch (e) {
    /* 错误已统一处理 */
  }
}

async function downloadSubmission(row, index) {
  if (!detail.value) return
  try {
    const blob = await downloadSubmissionFile(detail.value.report_id, index)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = row.filename || `提交文件-${index + 1}`
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success(`已下载 ${row.filename || '提交文件'}`)
  } catch (e) {
    /* 错误已统一处理 */
  }
}

function openFilePreview(file, index) {
  filePreviewFile.value = file
  filePreviewIndex.value = index
  filePreviewVisible.value = true
}

function extOfSubmission(file) {
  const name = String(file?.filename || file?.path || '')
  const idx = name.lastIndexOf('.')
  return idx >= 0 ? name.slice(idx + 1).toLowerCase() : ''
}

function formatOfSubmission(file) {
  return (
    String(file?.format || '').replace(/^\./, '').toLowerCase() ||
    extOfSubmission(file)
  )
}

function cleanupSubmissionPreview() {
  submissionPreviewSeq += 1
  if (submissionPreviewUrl.value) URL.revokeObjectURL(submissionPreviewUrl.value)
  submissionPreviewUrl.value = ''
  submissionPreviewKind.value = ''
  submissionPreviewError.value = ''
  submissionPreviewLoading.value = false
}

async function loadSubmissionPreview(index = 0) {
  cleanupSubmissionPreview()
  const seq = submissionPreviewSeq
  const reportId = detail.value?.report_id
  const file = detail.value?.submission_files?.[index]
  if (!reportId || !file) return
  const fmt = formatOfSubmission(file)
  const isImage = IMAGE_PREVIEW_FORMATS.includes(fmt)
  const isDocument = DOCUMENT_PREVIEW_FORMATS.includes(fmt)
  if (!isImage && !isDocument) {
    submissionPreviewError.value = '该文件格式暂不支持在线预览，请点击上方链接预览或下载原文件'
    return
  }
  submissionPreviewLoading.value = true
  try {
    const blob = await getSubmissionFilePreview(reportId, index, 'blob')
    if (seq !== submissionPreviewSeq || reportFileIndex.value !== index) return
    if (isImage) {
      const imageBlob = blob instanceof Blob ? blob : new Blob([blob])
      submissionPreviewUrl.value = URL.createObjectURL(imageBlob)
      submissionPreviewKind.value = 'image'
    } else {
      const pdfBlob = blob instanceof Blob
        ? new Blob([blob], { type: 'application/pdf' })
        : new Blob([blob], { type: 'application/pdf' })
      submissionPreviewUrl.value = URL.createObjectURL(pdfBlob)
      submissionPreviewKind.value = 'pdf'
    }
  } catch (e) {
    if (seq === submissionPreviewSeq) {
      submissionPreviewError.value = '文件预览加载失败，请点击上方「在线预览」或下载原文件查看'
    }
  } finally {
    if (seq === submissionPreviewSeq) submissionPreviewLoading.value = false
  }
}

function selectPreviewFile(index) {
  if (reportFileIndex.value === index) return
  reportFileIndex.value = index
  loadSubmissionPreview(index)
}

onBeforeUnmount(cleanupSubmissionPreview)

function formatSize(bytes) {
  const n = Number(bytes || 0)
  if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(2)} MB`
  if (n >= 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${n} B`
}

function formatList(formats) {
  return (formats || []).filter(Boolean).map((f) => String(f).toUpperCase()).join(' / ')
}

function formatDateTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString()
}

function qtypeLabel(qtype) {
  return {
    single: '单选题',
    multi: '多选题',
    judge: '判断题',
    fill: '填空题',
    short: '简答题'
  }[qtype] || qtype || '题目'
}

function completionLabel(summary) {
  const score = Number(summary?.score ?? 0)
  if (score >= 100) return '全部作答'
  if (score > 0) return '部分作答'
  return '未作答'
}

function completionTagType(summary) {
  const score = Number(summary?.score ?? 0)
  if (score >= 100) return 'success'
  if (score > 0) return 'warning'
  return 'danger'
}

function completionClass(score) {
  const n = Number(score ?? 0)
  if (n >= 100) return 'is-full'
  if (n > 0) return 'is-partial'
  return 'is-none'
}

const canOpenAssignment = computed(() => {
  const id = String(detail.value?.assignment_id || '')
  return Boolean(id && !id.startsWith('notice_'))
})

function goAssignment() {
  const id = detail.value?.assignment_id
  if (!id) return
  detailVisible.value = false
  router.push({ path: '/assignments', query: { assignment: String(id) } })
}

function documentBasename(path) {
  return String(path || '').split(/[\\/]/).pop() || ''
}

function fileFormatTagType(format) {
  const f = String(format || '').toLowerCase()
  if (f === 'pdf') return 'danger'
  if (f === 'docx' || f === 'doc') return 'success'
  if (f === 'txt' || f === 'md' || f === 'markdown') return 'info'
  return 'primary'
}

function buildDocumentList(details) {
  const docs = []
  for (const report of details) {
    if (!report) continue
    const common = {
      reportId: report.report_id,
      title: report.assignment_title || '未命名报告',
      courseName: report.course_name || '',
      createdAt: report.created_at
    }
    const seenNames = new Set()
    const files = Array.isArray(report.submission_files) ? report.submission_files : []
    files.forEach((file, index) => {
      const format = String(file.format || '').toLowerCase()
      const filename = file.filename || documentBasename(file.path) || `提交文件-${index + 1}`
      seenNames.add(`${format}::${filename.toLowerCase()}`)
      docs.push({
        ...common,
        key: `${report.report_id}:sub:${index}`,
        format,
        filename,
        size: Number(file.size || 0),
        sourceType: 'submission',
        sourceLabel: '提交文件',
        index
      })
    })
    if (report.docx_path) {
      const filename = documentBasename(report.docx_path)
      const docxKey = `docx::${filename.toLowerCase()}`
      if (filename && !seenNames.has(docxKey)) {
        docs.push({
          ...common,
          key: `${report.report_id}:docx`,
          format: 'docx',
          filename,
          size: 0,
          sourceType: 'docx',
          sourceLabel: '报告文档',
          index: 0
        })
      }
    }
  }
  docs.sort((a, b) => {
    const ta = new Date(a.createdAt).getTime()
    const tb = new Date(b.createdAt).getTime()
    return (Number.isNaN(tb) ? 0 : tb) - (Number.isNaN(ta) ? 0 : ta)
  })
  return docs
}

async function openDocumentsDialog() {
  documentsVisible.value = true
  documentsLoading.value = true
  documentsError.value = ''
  try {
    const details = await Promise.all(reports.value.map((r) => getReport(r.report_id)))
    documentsList.value = buildDocumentList(details)
  } catch (e) {
    documentsError.value = '文档列表加载失败，请稍后重试'
    documentsList.value = []
  } finally {
    documentsLoading.value = false
  }
}

async function downloadDocument(doc) {
  try {
    const blob = doc.sourceType === 'docx'
      ? await downloadReportDocx(doc.reportId)
      : await downloadSubmissionFile(doc.reportId, doc.index)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = doc.filename || '生成文档'
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success(`已下载 ${doc.filename || '生成文档'}`)
  } catch (e) {
    /* 请求层已统一提示 */
  }
}

async function loadFromQuery() {
  await loadReports()
  const reportId = String(route.query.report || '').trim()
  if (!reportId) return
  const row = reports.value.find((r) => String(r.report_id) === reportId)
  if (row) {
    await openDetail(row)
  } else {
    ElMessage.warning('未找到对应的作业报告，可能已被清理')
  }
  router.replace({ path: '/reports' })
}

onMounted(loadFromQuery)
</script>

<template>
  <div class="page-shell">
    <div class="page-hero">
      <div>
        <div class="page-eyebrow">Reports</div>
        <h2 class="page-hero-title">报告中心</h2>
        <div class="page-hero-sub">
          查看每次 AI 代做生成的文字报告、文档预览与提交文件。
        </div>
      </div>
      <div class="page-actions">
        <RefreshControls :on-refresh="loadReports" />
      </div>
    </div>

    <div class="report-stats">
      <div class="report-stat-card">
        <div class="report-stat-label">报告总数</div>
        <div class="report-stat-value">{{ reportStats.total }}</div>
        <div class="report-stat-sub">全部已生成的作答报告</div>
      </div>
      <div class="report-stat-card">
        <div class="report-stat-label">课程数量</div>
        <div class="report-stat-value">{{ reportStats.courses }}</div>
        <div class="report-stat-sub">已产生报告的课程</div>
      </div>
      <div
        class="report-stat-card report-stat-card-clickable"
        role="button"
        tabindex="0"
        title="点击查看全部生成文档"
        @click="openDocumentsDialog"
        @keydown.enter="openDocumentsDialog"
        @keydown.space.prevent="openDocumentsDialog"
      >
        <div class="report-stat-label">生成文档总数</div>
        <div class="report-stat-value">{{ reportStats.documentTotal }}</div>
        <div class="report-stat-sub report-stat-sub-docs">
          <span>{{ reportStats.documentFormats }}</span>
          <span class="report-stat-action">查看全部 →</span>
        </div>
      </div>
      <div class="report-stat-card">
        <div class="report-stat-label">平均作答完成度</div>
        <div class="report-stat-value">{{ reportStats.avgScore }}</div>
        <div class="report-stat-sub">全部报告的作答完成比例均值</div>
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
            <span class="filter-label">提交文件格式</span>
            <el-select v-model="filterFormat" placeholder="全部格式" clearable>
              <el-option
                v-for="f in formatOptions"
                :key="f"
                :label="String(f).toUpperCase()"
                :value="f"
              />
              <el-option label="无提交文件" value="__none__" />
            </el-select>
          </div>
          <div class="filter-field">
            <span class="filter-label">报告类型</span>
            <el-select v-model="filterType" placeholder="全部类型" clearable>
              <el-option label="在线作答" value="online" />
              <el-option label="文档报告（DOCX）" value="docx" />
              <el-option label="含提交文件" value="submission" />
            </el-select>
          </div>
          <div class="filter-field filter-field-wide">
            <span class="filter-label">搜索</span>
            <el-input v-model="filterKeyword" placeholder="搜索作业标题 / 课程" clearable>
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
          </div>
          <div class="filter-field filter-field-wide">
            <span class="filter-label">生成日期范围</span>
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
            <el-select v-model="reportSort">
              <el-option label="最新生成" value="newest" />
              <el-option label="最早生成" value="oldest" />
              <el-option label="按作答完成度" value="score" />
              <el-option label="按标题" value="title" />
            </el-select>
          </div>
        </div>
      </div>

      <div class="list-table-head">
        <div>
          <div class="surface-title">全部报告</div>
          <div class="surface-sub">点击任意一行或报告标题，查看作答详情、报告预览与提交文件</div>
        </div>
        <span class="list-count">
          {{ loading && !loadedOnce ? '加载中…' : `共 ${filteredReports.length} 份` }}
        </span>
      </div>
      <div v-if="loading && !loadedOnce" class="table-skeleton">
        <div v-for="n in 6" :key="n" class="skeleton-row">
          <span class="skeleton-block" style="width: 15%"></span>
          <span class="skeleton-block" style="width: 26%"></span>
          <span class="skeleton-block" style="width: 11%; margin-left: auto"></span>
          <span class="skeleton-block" style="width: 9%"></span>
          <span class="skeleton-block" style="width: 13%"></span>
          <span class="skeleton-block" style="width: 7%"></span>
        </div>
      </div>
      <el-table
        v-else
        :data="pagedReports"
        row-key="report_id"
        row-class-name="clickable-row"
        class="content-fade"
        @row-click="openDetail"
      >
        <template #empty>
          <el-empty description="暂无报告" :image-size="80" />
        </template>
        <el-table-column label="课程" width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="course-cell">{{ row.course_name || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="报告标题" min-width="260" show-overflow-tooltip>
          <template #default="{ row }">
            <el-link type="primary" :underline="false" @click.stop="openDetail(row)">
              {{ row.assignment_title || '未命名报告' }}
            </el-link>
          </template>
        </el-table-column>
        <el-table-column label="提交文件" width="170">
          <template #default="{ row }">
            <el-tag v-if="row.submission_formats?.length" size="small" type="success" effect="plain">
              {{ formatList(row.submission_formats) }}
            </el-tag>
            <span v-else class="text-muted">在线作答</span>
          </template>
        </el-table-column>
        <el-table-column label="作答完成度" width="180">
          <template #default="{ row }">
            <div v-if="row.score != null" class="report-completion-cell" :class="completionClass(row.score)">
              <div class="report-completion-head">
                <span class="report-completion-value">{{ row.score }}%</span>
                <span v-if="row.total != null" class="report-completion-total">共 {{ row.total }} 题</span>
              </div>
              <div class="report-completion-track">
                <div
                  class="report-completion-fill"
                  :style="{ width: `${Math.min(100, Math.max(0, Number(row.score) || 0))}%` }"
                ></div>
              </div>
            </div>
            <span v-else class="text-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="生成时间" width="190" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="table-time">{{ formatDateTime(row.created_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100" align="right">
          <template #default="{ row }">
            <el-button type="primary" link size="small" @click.stop="openDetail(row)">查看详情</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="filteredReports.length" class="list-pagination">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="filteredReports.length"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="onPageChange"
          @size-change="onPageChange"
        />
      </div>
    </section>

    <el-dialog
      v-model="detailVisible"
      class="detail-dialog report-dialog"
      width="1180px"
      align-center
      :close-on-click-modal="true"
      @closed="cleanupSubmissionPreview"
    >
      <template #header>
        <div class="detail-dialog-head">
          <div class="detail-dialog-top">
            <span class="detail-dialog-title">{{ detail?.assignment_title || '报告详情' }}</span>
            <el-tag v-if="detail" size="small" type="primary" effect="light">AI 报告</el-tag>
          </div>
          <div v-if="detail" class="detail-dialog-sub">
            <span>{{ detail.course_name }}</span>
            <span v-if="detail.created_at" class="detail-dialog-dot">·</span>
            <span v-if="detail.created_at">{{ formatDateTime(detail.created_at) }}</span>
          </div>
        </div>
      </template>

      <div class="report-shell">
        <div v-if="detailLoading && !detail" class="report-skeleton">
          <aside class="report-skeleton-side">
            <div class="skeleton-block sk-report-score"></div>
            <div class="skeleton-block sk-line" style="width: 64%"></div>
            <div class="skeleton-block sk-line" style="width: 48%"></div>
            <div class="skeleton-block sk-line" style="width: 58%"></div>
          </aside>
          <main class="report-skeleton-main">
            <div class="skeleton-block sk-tab"></div>
            <div class="skeleton-block sk-report-body"></div>
          </main>
        </div>
        <template v-else-if="detail">
          <aside class="report-side">
            <section class="report-side-section report-score-card">
              <div class="report-side-label">作答完成度</div>
              <div class="report-score">
                {{ detail.summary.score }}<span>%</span>
              </div>
              <div class="report-completion-sub">
                已作答 {{ detail.summary.answered ?? 0 }} / {{ detail.summary.total ?? 0 }} 题
              </div>
              <el-tag
                size="small"
                :type="completionTagType(detail.summary)"
                effect="plain"
              >
                {{ completionLabel(detail.summary) }}
              </el-tag>
            </section>

            <section class="report-side-section">
              <div class="report-side-label">报告信息</div>
              <div class="kv-list">
                <div class="kv-row">
                  <span class="kv-key">课程</span>
                  <span class="kv-val">{{ detail.course_name }}</span>
                </div>
                <div class="kv-row">
                  <span class="kv-key">AI 提供方</span>
                  <span class="kv-val">{{ detail.summary.provider }}</span>
                </div>
                <div class="kv-row">
                  <span class="kv-key">模型</span>
                  <span class="kv-val">{{ detail.summary.model }}</span>
                </div>
                <div class="kv-row">
                  <span class="kv-key">耗时</span>
                  <span class="kv-val">{{ detail.summary.elapsed_seconds }} s</span>
                </div>
                <div class="kv-row">
                  <span class="kv-key">提交策略</span>
                  <span class="kv-val">{{ detail.summary.auto_submit ? '自动提交' : '人工审核' }}</span>
                </div>
              </div>
            </section>

            <section v-if="detail.submission_requirement" class="report-side-section">
              <div class="report-side-label">提交形式理解</div>
              <div class="report-note">{{ detail.submission_requirement }}</div>
            </section>

            <section v-if="detail.submission_files?.length" class="report-side-section">
              <div class="report-side-label">提交文件</div>
              <div
                v-for="(file, index) in detail.submission_files"
                :key="file.path || file.filename"
                class="report-file"
              >
                <div class="report-file-top">
                  <el-tag size="small" type="success" effect="plain">
                    {{ String(file.format || '').toUpperCase() }}
                  </el-tag>
                  <span
                    class="report-file-name clickable-file"
                    :title="file.filename"
                    @click="openFilePreview(file, index)"
                  >
                    {{ file.filename }}
                  </span>
                </div>
                <div class="report-file-bottom">
                  <span class="report-file-size">{{ formatSize(file.size) }}</span>
                  <div class="report-file-actions">
                    <el-button type="primary" link size="small" @click="openFilePreview(file, index)">
                      在线预览
                    </el-button>
                    <el-button type="primary" link size="small" @click="downloadSubmission(file, index)">
                      下载
                    </el-button>
                  </div>
                </div>
              </div>
            </section>
          </aside>

          <main class="report-main">
            <el-tabs v-model="activeTab" class="report-tabs">
              <el-tab-pane v-if="detail.submission_files?.length" name="file">
                <template #label>
                  <span>文件预览</span>
                  <span class="report-tab-count">{{ detail.submission_files.length }}</span>
                </template>
                <div class="report-file-preview">
                  <div v-if="detail.submission_files.length > 1" class="report-preview-files">
                    <el-button
                      v-for="(file, idx) in detail.submission_files"
                      :key="file.path || file.filename || idx"
                      size="small"
                      :type="idx === reportFileIndex ? 'primary' : 'default'"
                      plain
                      @click="selectPreviewFile(idx)"
                    >
                      {{ String(file.format || '').toUpperCase() }} · {{ file.filename }}
                    </el-button>
                  </div>
                  <div v-if="currentPreviewFile" class="report-preview-toolbar">
                    <div class="report-preview-fileinfo">
                      <el-tag size="small" type="success" effect="plain">
                        {{ String(currentPreviewFile.format || '').toUpperCase() }}
                      </el-tag>
                      <span class="report-preview-filename" :title="currentPreviewFile.filename">
                        {{ currentPreviewFile.filename }}
                      </span>
                      <span class="report-preview-size">{{ formatSize(currentPreviewFile.size) }}</span>
                    </div>
                    <div class="report-preview-links">
                      <el-link
                        type="primary"
                        :underline="false"
                        @click="openFilePreview(currentPreviewFile, reportFileIndex)"
                      >
                        在线预览 ↗
                      </el-link>
                      <el-link
                        v-if="submissionPreviewUrl"
                        type="primary"
                        :underline="false"
                        :href="submissionPreviewUrl"
                        target="_blank"
                        rel="noopener"
                      >
                        新窗口打开预览 ↗
                      </el-link>
                      <el-link
                        type="primary"
                        :underline="false"
                        @click="downloadSubmission(currentPreviewFile, reportFileIndex)"
                      >
                        下载原文件
                      </el-link>
                    </div>
                  </div>
                  <div v-loading="submissionPreviewLoading" class="report-preview-content">
                    <el-empty
                      v-if="submissionPreviewError"
                      :description="submissionPreviewError"
                      :image-size="80"
                    >
                      <el-button
                        type="primary"
                        plain
                        @click="openFilePreview(currentPreviewFile, reportFileIndex)"
                      >
                        打开预览弹窗
                      </el-button>
                    </el-empty>
                    <iframe
                      v-else-if="submissionPreviewKind === 'pdf' && submissionPreviewUrl"
                      :src="submissionPreviewUrl"
                      class="report-preview-frame"
                      title="提交文件在线预览"
                    ></iframe>
                    <div
                      v-else-if="submissionPreviewKind === 'image' && submissionPreviewUrl"
                      class="report-preview-image-wrap"
                    >
                      <img
                        :src="submissionPreviewUrl"
                        class="report-preview-image"
                        alt="提交文件图片预览"
                      />
                    </div>
                    <el-empty
                      v-else-if="!submissionPreviewLoading"
                      description="正在准备预览…"
                      :image-size="60"
                    />
                  </div>
                </div>
              </el-tab-pane>
              <el-tab-pane name="answers">
                <template #label>
                  <span>作答详情</span>
                  <span v-if="detail.answers?.length" class="report-tab-count">{{ detail.answers.length }}</span>
                </template>
                <div v-if="!detail.answers?.length" class="report-answers-empty">
                  <el-empty description="该报告没有逐题作答记录" :image-size="72" />
                </div>
                <div v-else class="report-answers">
                  <article
                    v-for="(q, idx) in detail.answers"
                    :key="q.index ?? idx"
                    class="report-answer-card"
                  >
                    <div class="report-answer-head">
                      <span class="report-answer-no">第 {{ q.index ?? idx + 1 }} 题</span>
                      <el-tag size="small" effect="plain">{{ qtypeLabel(q.qtype) }}</el-tag>
                      <el-tag
                        v-if="q.confidence != null"
                        size="small"
                        type="info"
                        effect="plain"
                        class="report-answer-conf"
                      >
                        置信度 {{ Math.round(Number(q.confidence) * 100) }}%
                      </el-tag>
                    </div>
                    <div class="report-answer-question">{{ q.title || '（无题干）' }}</div>
                    <div v-if="q.options?.length" class="report-answer-options">
                      <div v-for="(opt, oi) in q.options" :key="oi" class="report-answer-option">
                        {{ opt }}
                      </div>
                    </div>
                    <div class="report-answer-answer">
                      <div class="report-answer-label">AI 作答</div>
                      <div class="report-answer-text">{{ q.answer || '（未作答）' }}</div>
                    </div>
                    <details v-if="q.thinking" class="report-answer-fold">
                      <summary>AI 思考过程</summary>
                      <div class="report-answer-text report-answer-thinking">{{ q.thinking }}</div>
                    </details>
                    <div v-if="q.reason" class="report-answer-reason">
                      <span class="report-answer-reason-label">解答原因</span>{{ q.reason }}
                    </div>
                  </article>
                </div>
              </el-tab-pane>
              <el-tab-pane name="markdown">
                <template #label>
                  <span>文字报告</span>
                  <span class="report-tab-md">Markdown</span>
                </template>
                <div class="report-md">
                  <div v-if="renderedMarkdown" class="md-body" v-html="renderedMarkdown"></div>
                  <el-empty v-else description="暂无文字报告" :image-size="72" />
                </div>
              </el-tab-pane>
              <el-tab-pane
                v-if="detail.docx_path"
                label="文件对比"
                name="preview"
              >
                <div v-loading="previewLoading" class="preview-box">
                  <div v-if="previewHtml" class="preview-compare" :class="{ single: !hasSource }">
                    <div v-if="hasSource" class="preview-col">
                      <div class="preview-col-title">原始模板（未修改）</div>
                      <iframe
                        v-if="sourcePreviewHtml"
                        :srcdoc="sourcePreviewHtml"
                        class="preview-frame"
                        sandbox="allow-same-origin"
                      ></iframe>
                    </div>
                    <div class="preview-col">
                      <div class="preview-col-title">AI 完成后文件</div>
                      <iframe
                        :srcdoc="previewHtml"
                        class="preview-frame"
                        sandbox="allow-same-origin"
                      ></iframe>
                    </div>
                  </div>
                  <el-empty v-else-if="!previewLoading" description="暂无预览" :image-size="80" />
                </div>
              </el-tab-pane>
            </el-tabs>
          </main>
        </template>
      </div>

      <template #footer>
        <div class="dialog-footer">
          <el-button class="dialog-close-btn" @click="detailVisible = false">关闭</el-button>
          <div class="dialog-footer-actions">
            <el-button @click="downloadMarkdown">下载 Markdown</el-button>
            <el-button
              v-if="canOpenAssignment"
              type="primary"
              plain
              @click="goAssignment"
            >
              查看原作业
            </el-button>
            <el-button
              v-if="detail?.docx_path"
              type="success"
              plain
              @click="downloadDocx"
            >
              下载 DOCX 文档
            </el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <el-dialog
      v-model="documentsVisible"
      width="980px"
      align-center
      class="documents-dialog"
      :close-on-click-modal="true"
    >
      <template #header>
        <div class="documents-dialog-head">
          <div class="documents-dialog-title">生成文档总览</div>
          <div class="documents-dialog-sub">
            共 {{ documentsList.length }} 份文档 · {{ reportStats.documentFormats }}
          </div>
        </div>
      </template>
      <div v-loading="documentsLoading" class="documents-body">
        <el-table
          v-if="documentsList.length"
          :data="documentsList"
          row-key="key"
          max-height="480"
          class="documents-table"
        >
          <el-table-column label="所属报告" min-width="220" show-overflow-tooltip>
            <template #default="{ row }">
              <div class="doc-report-title">{{ row.title }}</div>
              <div class="doc-report-sub">
                {{ row.courseName || '—' }} · {{ formatDateTime(row.createdAt) }}
              </div>
            </template>
          </el-table-column>
          <el-table-column label="类型" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="fileFormatTagType(row.format)" effect="plain">
                {{ String(row.format || '').toUpperCase() }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="文件名" min-width="260" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="doc-file-name">{{ row.filename }}</span>
            </template>
          </el-table-column>
          <el-table-column label="大小" width="95">
            <template #default="{ row }">
              <span class="text-muted">{{ row.size ? formatSize(row.size) : '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="来源" width="100">
            <template #default="{ row }">
              <span class="text-muted">{{ row.sourceLabel }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="90" align="right">
            <template #default="{ row }">
              <el-button type="primary" link size="small" @click="downloadDocument(row)">下载</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-empty
          v-else-if="!documentsLoading"
          :description="documentsError || '暂无生成文档'"
          :image-size="80"
        />
        <div v-else class="documents-loading-placeholder"></div>
      </div>
      <template #footer>
        <div class="dialog-footer">
          <el-button class="dialog-close-btn" @click="documentsVisible = false">关闭</el-button>
        </div>
      </template>
    </el-dialog>

    <FilePreviewDialog
      v-model="filePreviewVisible"
      :report-id="detail?.report_id || ''"
      :file="filePreviewFile"
      :index="filePreviewIndex"
    />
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
.report-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}
.report-stat-card {
  padding: 15px 18px;
  border-radius: var(--app-card-radius);
  border: 1px solid var(--app-border);
  background: var(--el-bg-color);
  box-shadow: var(--app-card-shadow);
}
.report-stat-card-clickable {
  cursor: pointer;
  transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
}
.report-stat-card-clickable:hover {
  transform: translateY(-1px);
  border-color: var(--el-color-primary-light-5);
  box-shadow: 0 8px 22px rgba(99, 102, 241, 0.14);
}
.report-stat-card-clickable:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}
.report-stat-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}
.report-stat-value {
  margin-top: 5px;
  font-size: 26px;
  font-weight: 700;
  line-height: 1.2;
  color: var(--el-text-color-primary);
  font-variant-numeric: tabular-nums;
}
.report-stat-sub {
  margin-top: 5px;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
.report-stat-sub-docs {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.report-stat-action {
  flex-shrink: 0;
  color: var(--brand-primary);
  font-weight: 600;
  white-space: nowrap;
}
.documents-dialog-head {
  min-width: 0;
  padding-right: 24px;
}
.documents-dialog-title {
  font-size: 17px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--el-text-color-primary);
}
.documents-dialog-sub {
  margin-top: 5px;
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
.documents-body {
  min-height: 220px;
}
.doc-report-title {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--el-text-color-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.doc-report-sub {
  margin-top: 3px;
  font-size: 11.5px;
  line-height: 1.4;
  color: var(--el-text-color-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.doc-file-name {
  font-size: 12.5px;
  color: var(--el-text-color-regular);
}
.documents-loading-placeholder {
  height: 220px;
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
.report-completion-cell {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  max-width: 140px;
  min-width: 0;
}
.report-completion-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.report-completion-value {
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.2;
  color: var(--el-color-success);
  font-variant-numeric: tabular-nums;
}
.report-completion-total {
  font-size: 11.5px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}
.report-completion-track {
  width: 100%;
  height: 5px;
  border-radius: 999px;
  background: var(--el-fill-color-darker, var(--el-fill-color));
  overflow: hidden;
}
.report-completion-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--el-color-success);
  transition: width 0.3s ease;
}
.report-completion-cell.is-partial .report-completion-value {
  color: var(--el-color-warning);
}
.report-completion-cell.is-partial .report-completion-fill {
  background: var(--el-color-warning);
}
.report-completion-cell.is-none .report-completion-value {
  color: var(--el-color-danger);
}
.report-completion-cell.is-none .report-completion-fill {
  background: var(--el-color-danger);
}
:deep(.clickable-row) {
  cursor: pointer;
}
.course-cell {
  color: var(--el-text-color-regular);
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
.table-time {
  color: var(--el-text-color-secondary);
}
@media (max-width: 1200px) {
  .filter-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .report-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 760px) {
  .filter-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .report-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }
  .report-stat-card {
    padding: 12px 14px;
  }
}
.report-tab-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  margin-left: 6px;
  padding: 0 5px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 18px;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-lighter);
}
.report-file-preview {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 0;
}
.report-preview-files {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.report-preview-files .el-button {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}
.report-preview-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
}
.report-preview-fileinfo {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1;
}
.report-preview-filename {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.report-preview-size {
  flex-shrink: 0;
  font-size: 11.5px;
  color: var(--el-text-color-secondary);
}
.report-preview-links {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  flex-shrink: 0;
}
.report-preview-content {
  position: relative;
  height: clamp(360px, 54vh, 600px);
  border-radius: 10px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.report-preview-content :deep(.el-empty) {
  margin: auto;
}
.report-preview-frame {
  width: 100%;
  height: 100%;
  flex: 1;
  border: none;
  background: #fff;
}
.report-preview-image-wrap {
  flex: 1;
  overflow: auto;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: 12px;
  background: #fff;
}
.report-preview-image {
  max-width: 100%;
  height: auto;
  display: block;
}
.report-answers {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.report-answers-empty {
  padding: 30px 0;
}
.report-answer-card {
  padding: 16px 18px;
  border-radius: 12px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
}
.report-answer-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.report-answer-no {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--el-text-color-primary);
}
.report-answer-conf {
  margin-left: 0;
}
.report-answer-question {
  margin-top: 10px;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.75;
  color: var(--el-text-color-primary);
  white-space: pre-wrap;
  word-break: break-word;
}
.report-answer-options {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  font-size: 13px;
  line-height: 1.65;
  color: var(--el-text-color-regular);
}
.report-answer-option {
  white-space: pre-wrap;
  word-break: break-word;
}
.report-answer-answer {
  margin-top: 12px;
}
.report-answer-label {
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}
.report-answer-text {
  font-size: 13.5px;
  line-height: 1.85;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
  word-break: break-word;
}
.report-answer-fold {
  margin-top: 10px;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
}
.report-answer-fold summary {
  cursor: pointer;
  user-select: none;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}
.report-answer-fold summary:hover {
  color: var(--brand-primary);
}
.report-answer-thinking {
  margin-top: 8px;
  font-size: 12.5px;
  line-height: 1.75;
}
.report-answer-reason {
  margin-top: 10px;
  padding-top: 9px;
  border-top: 1px dashed var(--el-border-color-lighter);
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
  white-space: pre-wrap;
  word-break: break-word;
}
.report-answer-reason-label {
  margin-right: 6px;
  font-weight: 600;
  color: var(--el-text-color-regular);
}
.detail-dialog-head {
  min-width: 0;
}
.detail-dialog-top {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  padding-right: 28px;
}
.detail-dialog-title {
  font-size: 18px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--el-text-color-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.detail-dialog-sub {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  font-size: 12.5px;
  color: var(--el-text-color-secondary);
}
.detail-dialog-dot {
  color: var(--el-text-color-placeholder);
}
.report-shell {
  display: flex;
  height: clamp(420px, 74vh, 760px);
  background: var(--el-bg-color);
}
.report-skeleton {
  display: flex;
  width: 100%;
  height: 100%;
}
.report-skeleton-side {
  display: flex;
  flex-direction: column;
  gap: 12px;
  width: 310px;
  flex: 0 0 310px;
  box-sizing: border-box;
  padding: 16px;
  background: var(--el-fill-color-lighter);
  border-right: 1px solid var(--el-border-color-lighter);
}
.report-skeleton-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 24px;
}
.sk-report-score {
  width: 100%;
  height: 108px;
  border-radius: 12px;
}
.sk-report-body {
  width: 100%;
  flex: 1;
  border-radius: 12px;
}
@media (max-width: 900px) {
  .report-skeleton {
    flex-direction: column;
  }
  .report-skeleton-side {
    width: 100%;
    flex: none;
    border-right: none;
    border-bottom: 1px solid var(--el-border-color-lighter);
  }
}
.report-side {
  width: 310px;
  flex: 0 0 310px;
  box-sizing: border-box;
  padding: 16px 16px 20px;
  background: var(--el-fill-color-lighter);
  border-right: 1px solid var(--el-border-color-lighter);
  overflow-y: auto;
  scrollbar-width: thin;
}
.report-side-section {
  padding: 0 0 14px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.report-side-section:last-child {
  padding-bottom: 0;
  margin-bottom: 0;
  border-bottom: none;
}
.report-side-label {
  margin-bottom: 9px;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: var(--el-text-color-secondary);
}
.report-score-card {
  padding: 14px;
  margin-bottom: 16px;
  border-radius: 12px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
}
.report-score-card .report-side-label {
  margin-bottom: 4px;
}
.report-score {
  margin-bottom: 10px;
  font-size: 30px;
  font-weight: 700;
  line-height: 1.2;
  color: var(--el-text-color-primary);
}
.report-score span {
  margin-left: 4px;
  font-size: 14px;
  font-weight: 500;
  color: var(--el-text-color-secondary);
}
.report-completion-sub {
  margin: -4px 0 10px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.report-note {
  padding: 9px 10px;
  border-radius: 8px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
  word-break: break-word;
}
.report-file {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px 9px;
  margin-bottom: 6px;
  border-radius: 8px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
}
.report-file:last-child {
  margin-bottom: 0;
}
.report-file-top {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.report-file-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  color: var(--el-text-color-primary);
}
.report-file-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.report-file-size {
  font-size: 11px;
  color: var(--el-text-color-secondary);
}
.report-file-actions {
  display: flex;
  align-items: center;
  gap: 2px;
}
.report-file-actions .el-button + .el-button {
  margin-left: 0;
}
.report-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--el-bg-color);
}
.report-tabs {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.report-tabs :deep(.el-tabs__header) {
  margin: 0;
  padding: 0 24px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  flex-shrink: 0;
}
.report-tabs :deep(.el-tabs__nav-wrap::after) {
  display: none;
}
.report-tabs :deep(.el-tabs__item) {
  height: 48px;
  line-height: 48px;
  font-size: 14px;
}
.report-tabs :deep(.el-tabs__content) {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 18px 24px 24px;
  scrollbar-width: thin;
}
.report-tab-md {
  display: inline-block;
  margin-left: 5px;
  padding: 0 5px;
  border-radius: 4px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color);
  color: var(--el-text-color-secondary);
  font-size: 10px;
  line-height: 16px;
  font-weight: 500;
  vertical-align: 1px;
}
.report-md {
  min-height: 240px;
}
.md-body {
  padding: 20px 24px;
  border-radius: 12px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
  color: var(--el-text-color-regular);
  font-size: 13.5px;
  line-height: 1.85;
  word-break: break-word;
}
.md-body :deep(h1),
.md-body :deep(h2),
.md-body :deep(h3),
.md-body :deep(h4),
.md-body :deep(h5),
.md-body :deep(h6) {
  margin: 18px 0 10px;
  line-height: 1.45;
  font-weight: 700;
  color: var(--el-text-color-primary);
}
.md-body :deep(h1) {
  margin-top: 0;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  font-size: 21px;
}
.md-body :deep(h2) {
  font-size: 18px;
}
.md-body :deep(h3) {
  font-size: 15.5px;
}
.md-body :deep(h4) {
  font-size: 14px;
}
.md-body :deep(p) {
  margin: 0 0 12px;
}
.md-body :deep(p:last-child) {
  margin-bottom: 0;
}
.md-body :deep(ul),
.md-body :deep(ol) {
  margin: 8px 0 14px;
  padding-left: 24px;
}
.md-body :deep(li) {
  margin: 4px 0;
  line-height: 1.82;
}
.md-body :deep(strong) {
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.md-body :deep(del) {
  opacity: 0.65;
}
.md-body :deep(code) {
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--el-fill-color);
  border: 1px solid var(--el-border-color-lighter);
  font-family: Consolas, 'Courier New', monospace;
  font-size: 12.5px;
  color: var(--el-text-color-regular);
}
.md-body :deep(pre.md-code) {
  margin: 10px 0 14px;
  padding: 14px 16px;
  border-radius: 10px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
  overflow-x: auto;
  white-space: pre;
  font-size: 12.5px;
  line-height: 1.68;
}
.md-body :deep(pre.md-code code) {
  padding: 0;
  border: none;
  background: transparent;
  font-family: Consolas, 'Courier New', monospace;
  font-size: inherit;
  color: var(--el-text-color-regular);
}
.md-body :deep(hr) {
  margin: 18px 0;
  border: none;
  border-top: 1px solid var(--el-border-color-lighter);
}
.md-body :deep(blockquote) {
  margin: 10px 0;
  padding: 8px 12px;
  border-left: 3px solid var(--brand-primary);
  border-radius: 0 8px 8px 0;
  background: var(--el-fill-color);
  color: var(--el-text-color-secondary);
}
.md-body :deep(a) {
  color: var(--brand-primary);
  text-decoration: none;
}
.md-body :deep(a:hover) {
  text-decoration: underline;
}
.md-body :deep(.md-table-wrap) {
  margin: 12px 0;
  overflow-x: auto;
}
.md-body :deep(table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
  line-height: 1.7;
}
.md-body :deep(th),
.md-body :deep(td) {
  padding: 8px 10px;
  border: 1px solid var(--el-border-color-lighter);
  text-align: left;
  vertical-align: top;
}
.md-body :deep(th) {
  background: var(--el-fill-color);
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.preview-box {
  min-height: 400px;
}
.preview-compare {
  display: flex;
  gap: 14px;
}
.preview-col {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.preview-col-title {
  padding: 8px 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-bottom: none;
  border-radius: 10px 10px 0 0;
  background: var(--el-fill-color-lighter);
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}
.preview-frame {
  width: 100%;
  height: 520px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 0 0 10px 10px;
  background: var(--el-bg-color);
}
.clickable-file {
  cursor: pointer;
}
.clickable-file:hover {
  color: var(--el-color-primary);
}
@media (max-width: 900px) {
  .report-shell {
    flex-direction: column;
    height: auto;
    max-height: 76vh;
    overflow-y: auto;
  }
  .report-side {
    width: 100%;
    flex: none;
    border-right: none;
    border-bottom: 1px solid var(--el-border-color-lighter);
    overflow-y: visible;
  }
  .report-main {
    overflow: visible;
  }
  .report-tabs :deep(.el-tabs__content) {
    overflow-y: visible;
  }
  .preview-compare {
    flex-direction: column;
  }
}
</style>
