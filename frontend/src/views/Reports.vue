<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import {
  listReports,
  getReport,
  downloadReportDocx,
  getReportPreviewHtml,
  downloadSubmissionFile
} from '@/api/report'
import RefreshControls from '@/components/RefreshControls.vue'
import FilePreviewDialog from '@/components/FilePreviewDialog.vue'

const reports = ref([])
const loading = ref(false)
const loadedOnce = ref(false)
const detailVisible = ref(false)
const detail = ref(null)
const detailLoading = ref(false)
const activeTab = ref('markdown')
const previewHtml = ref('')
const sourcePreviewHtml = ref('')
const previewLoading = ref(false)
const hasSource = ref(false)
const filePreviewVisible = ref(false)
const filePreviewFile = ref(null)
const filePreviewIndex = ref(0)

// ---- 列表筛选 / 排序 / 分页（与作业列表一致）----
const filterCourse = ref('')
const filterFormat = ref('')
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

watch([filterCourse, filterFormat, filterKeyword, filterDate, reportSort, pageSize], () => {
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
  detailVisible.value = true
  detailLoading.value = true
  detail.value = null
  activeTab.value = 'markdown'
  previewHtml.value = ''
  sourcePreviewHtml.value = ''
  hasSource.value = false
  try {
    detail.value = await getReport(row.report_id)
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

onMounted(loadReports)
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
              <el-option label="按预估得分" value="score" />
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
        empty-text="暂无报告"
        row-class-name="clickable-row"
        class="content-fade"
        @row-click="openDetail"
      >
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
            <el-tag v-if="row.docx_path" size="small" type="success" effect="plain" class="report-inline-tag">
              DOCX
            </el-tag>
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
        <el-table-column label="预估得分" width="130">
          <template #default="{ row }">
            <el-tag v-if="row.score != null" size="small" :type="row.score >= 80 ? 'success' : 'warning'" effect="plain">
              {{ row.score }} / {{ row.total }}
            </el-tag>
            <span v-else class="text-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="生成时间" width="190" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="table-time">{{ formatDateTime(row.created_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100" fixed="right" align="right">
          <template #default="{ row }">
            <el-button type="primary" link size="small" @click.stop="openDetail(row)">查看详情</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="filteredReports.length" class="list-pagination">
        <span class="list-count">共 {{ filteredReports.length }} 份</span>
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :page-sizes="[10, 20, 50]"
          :total="filteredReports.length"
          layout="sizes, prev, pager, next, jumper"
          background
          small
        />
      </div>
    </section>

    <el-dialog
      v-model="detailVisible"
      class="detail-dialog report-dialog"
      width="1180px"
      align-center
      :close-on-click-modal="false"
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
              <div class="report-side-label">预估得分</div>
              <div class="report-score">
                {{ detail.summary.score }}<span>/ {{ detail.summary.total }}</span>
              </div>
              <el-tag
                size="small"
                :type="detail.summary.score >= 80 ? 'success' : 'warning'"
                effect="plain"
              >
                {{ detail.summary.score >= 80 ? '表现良好' : '建议复核' }}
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
              <el-tab-pane label="文字报告" name="markdown">
                <div class="report-md">
                  <pre>{{ detail.markdown }}</pre>
                </div>
              </el-tab-pane>
              <el-tab-pane
                v-if="detail.docx_path"
                label="在线预览"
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
        <el-button
          v-if="detail?.docx_path"
          type="success"
          plain
          @click="downloadDocx"
        >
          下载 DOCX 文档
        </el-button>
        <el-button @click="downloadMarkdown">下载 Markdown</el-button>
        <el-button type="primary" @click="detailVisible = false">关闭</el-button>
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
.report-inline-tag {
  margin-left: 6px;
  vertical-align: 1px;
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
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 20px 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}
.table-time {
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
  .list-pagination {
    align-items: flex-start;
    flex-direction: column;
  }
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
.report-md pre {
  margin: 0;
  padding: 20px 24px;
  border-radius: 12px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  font-size: 13.5px;
  line-height: 1.85;
  color: var(--el-text-color-regular);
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
