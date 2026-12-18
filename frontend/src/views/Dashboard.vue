<script setup>
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  listAssignments,
  getAssignmentDetail,
  getAssignmentGrade,
  downloadAttachment,
  listAssignmentTemplates,
  uploadAssignmentTemplate,
  downloadAssignmentTemplate,
  deleteAssignmentTemplate,
  addAttachmentToTemplates,
  updateAssignmentTemplateRole,
  runAssignment,
  listTasks,
  getTask,
  reviewTask
} from '@/api/assignment'
import { getSettings } from '@/api/setting'
import { getReport, getReportPreviewHtml, downloadSubmissionFile } from '@/api/report'
import StatusTag from '@/components/StatusTag.vue'
import RefreshControls from '@/components/RefreshControls.vue'
import FilePreviewDialog from '@/components/FilePreviewDialog.vue'
import FileTypeIcon from '@/components/FileTypeIcon.vue'

const route = useRoute()
const router = useRouter()

const assignments = ref([])
const loadingAssignments = ref(false)
const loadedOnce = ref(false)

const tasks = ref([])
const autoSubmit = ref(false)
const templates = ref([])
const templateUploading = ref(false)
const templateDragOver = ref(false)
let templateDragDepth = 0
const templateRoleUpdatingId = ref('')
const filePreviewVisible = ref(false)
const filePreviewFile = ref(null)
const filePreviewIndex = ref(0)
const templatePreviewVisible = ref(false)
const templatePreviewFile = ref(null)
const attachmentPreviewVisible = ref(false)
const attachmentPreviewFile = ref(null)
const attachmentImportingId = ref('')
const TEMPLATE_ROLE_OPTIONS = [
  { value: 'template', label: '模板', action: '作为模板' },
  { value: 'example', label: '示例', action: '作为示例' },
  { value: 'reference', label: '参考资料', action: '作为参考资料' }
]
const TEMPLATE_ROLE_LABELS = { template: '模板', example: '示例', reference: '参考资料' }

// ---- 作业列表筛选 ----
const filterCourse = ref('')
const filterDeadline = ref([])
const filterStatus = ref('')
// ---- 排序（默认按创建时间）----
const assignmentSort = ref('created')

let taskPollingTimer = null

const courseOptions = computed(() => {
  const set = new Set(assignments.value.map((a) => a.course_name).filter(Boolean))
  return [...set]
})

const statusOptions = ['未提交', '已截止', '待重做', '待审核', '待批阅', '已完成']

// 作业状态排序权重：未提交 → 已截止 → 待重做 → 待审核 → 待批阅 → 已完成（最后）
const assignmentStatusWeight = { 未提交: 0, 已截止: 1, 待重做: 2, 待审核: 3, 待批阅: 4, 已完成: 5 }

function assignmentListPrimaryStatus(assignment) {
  const text = String(rowStatus(assignment)?.text || displayAssignmentStatus(assignment) || '')
  return text.split(' · ')[0].trim()
}

function matchesAssignmentFilterStatus(assignment, target) {
  if (!target) return true
  const rowText = String(rowStatus(assignment)?.text || displayAssignmentStatus(assignment) || '')
  const primary = rowText.split(' · ')[0].trim()
  if (primary === target) return true
  if (target === '已截止' && rowText.includes('已截止')) return true
  if (['未提交', '待重做'].includes(target) && displayAssignmentStatus(assignment) === target) {
    return true
  }
  return false
}

const filteredAssignments = computed(() => {
  const list = assignments.value.filter((a) => {
    if (filterCourse.value && a.course_name !== filterCourse.value) return false
    if (filterStatus.value && !matchesAssignmentFilterStatus(a, filterStatus.value)) return false
    if (filterDeadline.value?.length === 2 && a.deadline) {
      const day = String(a.deadline).slice(0, 10)
      if (day < filterDeadline.value[0] || day > filterDeadline.value[1]) return false
    }
    return true
  })
  if (assignmentSort.value === 'status') {
    list.sort(
      (a, b) =>
        (assignmentStatusWeight[assignmentListPrimaryStatus(a)] ?? 9) -
        (assignmentStatusWeight[assignmentListPrimaryStatus(b)] ?? 9)
    )
  } else if (assignmentSort.value === 'created') {
    // 按创建时间倒序（最新在前），无创建时间的放最后
    list.sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''))
  } else {
    // 默认按截止时间升序（越快到期越靠前），空值放最后
    list.sort((a, b) => (a.deadline || '9999').localeCompare(b.deadline || '9999'))
  }
  return list
})

// ---- 分页 ----
const assignmentPage = ref(1)
// 默认每页显示 10 条作业（完整列表可通过分页查看）
const assignmentPageSize = ref(10)

const pagedAssignments = computed(() => {
  const start = (assignmentPage.value - 1) * assignmentPageSize.value
  return filteredAssignments.value.slice(start, start + assignmentPageSize.value)
})

watch([filterCourse, filterDeadline, filterStatus, assignmentSort], () => {
  assignmentPage.value = 1
})

function onPageChange() {}

async function loadAssignments(silent = false, force = false) {
  if (!silent) loadingAssignments.value = true
  try {
    assignments.value = await listAssignments({ refresh: force, silentError: silent })
  } finally {
    if (!silent) loadingAssignments.value = false
  }
}

async function loadTasks(silent = false) {
  try {
    tasks.value = await listTasks({ silentError: silent })
  } catch (e) {
    /* 请求层已统一提示；自动刷新/轮询时静默 */
  }
}

async function loadSettings(silent = false) {
  try {
    const s = await getSettings({ silentError: silent })
    autoSubmit.value = s.auto_submit
  } catch (e) {
    /* 请求层已统一提示；自动刷新时静默 */
  }
}

// 统一刷新：作业 + 任务 + 设置（silent=true 用于自动刷新，不触发加载遮罩）
async function refreshAll(silent = false, manual = false) {
  try {
    await Promise.all([loadAssignments(silent, manual), loadTasks(silent), loadSettings(silent)])
  } catch (e) {
    /* 请求层已统一规范化并提示，避免未处理异常 */
  } finally {
    loadedOnce.value = true
  }
}

// 查找某作业的对应任务（优先进行中的，否则最新一条）
function taskForAssignment(assignmentId) {
  const list = tasks.value.filter((t) => t.assignment_id === assignmentId)
  if (!list.length) return null
  return (
    list.find((t) => ['pending', 'running', 'submitting'].includes(t.status)) || list[0]
  )
}

// 任务映射缓存：assignment_id -> 任务，避免模板里重复 filter
const taskMap = computed(() => {
  const map = new Map()
  for (const t of tasks.value) {
    const existing = map.get(t.assignment_id)
    if (!existing) {
      map.set(t.assignment_id, t)
    } else if (
      ['pending', 'running', 'submitting'].includes(t.status) &&
      !['pending', 'running', 'submitting'].includes(existing.status)
    ) {
      // 进行中的任务优先
      map.set(t.assignment_id, t)
    }
  }
  return map
})

// 状态列统一渲染：返回 { text, type }，始终用同一个 el-tag 避免高度跳变
function rowStatus(row) {
  const t = taskMap.value.get(row.assignment_id)
  const assignmentStatus = displayAssignmentStatus(row)
  const assignmentFinal = Boolean(assignmentStatus && isNonActionableStatus(assignmentStatus))
  if (t) {
    const map = {
      pending: { text: '排队中', type: 'info' },
      running: { text: '代做中', type: 'warning' },
      done: { text: '待审核', type: 'primary' },
      approved: { text: '已通过', type: 'success' },
      submitting: { text: '提交中', type: 'warning' },
      submitted: { text: '已提交', type: 'success' },
      failed: { text: '失败', type: 'danger' }
    }
    if (['pending', 'running', 'submitting'].includes(t.status)) {
      const base = map[t.status]
      if (isExpiredAssignment(row)) return { ...base, text: `${base.text} · 已截止` }
      return base
    }
    if (t.status === 'done') {
      if (assignmentStatus === '已完成') return { text: '已完成', type: 'success' }
      const base = map.done
      if (isExpiredAssignment(row)) return { ...base, text: '待审核 · 已截止' }
      return base
    }
    if (t.status === 'failed') {
      const base = map.failed
      if (isExpiredAssignment(row)) return { ...base, text: '失败 · 已截止' }
      return base
    }
    // 提交成功后优先展示作业在平台上的批阅状态：待批阅 → 已完成
    if (assignmentFinal) {
      return { text: assignmentStatus, type: statusType(assignmentStatus) }
    }
    return map[t.status] || { text: t.status, type: 'info' }
  }
  return {
    text: assignmentStatus,
    type: statusType(assignmentStatus)
  }
}

// ---- 作业详情 + 内联任务 ----
const detailVisible = ref(false)
const detailLoading = ref(false)
const detailData = ref(null)
const detailAssignment = ref(null)  // 当前查看的作业行
const currentTask = ref(null)       // 该作业对应的代做任务
const reviewing = ref(false)
const gradeData = ref(null)
const gradeLoading = ref(false)
const gradeError = ref('')
let gradeRequestSeq = 0
const assignmentDetailCache = new Map()
const canRun = computed(() => {
  const s = detailAssignment.value?.status
  return !!s && !isNonActionableStatus(s)
})

// 已完成 / 待批阅 / 已提交/审核中等非待办状态不可再次 AI 代做
function isNonActionableStatus(status) {
  const s = String(status || '').trim()
  if (!s) return false
  return ['已完成', '待批阅', '已批阅', '已提交', '已批改', '已通过', '已审核', '待审核', '审核中', '审批中']
    .some((word) => s.includes(word))
}

const showGradeTab = computed(() => {
  const task = currentTask.value
  if (task && ['submitted', 'approved'].includes(task.status)) return true
  const status = String(detailAssignment.value?.status || detailData.value?.status || '').trim()
  if (!status) return false
  return ['待批阅', '已完成', '已批阅', '已提交', '已批改', '已通过', '已审核', '待审核', '审核中', '审批中']
    .some((word) => status.includes(word))
})

const gradeSummaryChips = computed(() => {
  const summary = gradeData.value?.summary || {}
  return [
    ['correct', '正确'],
    ['wrong', '错误'],
    ['partial', '部分得分'],
    ['graded', '已评分'],
    ['ungraded', '待批阅']
  ]
    .filter(([key]) => Number(summary[key] || 0) > 0)
    .map(([key, label]) => ({ key, label, value: Number(summary[key] || 0) }))
})

function formatGradeScore(value) {
  const n = Number(value)
  if (!Number.isFinite(n)) return '—'
  return Number.isInteger(n) ? String(n) : String(Math.round(n * 10) / 10)
}

async function loadGrade(assignmentId) {
  if (!assignmentId) return
  const seq = ++gradeRequestSeq
  gradeLoading.value = true
  gradeError.value = ''
  try {
    const data = await getAssignmentGrade(assignmentId, { silentError: true })
    if (seq !== gradeRequestSeq) return
    gradeData.value = data || null
    if (data?.submitted && data.assignment_status) {
      const row = assignments.value.find((a) => a.assignment_id === assignmentId)
      if (row) row.status = data.assignment_status
      if (detailAssignment.value?.assignment_id === assignmentId) {
        detailAssignment.value.status = data.assignment_status
      }
    }
  } catch (e) {
    if (seq !== gradeRequestSeq) return
    gradeError.value = '读取成绩与批阅信息失败，请稍后重试'
  } finally {
    if (seq === gradeRequestSeq) gradeLoading.value = false
  }
}


const isTaskActive = computed(() =>
  ['pending', 'running', 'submitting'].includes(currentTask.value?.status)
)
// 只有当前任务处于完成/已提交/已通过状态且不在审核操作中时，才展示报告入口；
// 驳回重新作答期间旧的 report_id 可能残留，必须隐藏「本次作答报告已生成」等入口。
const hasReport = computed(() => {
  const task = currentTask.value
  if (!task?.report_id || reviewing.value) return false
  return ['done', 'submitted', 'approved'].includes(task.status)
})

// 实时进度（优先后端 progress 字段，兜底按答题数计算）
const progressInfo = computed(() => {
  const t = currentTask.value
  if (!t) return { percent: 0, message: '', stage: '' }
  const p = t.progress || {}
  if (p.message) {
    return { percent: p.percent ?? 0, message: p.message, stage: p.stage || '' }
  }
  const total = t.total_questions || 0
  const answered = t.answers?.length || 0
  const percent = total > 0 ? Math.round((answered / total) * 100) : 0
  return { percent, message: `已作答 ${answered}/${total} 题`, stage: 'AI思考' }
})

async function openDetail(assignment) {
    detailAssignment.value = assignment
  detailVisible.value = true
  const cacheKey = assignment.assignment_id
  const cachedDetail = assignmentDetailCache.get(cacheKey) || null
  detailData.value = cachedDetail
  detailLoading.value = !cachedDetail
  currentTask.value = null
  reportDetail.value = null
  previewHtml.value = ''
  sourcePreviewHtml.value = ''
  gradeRequestSeq += 1
  gradeData.value = null
  gradeError.value = ''
  gradeLoading.value = false
  showPreview.value = false
  activeTab.value = 'qa'
  templates.value = []
  stopTaskPolling()
  try {
    const detailPromise = getAssignmentDetail(cacheKey).then((data) => {
      assignmentDetailCache.set(cacheKey, data)
      detailData.value = data
      return data
    })
    // 详情、模板与任务并行请求，避免串行等待
    const templatesPromise = loadAssignmentTemplates(cacheKey, true)
    const tasksPromise = loadTasks()
    await Promise.all([detailPromise, templatesPromise, tasksPromise])
    const t = taskForAssignment(assignment.assignment_id)
    if (t) {
      currentTask.value = t
      if (isTaskActive.value) {
        startTaskPolling(t.task_id)
      } else if (t.status === 'done' && t.report_id) {
        loadDocxPreview()
      }
    }
    if (showGradeTab.value) {
      activeTab.value = 'grade'
      loadGrade(assignment.assignment_id)
    }

  } catch (e) {
    if (!detailData.value) detailVisible.value = false
  } finally {
    detailLoading.value = false
  }
}

async function loadAssignmentTemplates(assignmentId, silent = false) {
  if (!assignmentId) return
  try {
    templates.value = await listAssignmentTemplates(assignmentId, { silentError: silent })
  } catch (e) {
    templates.value = []
  }
}

function beforeTemplateUpload(file) {
  if (file.size > 30 * 1024 * 1024) {
    ElMessage.warning('资料文件不能超过 30 MB')
    return false
  }
  return true
}

async function uploadTemplateRequest(options) {
  const a = detailAssignment.value
  if (!a) return
  templateUploading.value = true
  try {
    await uploadAssignmentTemplate(a.assignment_id, options.file)
    ElMessage.success(`已上传资料：${options.file.name}，默认为模板，可点击用途标签修改`)
    await loadAssignmentTemplates(a.assignment_id)
    options.onSuccess?.({})
  } catch (e) {
    options.onError?.(e)
  } finally {
    templateUploading.value = false
  }
}

function onTemplateDragEnter(e) {
  if (isTaskActive.value || templateUploading.value) return
  if (!Array.from(e.dataTransfer?.types || []).includes('Files')) return
  e.preventDefault()
  templateDragDepth += 1
  templateDragOver.value = true
}

function onTemplateDragOver(e) {
  if (isTaskActive.value || templateUploading.value) return
  if (!Array.from(e.dataTransfer?.types || []).includes('Files')) return
  e.preventDefault()
  e.dataTransfer.dropEffect = 'copy'
}

function onTemplateDragLeave(e) {
  if (isTaskActive.value || templateUploading.value) return
  templateDragDepth = Math.max(0, templateDragDepth - 1)
  if (templateDragDepth === 0) templateDragOver.value = false
}

async function onTemplateDrop(e) {
  e.preventDefault()
  templateDragDepth = 0
  templateDragOver.value = false
  if (isTaskActive.value || templateUploading.value) return
  const files = Array.from(e.dataTransfer?.files || [])
  if (!files.length) return
  for (const file of files) {
    if (!beforeTemplateUpload(file)) continue
    await uploadTemplateRequest({ file })
  }
}

async function downloadTemplateFile(tpl) {
  const a = detailAssignment.value
  if (!a) return
  try {
    const blob = await downloadAssignmentTemplate(a.assignment_id, tpl.template_id)
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = tpl.filename || 'template.bin'
    link.click()
    URL.revokeObjectURL(url)
  } catch (e) {
    /* 错误已统一处理 */
  }
}

function openTemplatePreview(tpl) {
  templatePreviewFile.value = tpl
  templatePreviewVisible.value = true
}

function openAttachmentPreview(att) {
  attachmentPreviewFile.value = att
  attachmentPreviewVisible.value = true
}

function attachmentTemplate(att) {
  return (
    templates.value.find(
      (tpl) => tpl.source_objectid && tpl.source_objectid === att.objectid
    ) || null
  )
}

function templateRoleLabel(role) {
  return TEMPLATE_ROLE_LABELS[role] || '模板'
}

function templateRoleTagType(role) {
  return { template: 'primary', example: 'success', reference: 'warning' }[role] || 'info'
}

async function onAttachmentRoleCommand(att, role) {
  const a = detailAssignment.value
  if (!a || !att?.objectid) return
  const existing = attachmentTemplate(att)
  try {
    if (role === 'remove') {
      if (!existing) return
      attachmentImportingId.value = att.objectid
      await deleteAssignmentTemplate(a.assignment_id, existing.template_id)
      await loadAssignmentTemplates(a.assignment_id)
      ElMessage.success(`已从资料库移除「${att.name || existing.filename}」`)
      return
    }
    if (existing?.role === role) return
    const option = TEMPLATE_ROLE_OPTIONS.find((o) => o.value === role)
    attachmentImportingId.value = att.objectid
    await addAttachmentToTemplates(a.assignment_id, {
      objectid: att.objectid,
      filename: att.name || '',
      role
    })
    await loadAssignmentTemplates(a.assignment_id)
    ElMessage.success(
      `已将「${att.name || '附件'}」${existing ? '用途改为' : '作为'}${option?.label || templateRoleLabel(role)}加入资料库`
    )
  } catch (e) {
    /* 错误已统一处理 */
  } finally {
    attachmentImportingId.value = ''
  }
}

async function onTemplateRoleCommand(tpl, role) {
  const a = detailAssignment.value
  if (!a || !tpl?.template_id || tpl.role === role) return
  templateRoleUpdatingId.value = tpl.template_id
  try {
    await updateAssignmentTemplateRole(a.assignment_id, tpl.template_id, role)
    await loadAssignmentTemplates(a.assignment_id, true)
    ElMessage.success(`已将「${tpl.filename}」用途改为${templateRoleLabel(role)}`)
  } catch (e) {
    /* 请求层已统一提示 */
  } finally {
    templateRoleUpdatingId.value = ''
  }
}

async function removeTemplate(tpl) {
  const a = detailAssignment.value
  if (!a) return
  try {
    await ElMessageBox.confirm(`确认删除资料「${tpl.filename}」？`, '删除资料', {
      type: 'warning',
      closeOnClickModal: true
    })
  } catch (e) {
    return
  }
  try {
    await deleteAssignmentTemplate(a.assignment_id, tpl.template_id)
    ElMessage.success('资料已删除')
    await loadAssignmentTemplates(a.assignment_id)
  } catch (e) {
    /* 错误已统一处理 */
  }
}

async function doRunAssignment() {
  const a = detailAssignment.value
  if (!a || !canRun.value) return
  if (isExpiredAssignment(a)) {
    try {
      await ElMessageBox.confirm(
        `「${a.title}」已超过截止时间（${a.deadline}）。继续发起 AI 代做后，作答结果可能无法提交到学习通。是否仍要继续？`,
        '作业已截止',
        {
          type: 'warning',
          confirmButtonText: '仍要继续',
          cancelButtonText: '取消',
          closeOnClickModal: true
        }
      )
    } catch (e) {
      return
    }
  }
  try {
    const task = await runAssignment(a.assignment_id, autoSubmit.value ? true : false)
    currentTask.value = task
    ElMessage.success('已发起 AI 代做')
    startTaskPolling(task.task_id)
    await loadTasks()
  } catch (e) {
    /* 错误已统一处理 */
  }
}

async function runFromDetail() {
  const a = detailAssignment.value
  if (!a || !canRun.value) return
  await doRunAssignment()
}

function startTaskPolling(taskId) {
  stopTaskPolling()
  taskPollingTimer = setInterval(async () => {
    try {
      const latest = await getTask(taskId, { silentError: true })
      currentTask.value = latest
      // 同步回任务缓存
      const idx = tasks.value.findIndex((t) => t.task_id === taskId)
      if (idx >= 0) tasks.value[idx] = latest
      else tasks.value.unshift(latest)
      // 进入终态后停止轮询
      if (!['pending', 'running', 'submitting'].includes(latest.status)) {
        stopTaskPolling()
        await loadTasks()
        // 完成后若有 docx 报告，加载左右对比预览
        if (latest.status === 'done' && latest.report_id) {
          loadDocxPreview()
        }
      }
    } catch (e) {
      /* 单次轮询失败忽略 */
    }
    }, 700)
}

function stopTaskPolling() {
  if (taskPollingTimer) clearInterval(taskPollingTimer)
  taskPollingTimer = null
}

async function doApprove() {
  reviewing.value = true
  try {
    const result = await reviewTask(currentTask.value.task_id, 'approve')
    currentTask.value = result
    if (result.status === 'submitted') {
      ElMessage.success('审核通过，已提交')
      if (detailAssignment.value) {
        detailAssignment.value.status = '待批阅'
        const row = assignments.value.find((a) => a.assignment_id === detailAssignment.value.assignment_id)
        if (row) row.status = '待批阅'
        activeTab.value = 'grade'
        loadGrade(detailAssignment.value.assignment_id)
      }
    } else if (result.status === 'done') {
      ElMessage.warning(result.error || '提交未成功，请查看提示')
    }
    await loadTasks()
    const t = tasks.value.find((x) => x.task_id === currentTask.value.task_id)
    if (t) currentTask.value = t
  } catch (e) {
    /* 请求层已统一提示 */
  } finally {
    reviewing.value = false
  }
}

async function onApprove() {
  const task = currentTask.value
  if (!task) return
  await doApprove()
}

async function downloadTaskSubmissionFile(file, index) {
  const reportId = currentTask.value?.report_id || currentTask.value?.task_id
  if (!reportId) {
    ElMessage.warning('任务报告尚未生成')
    return
  }
  try {
    const blob = await downloadSubmissionFile(reportId, index)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = file.filename || `提交文件-${index + 1}`
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success(`已下载 ${file.filename || '提交文件'}`)
  } catch (e) {
    /* 错误已统一处理 */
  }
}

function openFilePreview(file, index) {
  filePreviewFile.value = file
  filePreviewIndex.value = index
  filePreviewVisible.value = true
}

function formatFileSize(bytes) {
  const n = Number(bytes || 0)
  if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(2)} MB`
  if (n >= 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${n} B`
}

async function onReject() {
  reviewing.value = true
  try {
    await reviewTask(currentTask.value.task_id, 'reject')
    ElMessage.info('已驳回，正在重新作答')
    const t = await getTask(currentTask.value.task_id)
    currentTask.value = t
    startTaskPolling(t.task_id)
  } catch (e) {
    /* 请求层已统一提示 */
  } finally {
    reviewing.value = false
  }
}

async function onRunAll() {
  const pending = assignments.value.filter((a) => !isNonActionableStatus(a.status))
  if (!pending.length) {
    ElMessage.info('暂无可代做的作业')
    return
  }
  const normal = pending.filter((a) => !isExpiredAssignment(a))
  const expired = pending.filter((a) => isExpiredAssignment(a))
  const targets = [...normal]
  if (expired.length) {
    try {
      await ElMessageBox.confirm(
        `当前选中的作业中有 ${expired.length} 个已超过截止时间（含「${expired[0].title}」）。继续发起 AI 代做后，这些作业的作答结果可能无法提交到学习通。是否仍要继续？`,
        '包含已截止作业',
        {
          type: 'warning',
          confirmButtonText: '仍要继续',
          cancelButtonText: '取消',
          closeOnClickModal: true
        }
      )
      targets.push(...expired)
    } catch (e) {
      /* 用户取消：只跳过已截止作业，不影响其他正常作业 */
    }
  }
  if (!targets.length) {
    ElMessage.info('已取消发起已截止作业的代做')
    return
  }
  try {
    let started = 0
    for (const a of targets) {
      try {
        await runAssignment(a.assignment_id, autoSubmit.value ? true : false)
        started += 1
      } catch (e) {
        /* 单条失败不阻断其余作业 */
      }
    }
    if (started) {
      ElMessage.success(`已发起 ${started} 份作业的代做任务，点击单条作业查看进度`)
    } else {
      ElMessage.info('暂无可发起的作业')
    }
    await loadTasks()
  } catch (e) {
    /* 请求层已统一提示 */
  }
}

function goReport() {
  const reportId = currentTask.value?.report_id || currentTask.value?.task_id
  if (!reportId) {
    ElMessage.warning('本次作业的报告尚未生成')
    return
  }
  detailVisible.value = false
  router.push({ path: '/reports', query: { report: reportId } })
}

// ---- docx 文件对比预览（左源文件 / 右完成文件）----
const reportDetail = ref(null)
const previewHtml = ref('')
const sourcePreviewHtml = ref('')
const previewLoading = ref(false)
const showPreview = ref(false)
const activeTab = ref('qa')

async function loadDocxPreview() {
  const t = currentTask.value
  if (!t || !t.report_id) return
  previewLoading.value = true
  try {
    const report = await getReport(t.report_id)
    reportDetail.value = report
    if (report?.docx_path) {
      const jobs = [getReportPreviewHtml(t.report_id, 0)]
      if (report?.source_docx_path) {
        jobs.push(getReportPreviewHtml(t.report_id, 1))
      }
      const results = await Promise.all(jobs)
      previewHtml.value = results[0]
      sourcePreviewHtml.value = report?.source_docx_path ? results[1] || '' : ''
      showPreview.value = true
      // 文件型作业重点看文件，自动切换到对比标签页
      activeTab.value = 'preview'
    }
  } catch (e) {
    /* 错误已统一处理 */
  } finally {
    previewLoading.value = false
  }
}

async function downloadAttachmentFile(att) {
  try {
    const blob = await downloadAttachment(att.objectid)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = att.name
    a.click()
    URL.revokeObjectURL(url)
  } catch (e) {
    /* 错误已统一处理 */
  }
}

function qtypeName(q) {
  return {
    single: '单选',
    multi: '多选',
    judge: '判断',
    fill: '填空',
    short: '简答'
  }[q.qtype] || q.qtype
}

// 逐题配对：题目与 AI 答案按题号一一对应
const qaRows = computed(() => {
  const questions = detailData.value?.questions || []
  const answers = currentTask.value?.answers || []
  const n = Math.max(questions.length, answers.length)
  const rows = []
  for (let i = 0; i < n; i++) {
    rows.push({
      index: i + 1,
      question: questions[i] || null,
      answer: answers[i] || null
    })
  }
  return rows
})

// 提交文件放在提出提交要求的题目卡片内；多题时优先匹配含提交/格式关键词的题目
const filesByRowIndex = computed(() => {
  const files = currentTask.value?.submission_files || []
  const rows = qaRows.value
  const map = {}
  if (!files.length || !rows.length) return map
  const pattern = /(提交|上传|pdf|word|docx?|txt|markdown|附件|文件)/i
  const target = rows.find((row) => pattern.test(row.question?.title || '')) || rows[0]
  map[target.index] = files.map((file, index) => ({ file, index }))
  return map
})

// 即使文件还没生成出来，只要题目明确要求文件格式，也把这题视为“文件作答”
const fileAnswerRowIndex = computed(() => {
  const task = currentTask.value
  const rows = qaRows.value
  if (!task || !rows.length) return 0
  const mappedIndexes = Object.keys(filesByRowIndex.value)
  if (mappedIndexes.length) return Number(mappedIndexes[0])
  if (!(task.required_formats?.length > 0)) return 0
  const pattern = /(提交|上传|pdf|word|docx?|txt|markdown|附件|文件)/i
  const target = rows.find((row) => pattern.test(row.question?.title || '')) || rows[0]
  return target.index
})

function isFileAnswerRow(row) {
  return fileAnswerRowIndex.value !== 0 && fileAnswerRowIndex.value === row.index
}

const activeQuestionIndex = computed(() => {
  const task = currentTask.value
  if (!task || !['pending', 'running'].includes(task.status)) return 0
  const progress = task.progress || {}
  // 只有 AI 真正在逐题分析/作答时才高亮；提交文件生成、渲染截图等阶段不高亮题目
  if (progress.stage !== 'AI思考') return 0
  const current = Number(progress.current || 0)
  if (!Number.isFinite(current) || current < 1) return 0
  if (qaRows.value.length && current > qaRows.value.length) return 0
  return current
})

const qaCardRefs = new Map()
let questionScrollRaf = null

function setQaCardRef(index, el) {
  if (el) qaCardRefs.set(index, el)
  else qaCardRefs.delete(index)
}

function cancelQuestionScroll() {
  if (questionScrollRaf) {
    cancelAnimationFrame(questionScrollRaf)
    questionScrollRaf = null
  }
}

function getQuestionScrollContainer(card) {
  return (
    card?.closest?.('.detail-tabs .el-tabs__content') ||
    document.querySelector('.detail-dialog .detail-tabs .el-tabs__content')
  )
}

function scrollToActiveQuestion() {
  const index = activeQuestionIndex.value
  if (!index || !detailVisible.value || activeTab.value !== 'qa') return
  cancelQuestionScroll()
  // 等一帧确保 Vue 已把当前题卡片渲染/更新到真实位置，再启动自定义缓动滚动；
  // 不用 scrollIntoView，避免带动外层页面/对话框滚动，也避免原生 smooth 被轮询打断后跳变。
  questionScrollRaf = requestAnimationFrame(() => {
    questionScrollRaf = null
    const card = qaCardRefs.get(index)
    if (!card) return
    const container = getQuestionScrollContainer(card)
    if (!container) return
    const measureTarget = () => {
      const containerRect = container.getBoundingClientRect()
      const cardRect = card.getBoundingClientRect()
      // 卡片顶部对齐滚动区顶部（留 14px 呼吸间距）；题目内容向下增长时不会把卡片顶出视野
      const cardOffsetTop = container.scrollTop + (cardRect.top - containerRect.top)
      const maxTop = Math.max(0, container.scrollHeight - container.clientHeight)
      return Math.max(0, Math.min(cardOffsetTop - 14, maxTop))
    }
    const startTop = container.scrollTop
    const firstTarget = measureTarget()
    const reduceMotion = Boolean(
      window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches
    )
    if (reduceMotion || Math.abs(firstTarget - startTop) < 2) {
      container.scrollTop = firstTarget
      return
    }
    const distance = Math.abs(firstTarget - startTop)
    const duration = Math.min(680, Math.max(340, distance * 0.42))
    const startedAt = performance.now()
    const step = (now) => {
      const progressT = Math.min(1, (now - startedAt) / duration)
      // easeOutCubic：起步快、收尾柔和，长距离滚动也不会显得生硬
      const eased = 1 - Math.pow(1 - progressT, 3)
      const target = measureTarget()
      container.scrollTop = startTop + (target - startTop) * eased
      if (progressT < 1) {
        questionScrollRaf = requestAnimationFrame(step)
      } else {
        questionScrollRaf = null
      }
    }
    questionScrollRaf = requestAnimationFrame(step)
  })
}

// 本题解析/思考过程与答案展示出来后：自动滚动到该题答案位置（最后一题直接滚到最下方）
function scrollToActiveQuestionAnswer() {
  const index = activeQuestionIndex.value
  if (!index || !detailVisible.value || activeTab.value !== 'qa') return
  cancelQuestionScroll()
  questionScrollRaf = requestAnimationFrame(() => {
    questionScrollRaf = null
    const card = qaCardRefs.get(index)
    if (!card) return
    const container = getQuestionScrollContainer(card)
    if (!container) return
    const measureTarget = () => {
      const containerRect = container.getBoundingClientRect()
      const cardRect = card.getBoundingClientRect()
      const maxTop = Math.max(0, container.scrollHeight - container.clientHeight)
      // 最后一题：直接滚到滚动区最底部，保证答案完整可见
      if (index >= qaRows.value.length) return maxTop
      // 中间题：让当前题卡片底部（答案区域）进入视野，留 24px 间距
      const cardOffsetBottom = container.scrollTop + (cardRect.bottom - containerRect.top)
      return Math.max(0, Math.min(cardOffsetBottom - container.clientHeight + 24, maxTop))
    }
    const startTop = container.scrollTop
    const firstTarget = measureTarget()
    const reduceMotion = Boolean(
      window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches
    )
    if (reduceMotion || Math.abs(firstTarget - startTop) < 2) {
      container.scrollTop = firstTarget
      return
    }
    const distance = Math.abs(firstTarget - startTop)
    const duration = Math.min(720, Math.max(360, distance * 0.42))
    const startedAt = performance.now()
    const step = (now) => {
      const progressT = Math.min(1, (now - startedAt) / duration)
      const eased = 1 - Math.pow(1 - progressT, 3)
      const target = measureTarget()
      container.scrollTop = startTop + (target - startTop) * eased
      if (progressT < 1) {
        questionScrollRaf = requestAnimationFrame(step)
      } else {
        questionScrollRaf = null
      }
    }
    questionScrollRaf = requestAnimationFrame(step)
  })
}

const reviewingQuestionIndex = computed(() => {
  const index = activeQuestionIndex.value
  if (!index) return 0
  const row = qaRows.value[index - 1]
  return row && isRowReviewing(row) ? index : 0
})

const taskProgressPercent = computed(() => Number(currentTask.value?.progress?.percent || 0))

watch(
  [activeQuestionIndex, detailVisible, activeTab, () => qaRows.value.length],
  ([index, visible, tab]) => {
    if (!visible || tab !== 'qa' || !index) {
      cancelQuestionScroll()
      return
    }
    // 普通答题过程保持原有行为：只定位到当前题顶部；仅最后一题的解析/答案展示后才滚到最下方
    scrollToActiveQuestion()
  },
  { flush: 'post' }
)

// 只有最后一题在「思考过程/解析 + 答案」展示出来后滚到最下方，其他题行为不变
watch(
  reviewingQuestionIndex,
  (reviewing) => {
    if (!reviewing || !detailVisible.value || activeTab.value !== 'qa') return
    if (reviewing >= qaRows.value.length) {
      scrollToActiveQuestionAnswer()
    }
  },
  { flush: 'post' }
)

// 正在做题的高亮/停留结束后，保证最后一题仍停在滚动区最下方
watch(
  activeQuestionIndex,
  async (index, oldIndex) => {
    if (index || !oldIndex || oldIndex < qaRows.value.length) return
    if (!detailVisible.value || activeTab.value !== 'qa') return
    await nextTick()
    scrollDetailContainerToBottom()
  },
  { flush: 'post' }
)

// AI 完全做完（左上角进度条到 100%）后，把右侧滚动条平滑滚回最上方
watch(
  taskProgressPercent,
  async (percent, oldPercent) => {
    if (percent < 100 || (oldPercent ?? 0) >= 100) return
    if (!detailVisible.value) return
    await nextTick()
    scrollDetailContainerToTop()
  },
  { flush: 'post' }
)

function scrollDetailContainerToTop() {
  if (!detailVisible.value) return
  cancelQuestionScroll()
  questionScrollRaf = requestAnimationFrame(() => {
    questionScrollRaf = null
    const container = document.querySelector('.detail-dialog .detail-tabs .el-tabs__content')
    if (!container) return
    const startTop = container.scrollTop
    const reduceMotion = Boolean(
      window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches
    )
    if (reduceMotion || startTop < 2) {
      container.scrollTop = 0
      return
    }
    const duration = Math.min(760, Math.max(360, startTop * 0.38))
    const startedAt = performance.now()
    const step = (now) => {
      const progressT = Math.min(1, (now - startedAt) / duration)
      const eased = 1 - Math.pow(1 - progressT, 3)
      container.scrollTop = startTop * (1 - eased)
      if (progressT < 1) {
        questionScrollRaf = requestAnimationFrame(step)
      } else {
        container.scrollTop = 0
        questionScrollRaf = null
      }
    }
    questionScrollRaf = requestAnimationFrame(step)
  })
}

function scrollDetailContainerToBottom() {
  if (!detailVisible.value || activeTab.value !== 'qa') return
  cancelQuestionScroll()
  questionScrollRaf = requestAnimationFrame(() => {
    questionScrollRaf = null
    const container = document.querySelector('.detail-dialog .detail-tabs .el-tabs__content')
    if (!container) return
    const measureTarget = () => Math.max(0, container.scrollHeight - container.clientHeight)
    const startTop = container.scrollTop
    const firstTarget = measureTarget()
    const reduceMotion = Boolean(
      window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches
    )
    if (reduceMotion || Math.abs(firstTarget - startTop) < 2) {
      container.scrollTop = firstTarget
      return
    }
    const distance = Math.abs(firstTarget - startTop)
    const duration = Math.min(620, Math.max(300, distance * 0.36))
    const startedAt = performance.now()
    const step = (now) => {
      const progressT = Math.min(1, (now - startedAt) / duration)
      const eased = 1 - Math.pow(1 - progressT, 3)
      const target = measureTarget()
      container.scrollTop = startTop + (target - startTop) * eased
      if (progressT < 1) {
        questionScrollRaf = requestAnimationFrame(step)
      } else {
        questionScrollRaf = null
      }
    }
    questionScrollRaf = requestAnimationFrame(step)
  })
}

function isRowThinking(row) {
  const task = currentTask.value
  if (!task || !['pending', 'running'].includes(task.status)) return false
  const progress = task.progress || {}
  if (progress.stage !== 'AI思考') return false
  if (row.answer?.answer) return false
  return Number(progress.current) === row.index
}

// 本题已作答完成、正在展示最终思考/解析（后端在切换下一题前会有短暂停留）
function isRowReviewing(row) {
  const task = currentTask.value
  if (!task || !['pending', 'running'].includes(task.status)) return false
  const progress = task.progress || {}
  if (progress.stage !== 'AI思考') return false
  if (Number(progress.current) !== row.index) return false
  if (!row.answer?.answer) return false
  return Boolean(progress.review_hold || rowThinkingText(row) || rowReason(row))
}

function rowThinkingText(row) {
  const progress = currentTask.value?.progress || {}
  if (Number(progress.current) !== row.index) return ''
  return String(progress.thinking || progress.reason_preview || rowAnswerThinking(row) || '')
}

// 已完成题目的完整思考过程：与答案一起持久化，切到下一题后仍保留展示
function rowAnswerThinking(row) {
  return String(row.answer?.thinking || '')
}

function rowReason(row) {
  return String(row.answer?.reason || '')
}

function answerLength(text) {
  return String(text || '').replace(/\s/g, '').length
}

function answerParagraphs(text) {
  const normalized = String(text || '').replace(/\r\n/g, '\n').trim()
  if (!normalized) return []
  return normalized
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean)
}

async function copyAnswer(row) {
  const text = row?.answer?.answer || ''
  if (!text) return
  const fallbackCopy = () => {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
  }
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
    } else {
      fallbackCopy()
    }
    ElMessage.success('答案已复制')
  } catch (e) {
    try {
      fallbackCopy()
      ElMessage.success('答案已复制')
    } catch (err) {
      ElMessage.warning('复制失败，请手动选择文字复制')
    }
  }
}

function statusType(status) {
  if (status === '已完成') return 'success'
  if (status === '未提交') return 'warning'
  if (status === '待重做') return 'danger'
  if (status === '待审核') return 'primary'
  if (status === '待批阅') return 'primary'
  if (status === '已截止') return 'info'
  return 'info'
}

function isExpiredAssignment(assignment) {
  if (!assignment) return false
  if (!['未提交', '待重做'].includes(assignment.status)) return false
  if (!assignment.deadline) return false
  const time = new Date(String(assignment.deadline).replace(' ', 'T')).getTime()
  return Number.isFinite(time) && time < Date.now()
}

function displayAssignmentStatus(assignment) {
  if (!assignment) return ''
  return isExpiredAssignment(assignment) ? '已截止' : assignment.status
}

function taskStatusLabel(status) {
  const map = {
    pending: '排队中',
    running: '代做中',
    done: '待审核',
    approved: '已通过',
    submitting: '提交中',
    submitted: '已提交',
    failed: '失败'
  }
  return map[status] || status
}

// 关闭详情时停止轮询
watch(detailVisible, (v) => {
  if (!v) {
    stopTaskPolling()
    cancelQuestionScroll()
  }
})

onMounted(async () => {
  await refreshAll()
  const targetId = String(route.query.assignment || '').trim()
  if (!targetId) return
  let target = assignments.value.find((a) => String(a.assignment_id) === targetId)
  if (!target) {
    await loadAssignments(true, true)
    target = assignments.value.find((a) => String(a.assignment_id) === targetId)
  }
  if (target) {
    await openDetail(target)
  } else {
    ElMessage.warning('未在作业列表中找到对应作业，请刷新作业列表后重试')
  }
  router.replace({ path: '/assignments' })
})
onUnmounted(() => {
  stopTaskPolling()
  cancelQuestionScroll()
})
</script>

<template>
  <div class="page-shell">
    <div class="page-hero">
      <div>
        <div class="page-eyebrow">Workbench</div>
        <h2 class="page-hero-title">作业列表</h2>
        <div class="page-hero-sub">
          查看学习通待办作业，一键发起 AI 代做；点击任意作业查看作答详情、思考过程与提交文件。
        </div>
      </div>
      <div class="page-actions">
        <RefreshControls :on-refresh="refreshAll" />
        <el-button type="primary" @click="onRunAll">一键代做全部</el-button>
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
          <div class="filter-field filter-field-wide">
            <span class="filter-label">截止日期范围</span>
            <el-date-picker
              v-model="filterDeadline"
              type="daterange"
              range-separator="至"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
              value-format="YYYY-MM-DD"
            />
          </div>
          <div class="filter-field">
            <span class="filter-label">作业状态</span>
            <el-select v-model="filterStatus" placeholder="全部状态" clearable>
              <el-option v-for="s in statusOptions" :key="s" :label="s" :value="s" />
            </el-select>
          </div>
          <div class="filter-field">
            <span class="filter-label">排序方式</span>
            <el-select v-model="assignmentSort">
              <el-option label="按创建时间" value="created" />
              <el-option label="按截止时间" value="time" />
              <el-option label="按状态排序" value="status" />
            </el-select>
          </div>
        </div>
      </div>

      <div class="list-table-head">
        <div>
          <div class="surface-title">全部作业</div>
          <div class="surface-sub">点击任意一行打开作业查看面板</div>
        </div>
        <span class="list-count">
          {{ loadingAssignments && !loadedOnce ? '加载中…' : `共 ${filteredAssignments.length} 条` }}
        </span>
      </div>

      <div v-if="loadingAssignments && !loadedOnce" class="table-skeleton">
        <div v-for="n in 8" :key="n" class="skeleton-row">
          <span class="skeleton-block" style="width: 16%"></span>
          <span class="skeleton-block" style="width: 24%"></span>
          <span class="skeleton-block" style="width: 13%; margin-left: auto"></span>
          <span class="skeleton-block" style="width: 13%"></span>
          <span class="skeleton-block" style="width: 7%"></span>
        </div>
      </div>
      <el-table
        v-else
        :data="pagedAssignments"
        empty-text="暂无作业"
        row-class-name="clickable-row"
        @row-click="openDetail"
      >
        <el-table-column label="课程" width="210" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="course-cell">{{ row.course_name }}</span>
          </template>
        </el-table-column>
        <el-table-column label="作业标题" min-width="240" show-overflow-tooltip>
          <template #default="{ row }">
            <el-link type="primary" :underline="false" @click.stop="openDetail(row)">
              {{ row.title }}
            </el-link>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="160" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.created_at" class="table-time">{{ row.created_at }}</span>
            <span v-else class="text-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="截止时间" width="160" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.deadline" class="table-time">{{ row.deadline }}</span>
            <span v-else class="text-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="150" align="right">
          <template #default="{ row }">
            <el-tag :type="rowStatus(row).type" effect="light" size="small" class="status-tag">
              {{ rowStatus(row).text }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="!loadingAssignments || loadedOnce" class="list-pagination">
        <el-pagination
          v-model:current-page="assignmentPage"
          v-model:page-size="assignmentPageSize"
          :total="filteredAssignments.length"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="onPageChange"
          @size-change="onPageChange"
        />
      </div>
    </section>

    <!-- 作业查看面板：左侧任务与资料，右侧作答内容 -->
    <el-dialog
      v-model="detailVisible"
      class="detail-dialog"
      width="1240px"
      align-center
      :close-on-click-modal="true"
    >
      <template #header>
        <div class="detail-dialog-head">
          <div class="detail-dialog-top">
            <span class="detail-dialog-title">{{ detailData?.title || '作业详情' }}</span>
            <el-tag
              v-if="detailAssignment"
              :type="statusType(displayAssignmentStatus(detailAssignment))"
              size="small"
              effect="light"
            >
              {{ displayAssignmentStatus(detailAssignment) }}
            </el-tag>
          </div>
          <div v-if="detailData" class="detail-dialog-sub">
            <span>{{ detailData.course_name }}</span>
            <span class="detail-dialog-dot">·</span>
            <span>共 {{ detailData.questions.length }} 题</span>
          </div>
        </div>
      </template>
      <div class="detail-shell">
        <div v-if="detailLoading && !detailData" class="detail-skeleton">
          <aside class="detail-skeleton-side">
            <div class="skeleton-block sk-side-title"></div>
            <div class="skeleton-block sk-side-card"></div>
            <div class="skeleton-block sk-line" style="width: 68%"></div>
            <div class="skeleton-block sk-line" style="width: 52%"></div>
            <div class="skeleton-block sk-side-card"></div>
          </aside>
          <main class="detail-skeleton-main">
            <div class="skeleton-block sk-tab"></div>
            <div class="skeleton-block sk-big-card"></div>
            <div class="skeleton-block sk-big-card short"></div>
          </main>
        </div>
        <template v-else-if="detailData">
          <aside class="detail-sidebar">

          <section class="side-section">
            <div class="side-section-title">
              <el-icon><MagicStick /></el-icon>
              <span>AI 代做</span>
            </div>
            <template v-if="currentTask">
              <div class="side-task-status">
                <StatusTag :status="currentTask.status" />
                <el-tag v-if="currentTask.auto_submit" size="small" type="warning" effect="plain">
                  自动提交
                </el-tag>
              </div>
              <div v-if="isTaskActive" class="side-progress">
                <el-progress
                  :percentage="progressInfo.percent"
                  :stroke-width="8"
                  :show-text="false"
                />
                <div class="side-progress-text">
                  <span class="side-progress-pct">{{ progressInfo.percent }}%</span>
                  <el-icon v-if="progressInfo.stage === 'AI思考'" class="is-loading">
                    <Loading />
                  </el-icon>
                  <span>{{ progressInfo.message }}</span>
                </div>
              </div>
              <el-alert
                v-if="currentTask.status === 'failed'"
                :title="currentTask.error || '代做失败'"
                type="error"
                :closable="false"
                class="side-alert"
              />
              <div v-if="currentTask.submission_requirement" class="side-note">
                <div class="side-note-label">提交形式理解</div>
                <div class="side-note-text">{{ currentTask.submission_requirement }}</div>
              </div>
              <el-button
                v-if="hasReport"
                class="side-report-link"
                type="primary"
                link
                @click="goReport"
              >
                查看作业报告 →
              </el-button>
            </template>
            <div v-else class="side-placeholder">
              尚未发起 AI 代做。可先上传模板或参考资料，再点击底部「AI 代做」。
            </div>
          </section>

          <section v-if="currentTask?.submission_files?.length" class="side-section">
            <div class="side-section-title">
              <el-icon><Document /></el-icon>
              <span>交付文件</span>
              <span class="side-count">{{ currentTask.submission_files.length }}</span>
            </div>
            <div
              v-for="(file, index) in currentTask.submission_files"
              :key="file.path || file.filename"
              class="side-file"
            >
              <div class="side-file-top">
                <el-tag size="small" type="success" effect="plain">
                  {{ String(file.format || '').toUpperCase() }}
                </el-tag>
                <span
                  class="side-file-name clickable-file"
                  :title="file.filename"
                  @click="openFilePreview(file, index)"
                >
                  {{ file.filename }}
                </span>
              </div>
              <div class="side-file-bottom">
                <span class="side-file-size">{{ formatFileSize(file.size) }}</span>
                <div class="side-file-actions">
                  <el-button type="primary" link size="small" @click="openFilePreview(file, index)">
                    在线预览
                  </el-button>
                  <el-button type="primary" link size="small" @click="downloadTaskSubmissionFile(file, index)">
                    下载
                  </el-button>
                </div>
              </div>
            </div>
          </section>
          <section
            v-else-if="currentTask?.required_formats?.length && isTaskActive"
            class="side-section"
          >
            <div class="side-section-title">
              <el-icon><Document /></el-icon>
              <span>交付文件</span>
            </div>
            <div class="side-placeholder side-placeholder-row">
              <el-icon class="is-loading"><Loading /></el-icon>
              <span>
                正在按题目要求生成
                {{ currentTask.required_formats.map((f) => String(f).toUpperCase()).join(' / ') }}
                文件…
              </span>
            </div>
          </section>

          <section
            class="side-section template-section"
            :class="{ 'is-drag-over': templateDragOver }"
            @dragenter="onTemplateDragEnter"
            @dragover="onTemplateDragOver"
            @dragleave="onTemplateDragLeave"
            @drop="onTemplateDrop"
          >
            <div class="side-section-head">
              <div class="side-section-title">
                <el-icon><Folder /></el-icon>
                <span>模板 / 示例 / 参考资料</span>
                <span class="side-count">{{ templates.length }}</span>
              </div>
            </div>
            <el-upload
              class="template-picker"
              multiple
              :show-file-list="false"
              :http-request="uploadTemplateRequest"
              :before-upload="beforeTemplateUpload"
              :disabled="isTaskActive || templateUploading"
            >
              <div class="template-drop-hint">
                <span class="drop-hint-icon">
                  <el-icon class="is-loading" v-if="templateUploading"><Loading /></el-icon>
                  <el-icon v-else><UploadFilled /></el-icon>
                </span>
                <span class="drop-hint-text">
                  <span class="drop-hint-title">
                    {{
                      templateUploading
                        ? '正在上传资料…'
                        : templateDragOver
                          ? '松开即可上传'
                          : '拖拽或点击上传'
                    }}
                  </span>
                  <span class="drop-hint-sub">
                    docx / pdf / txt / md · 默认作为模板
                  </span>
                </span>
              </div>
            </el-upload>
            <template v-if="templates.length">
              <div
                v-for="tpl in templates"
                :key="tpl.template_id"
                class="side-file"
              >
                <div class="side-file-top">
                  <FileTypeIcon :name="tpl.filename" />
                  <span
                    class="side-file-name clickable-file"
                    title="点击在线预览"
                    @click="openTemplatePreview(tpl)"
                  >
                    {{ tpl.filename }}
                  </span>
                  <el-dropdown
                    trigger="click"
                    :disabled="isTaskActive || templateRoleUpdatingId === tpl.template_id"
                    @command="(role) => onTemplateRoleCommand(tpl, role)"
                  >
                    <el-tag
                      class="role-tag role-tag-editable"
                      :class="{ 'is-updating': templateRoleUpdatingId === tpl.template_id }"
                      size="small"
                      effect="plain"
                      :type="templateRoleTagType(tpl.role)"
                      title="点击修改用途"
                    >
                      {{ templateRoleLabel(tpl.role) }}
                      <el-icon class="role-tag-caret"><ArrowDown /></el-icon>
                    </el-tag>
                    <template #dropdown>
                      <el-dropdown-menu>
                        <el-dropdown-item
                          v-for="opt in TEMPLATE_ROLE_OPTIONS"
                          :key="opt.value"
                          :command="opt.value"
                          :disabled="tpl.role === opt.value"
                        >
                          {{ opt.action }}
                        </el-dropdown-item>
                      </el-dropdown-menu>
                    </template>
                  </el-dropdown>
                </div>
                <div class="side-file-bottom">
                  <span class="side-file-size">{{ formatFileSize(tpl.size) }}</span>
                  <div class="side-file-actions">
                    <el-button type="primary" link size="small" @click="openTemplatePreview(tpl)">
                      预览
                    </el-button>
                    <el-button type="primary" link size="small" @click="downloadTemplateFile(tpl)">
                      下载
                    </el-button>
                    <el-button
                      type="danger"
                      link
                      size="small"
                      :disabled="isTaskActive"
                      @click="removeTemplate(tpl)"
                    >
                      删除
                    </el-button>
                  </div>
                </div>
              </div>
            </template>
          </section>

          <section v-if="detailData.attachments?.length" class="side-section">
            <div class="side-section-title">
              <el-icon><Paperclip /></el-icon>
              <span>学习通附件</span>
              <span class="side-count">{{ detailData.attachments.length }}</span>
            </div>
            <div
              v-for="att in detailData.attachments"
              :key="att.objectid"
              class="side-file"
            >
              <div class="side-file-top">
                <FileTypeIcon :name="att.name" :format="att.filetype" />
                <span
                  class="side-file-name clickable-file"
                  title="点击在线预览"
                  @click="openAttachmentPreview(att)"
                >
                  {{ att.name }}
                </span>
                <el-tag size="small" type="info" effect="plain">{{ att.filetype || '文件' }}</el-tag>
              </div>
              <div class="side-file-bottom">
                <el-tag
                  v-if="attachmentTemplate(att)"
                  size="small"
                  effect="light"
                  :type="templateRoleTagType(attachmentTemplate(att).role)"
                >
                  {{ templateRoleLabel(attachmentTemplate(att).role) }}
                </el-tag>
                <span v-else></span>
                <div class="side-file-actions">
                  <el-button type="primary" link size="small" @click="openAttachmentPreview(att)">
                    在线预览
                  </el-button>
                  <el-dropdown
                    trigger="click"
                    :disabled="isTaskActive"
                    @command="(role) => onAttachmentRoleCommand(att, role)"
                  >
                    <el-button
                      class="role-action-btn"
                      type="primary"
                      link
                      size="small"
                      :disabled="isTaskActive"
                      :loading="attachmentImportingId === att.objectid"
                    >
                      {{ attachmentTemplate(att) ? '更改用途' : '用作资料' }}
                      <el-icon class="el-icon--right"><ArrowDown /></el-icon>
                    </el-button>
                    <template #dropdown>
                      <el-dropdown-menu>
                        <el-dropdown-item
                          v-for="opt in TEMPLATE_ROLE_OPTIONS"
                          :key="opt.value"
                          :command="opt.value"
                          :disabled="attachmentTemplate(att)?.role === opt.value"
                        >
                          {{ opt.action }}
                        </el-dropdown-item>
                        <el-dropdown-item
                          v-if="attachmentTemplate(att)"
                          command="remove"
                          divided
                        >
                          移出资料库
                        </el-dropdown-item>
                      </el-dropdown-menu>
                    </template>
                  </el-dropdown>
                  <el-button type="primary" link size="small" @click="downloadAttachmentFile(att)">
                    下载
                  </el-button>
                </div>
              </div>
            </div>
          </section>
          </aside>

          <main class="detail-main">
          <!-- 内容标签页：题目作答 / 文件对比预览 -->
          <el-tabs v-model="activeTab" class="detail-tabs">
            <!-- 逐题阅读卡片：题目在上、答案整幅展示，长答案也能舒适阅读 -->
            <el-tab-pane label="题目作答" name="qa">
              <div v-if="!qaRows.length" class="qa-empty text-muted">
                {{ currentTask && isTaskActive ? 'AI 正在作答，请稍候…' : '尚未发起代做' }}
              </div>
              <div v-else class="qa-list">
                <article
                  v-for="row in qaRows"
                  :key="row.index"
                  :ref="(el) => setQaCardRef(row.index, el)"
                  class="qa-card"
                  :class="{ 'qa-card-active': row.index === activeQuestionIndex }"
                  :aria-current="row.index === activeQuestionIndex ? 'step' : undefined"
                >
                  <div class="qa-card-head">
                    <div class="qa-card-title">
                      <el-tag size="small" type="info">{{ row.question ? qtypeName(row.question) : '题目' }}</el-tag>
                      <span>第 {{ row.index }} 题</span>
                      <span
                        v-if="row.index === activeQuestionIndex"
                        class="qa-active-badge"
                      >
                        <span class="qa-active-dot"></span>
                        {{ isRowReviewing(row) ? '解析完成 · 稍候下一题' : 'AI 正在作答' }}
                      </span>
                    </div>
                    <div
                      v-if="row.answer && !isFileAnswerRow(row)"
                      class="qa-actions"
                    >
                      <span v-if="row.answer.answer" class="qa-count text-muted">
                        {{ answerLength(row.answer.answer) }} 字
                      </span>
                      <el-button
                        v-if="row.answer.answer"
                        size="small"
                        text
                        type="primary"
                        @click="copyAnswer(row)"
                      >
                        <el-icon><CopyDocument /></el-icon>
                        复制答案
                      </el-button>
                    </div>
                  </div>

                  <div v-if="row.question" class="qa-question-block">
                    <div class="qa-question-label">题目</div>
                    <div class="qa-body">{{ row.question.title }}</div>
                    <div v-if="row.question.options?.length" class="qa-options">
                      <div v-for="o in row.question.options" :key="o">{{ o }}</div>
                    </div>
                  </div>
                  <div v-else class="qa-empty text-muted">（无题目）</div>

                  <div v-if="isRowReviewing(row)" key="qa-review" class="qa-reasoning qa-reasoning-review">
                    <div class="qa-reasoning-head">
                      <el-icon><CircleCheck /></el-icon>
                      <span>AI 思考过程（解析）</span>
                      <span class="qa-reasoning-done-tag">解析完成</span>
                    </div>
                    <div class="qa-reasoning-text qa-thinking-text">
                      {{ rowThinkingText(row) || '已完成本题思考与作答。' }}
                    </div>
                    <div v-if="rowReason(row)" class="qa-reasoning-answer-reason">
                      <span class="qa-reasoning-answer-reason-label">解答原因：</span>{{ rowReason(row) }}
                    </div>
                  </div>
                  <div v-else-if="isRowThinking(row)" key="qa-live" class="qa-reasoning qa-reasoning-live">
                    <div class="qa-reasoning-head">
                      <el-icon class="is-loading"><Loading /></el-icon>
                      <span>AI 思考过程</span>
                      <span class="qa-reasoning-live-tag">实时</span>
                    </div>
                    <div class="qa-reasoning-text qa-thinking-text">
                      {{ rowThinkingText(row) || '正在分析题目…' }}
                    </div>
                  </div>
                  <div v-else-if="rowAnswerThinking(row) || rowReason(row)" key="qa-done" class="qa-reasoning qa-reasoning-done">
                    <div v-if="rowAnswerThinking(row)" class="qa-answer-thinking">
                      <div class="qa-reasoning-head">
                        <el-icon><InfoFilled /></el-icon>
                        <span>AI 思考过程</span>
                      </div>
                      <div class="qa-reasoning-text qa-thinking-text qa-answer-thinking-text">
                        {{ rowAnswerThinking(row) }}
                      </div>
                    </div>
                    <div
                      v-if="rowReason(row)"
                      class="qa-answer-reason"
                      :class="{ 'has-thinking': rowAnswerThinking(row) }"
                    >
                      <div class="qa-reasoning-head">
                        <el-icon><InfoFilled /></el-icon>
                        <span>解答原因</span>
                      </div>
                      <div class="qa-reasoning-text">{{ rowReason(row) }}</div>
                    </div>
                  </div>

                  <div v-if="filesByRowIndex[row.index]?.length" class="qa-question-files">
                    <div class="qa-question-files-label">提交文件（点击预览）</div>
                    <div class="qa-file-chips">
                      <button
                        v-for="item in filesByRowIndex[row.index]"
                        :key="item.file.path || item.file.filename"
                        type="button"
                        class="qa-file-chip"
                        @click="openFilePreview(item.file, item.index)"
                      >
                        <el-icon><Document /></el-icon>
                        <span class="qa-file-format">{{ String(item.file.format || '').toUpperCase() }}</span>
                        <span class="qa-file-name">{{ item.file.filename }}</span>
                        <span class="qa-file-action">点击预览</span>
                      </button>
                    </div>
                  </div>
                  <div
                    v-else-if="isFileAnswerRow(row) && !isRowThinking(row)"
                    class="qa-question-files qa-question-files-pending"
                  >
                    <div class="qa-question-files-label">提交文件</div>
                    <div
                      v-if="currentTask?.status === 'failed'"
                      class="qa-file-pending qa-file-pending-error"
                    >
                      <el-icon><WarningFilled /></el-icon>
                      <span>提交文件生成失败：{{ currentTask.error || '请重试' }}</span>
                    </div>
                    <div v-else class="qa-file-pending">
                      <el-icon class="is-loading"><Loading /></el-icon>
                      <span>
                        {{
                          currentTask?.progress?.stage === '提交形式'
                            ? (currentTask?.progress?.message || '正在生成提交文件…')
                            : '正在生成提交文件…'
                        }}
                      </span>
                    </div>
                  </div>

                  <div
                    v-if="!isFileAnswerRow(row)"
                    class="qa-answer-section"
                  >
                    <div class="qa-answer-title">
                      <el-icon><MagicStick /></el-icon>
                      <span>AI 作答</span>
                      <span v-if="row.answer?.confidence != null" class="text-muted qa-confidence">
                        置信度 {{ (row.answer.confidence * 100).toFixed(0) }}%
                      </span>
                    </div>
                    <template v-if="row.answer">
                      <div v-if="row.answer.answer" class="qa-answer">
                          <p
                            v-for="(para, pIdx) in answerParagraphs(row.answer.answer)"
                            :key="pIdx"
                            class="qa-answer-p"
                            :style="{ '--p-index': pIdx }"
                          >
                          {{ para }}
                        </p>
                      </div>
                      <div v-else class="qa-waiting text-muted">（作答中…）</div>
                    </template>
                    <div v-else class="qa-waiting text-muted">
                      {{ currentTask && isTaskActive ? '（等待作答…）' : '（无答案）' }}
                    </div>
                  </div>
                </article>
                <div v-if="hasReport" class="qa-report-entry">
                  <div class="qa-report-entry-text">
                    <div class="qa-report-entry-title">本次作答报告已生成</div>
                    <div class="qa-report-entry-sub">可查看完整作答内容、AI 思考过程与提交文件</div>
                  </div>
                  <el-button type="primary" link @click="goReport">查看作业报告 →</el-button>
                </div>
              </div>
            </el-tab-pane>

            <!-- 成绩与批阅：已提交作业的总成绩、逐题批阅情况与审批进度 -->
            <el-tab-pane v-if="showGradeTab" name="grade">
              <template #label>
                <span>成绩与批阅</span>
                <span
                  v-if="gradeData?.submitted"
                  class="grade-tab-status"
                  :class="{ 'is-reviewed': gradeData.reviewed }"
                >
                  {{ gradeData.status_label }}
                </span>
              </template>

              <div class="grade-panel">
                <div v-if="gradeLoading && !gradeData" class="grade-state">
                  <el-icon class="is-loading"><Refresh /></el-icon>
                  <span>正在读取学习通成绩与批阅信息…</span>
                </div>
                <div v-else-if="gradeError && !gradeData" class="grade-state grade-state-error">
                  <span>{{ gradeError }}</span>
                  <el-button
                    type="primary"
                    plain
                    size="small"
                    @click="loadGrade(detailAssignment?.assignment_id)"
                  >
                    重新加载
                  </el-button>
                </div>
                <template v-else-if="gradeData">
                  <div v-if="gradeError" class="grade-inline-error">
                    <span>{{ gradeError }}</span>
                    <el-button type="primary" link size="small" @click="loadGrade(detailAssignment?.assignment_id)">
                      重试
                    </el-button>
                  </div>

                  <template v-if="gradeData.submitted">
                    <section class="grade-progress-card">
                      <div class="grade-section-head">
                        <div>
                          <div class="grade-section-title">审批进度</div>
                          <div class="grade-section-sub">{{ gradeData.message }}</div>
                        </div>
                        <el-tag
                          :type="gradeData.reviewed ? 'success' : 'warning'"
                          effect="light"
                          round
                        >
                          {{ gradeData.status_label }}
                        </el-tag>
                      </div>
                      <div class="grade-steps">
                        <div
                          v-for="(step, idx) in gradeData.progress || []"
                          :key="step.key"
                          class="grade-step"
                          :class="'is-' + step.state"
                        >
                          <div class="grade-step-dot">
                            <el-icon v-if="step.state === 'done'"><Check /></el-icon>
                            <span v-else>{{ idx + 1 }}</span>
                          </div>
                          <div class="grade-step-body">
                            <div class="grade-step-title">{{ step.label }}</div>
                            <div class="grade-step-desc">{{ step.description }}</div>
                          </div>
                        </div>
                      </div>
                    </section>

                    <section class="grade-score-card">
                      <div class="grade-score-main">
                        <div class="grade-score-label">总成绩</div>
                        <div class="grade-score-value">
                          <template
                            v-if="gradeData.total_score !== null && gradeData.total_score !== undefined"
                          >
                            <strong>{{ formatGradeScore(gradeData.total_score) }}</strong>
                            <span
                              v-if="gradeData.full_score !== null && gradeData.full_score !== undefined"
                            >
                              / {{ formatGradeScore(gradeData.full_score) }}
                            </span>
                          </template>
                          <strong v-else class="grade-score-pending">待批阅</strong>
                        </div>
                        <div class="grade-score-sub">{{ gradeData.message }}</div>
                      </div>
                      <div class="grade-score-side">
                        <div class="grade-chip">
                          <span>题量</span><b>{{ gradeData.total_questions }} 题</b>
                        </div>
                        <div
                          v-for="chip in gradeSummaryChips"
                          :key="chip.key"
                          class="grade-chip"
                          :class="'is-' + chip.key"
                        >
                          <span>{{ chip.label }}</span><b>{{ chip.value }} 题</b>
                        </div>
                      </div>
                    </section>

                    <section v-if="gradeData.teacher_comment" class="grade-comment">
                      <div class="grade-comment-title">
                        <el-icon><ChatLineSquare /></el-icon>
                        <span>教师评语</span>
                      </div>
                      <div class="grade-comment-text">{{ gradeData.teacher_comment }}</div>
                    </section>

                    <section class="grade-questions">
                      <div class="grade-section-head grade-questions-head">
                        <div>
                          <div class="grade-section-title">每题批阅情况</div>
                          <div class="grade-section-sub">
                            共 {{ gradeData.total_questions }} 题，以下为学习通平台返回的批阅结果
                          </div>
                        </div>
                      </div>
                      <div v-if="gradeData.questions?.length" class="grade-q-list">
                        <article
                          v-for="q in gradeData.questions"
                          :key="q.index"
                          class="grade-q-card"
                          :class="'is-' + q.judge"
                        >
                          <div class="grade-q-head">
                            <div class="grade-q-title-row">
                              <span class="grade-q-no">第 {{ q.index }} 题</span>
                              <el-tag v-if="q.qtype" size="small" type="info" effect="plain">
                                {{ q.qtype }}
                              </el-tag>
                              <span class="grade-judge-badge" :class="'is-' + q.judge">
                                {{ q.judge_label }}
                              </span>
                            </div>
                            <div class="grade-q-score">
                              <template v-if="q.score !== null && q.score !== undefined">
                                <strong>{{ formatGradeScore(q.score) }}</strong><span> 分</span>
                              </template>
                              <span v-else class="grade-q-score-pending">待批阅</span>
                            </div>
                          </div>
                          <div class="grade-q-title">{{ q.title }}</div>
                          <ul v-if="q.options?.length" class="grade-q-options">
                            <li v-for="(opt, oi) in q.options" :key="oi">{{ opt }}</li>
                          </ul>
                          <div class="grade-answer-grid">
                            <div class="grade-answer-block">
                              <div class="grade-answer-label">我的答案</div>
                              <div v-if="q.user_answer" class="grade-answer-text is-user">
                                {{ q.user_answer }}
                              </div>
                              <div v-else class="grade-answer-text is-empty">
                                平台未展示文字答案（可能是附件/文件提交）
                              </div>
                            </div>
                            <div class="grade-answer-block">
                              <div class="grade-answer-label">正确答案 / 参考答案</div>
                              <div v-if="q.correct_answer" class="grade-answer-text is-correct">
                                {{ q.correct_answer }}
                              </div>
                              <div v-else class="grade-answer-text is-empty">—</div>
                            </div>
                          </div>
                          <div v-if="q.analysis" class="grade-analysis">
                            <span class="grade-analysis-label">答案解析</span>
                            <span class="grade-analysis-text">{{ q.analysis }}</span>
                          </div>
                          <div v-if="q.judge === 'ungraded'" class="grade-q-pending-note">
                            <el-icon><Clock /></el-icon>
                            <span>该题尚未批阅，当前仅展示作答与参考答案，成绩公布后会自动显示得分。</span>
                          </div>
                        </article>
                      </div>
                      <el-empty v-else description="暂无逐题批阅明细" :image-size="64" />
                    </section>
                  </template>

                  <div v-else class="grade-state grade-state-empty">
                    <el-icon><Clock /></el-icon>
                    <div class="grade-state-title">{{ gradeData.status_label || '暂无批阅数据' }}</div>
                    <div class="grade-state-desc">{{ gradeData.message || '未查询到该作业的已提交记录' }}</div>
                    <el-button
                      type="primary"
                      plain
                      size="small"
                      @click="loadGrade(detailAssignment?.assignment_id)"
                    >
                      重新检查
                    </el-button>
                  </div>
                </template>
                <el-empty v-else description="暂无成绩与批阅信息" :image-size="72" />
              </div>
            </el-tab-pane>

            <!-- 文件对比预览：左源文件 / 右完成文件 -->
            <el-tab-pane v-if="showPreview" label="文件对比" name="preview">
              <div v-loading="previewLoading" class="fp-compare">
                <div v-if="sourcePreviewHtml" class="fp-col">
                  <div class="fp-col-title">原始模板（未修改）</div>
                  <iframe :srcdoc="sourcePreviewHtml" class="fp-frame" sandbox="allow-same-origin"></iframe>
                </div>
                <div class="fp-col">
                  <div class="fp-col-title">AI 完成后文件</div>
                  <iframe v-if="previewHtml" :srcdoc="previewHtml" class="fp-frame" sandbox="allow-same-origin"></iframe>
                </div>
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
            <el-button
              v-if="hasReport"
              type="primary"
              plain
              @click="goReport"
            >
              查看作业报告
            </el-button>
            <template v-if="currentTask?.status === 'done'">
              <el-button :loading="reviewing" @click="onReject">驳回并重做</el-button>
              <el-button type="primary" :loading="reviewing" @click="onApprove">
                通过并提交
              </el-button>
            </template>
            <el-button
              v-else-if="currentTask?.status === 'failed'"
              type="primary"
              @click="runFromDetail"
            >
              重试
            </el-button>
            <el-tooltip
              v-else-if="!currentTask"
              :disabled="canRun"
              content="已完成 / 待批阅的作业不可代做"
              placement="top"
            >
              <el-button
                type="primary"
                :disabled="!canRun"
                @click="runFromDetail"
              >
                AI 代做
              </el-button>
            </el-tooltip>
          </div>
        </div>
      </template>
    </el-dialog>

    <FilePreviewDialog
      v-model="filePreviewVisible"
      :report-id="currentTask?.report_id || currentTask?.task_id || ''"
      :file="filePreviewFile"
      :index="filePreviewIndex"
    />
    <FilePreviewDialog
      v-model="templatePreviewVisible"
      source-type="template"
      :assignment-id="detailAssignment?.assignment_id || ''"
      :file="templatePreviewFile"
      :index="0"
    />
    <FilePreviewDialog
      v-model="attachmentPreviewVisible"
      source-type="attachment"
      :object-id="attachmentPreviewFile?.objectid || ''"
      :file="attachmentPreviewFile"
      :index="0"
    />
  </div>
</template>

<style scoped>
.filter-panel {
  padding: 16px 20px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.filter-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.35fr) minmax(0, 0.85fr) minmax(0, 0.9fr);
  gap: 12px;
}
.filter-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}
.filter-field :deep(.el-select),
.filter-field :deep(.el-date-editor) {
  width: 100% !important;
}
.filter-label {
  font-size: 12px;
  font-weight: 500;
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
.table-time {
  color: var(--el-text-color-secondary);
}
@media (max-width: 980px) {
  .filter-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 560px) {
  .filter-grid {
    grid-template-columns: 1fr;
  }
}
.course-cell {
  display: inline-block;
  white-space: nowrap;
  color: var(--el-text-color-secondary);
}
.status-tag {
  display: inline-flex;
  align-items: center;
  height: 24px;
  line-height: 1;
  white-space: nowrap;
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
.detail-shell {
  display: flex;
  height: clamp(420px, 74vh, 760px);
  background: var(--el-bg-color);
}
.detail-skeleton {
  display: flex;
  width: 100%;
  height: 100%;
}
.detail-skeleton-side {
  display: flex;
  flex-direction: column;
  gap: 12px;
  width: 318px;
  flex: 0 0 318px;
  box-sizing: border-box;
  padding: 16px;
  background: var(--el-fill-color-lighter);
  border-right: 1px solid var(--el-border-color-lighter);
}
.detail-skeleton-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 24px;
  min-width: 0;
}
.sk-side-title {
  width: 42%;
  height: 14px;
}
.sk-side-card {
  width: 100%;
  height: 76px;
  border-radius: 10px;
}
.sk-tab {
  width: 86px;
  height: 28px;
}
.sk-big-card {
  width: 100%;
  height: 220px;
  border-radius: 12px;
}
.sk-big-card.short {
  height: 150px;
}
@media (max-width: 900px) {
  .detail-skeleton {
    flex-direction: column;
  }
  .detail-skeleton-side {
    width: 100%;
    flex: none;
    border-right: none;
    border-bottom: 1px solid var(--el-border-color-lighter);
  }
}
.detail-sidebar {
  width: 318px;
  flex: 0 0 318px;
  box-sizing: border-box;
  padding: 16px 16px 20px;
  background: var(--el-fill-color-lighter);
  border-right: 1px solid var(--el-border-color-lighter);
  overflow-y: auto;
  scrollbar-width: thin;
}
.detail-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--el-bg-color);
}
.detail-tabs {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.detail-tabs :deep(.el-tabs__header) {
  margin: 0;
  padding: 0 24px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  flex-shrink: 0;
}
.detail-tabs :deep(.el-tabs__nav-wrap::after) {
  display: none;
}
.detail-tabs :deep(.el-tabs__item) {
  height: 48px;
  line-height: 48px;
  font-size: 14px;
}
.detail-tabs :deep(.el-tabs__content) {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 18px 24px 24px;
  scrollbar-width: thin;
}
.side-section {
  padding: 0 0 14px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.side-section:last-child {
  padding-bottom: 0;
  margin-bottom: 0;
  border-bottom: none;
}
.side-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}
.side-section-head .side-section-title {
  margin-bottom: 0;
}
.side-section-title {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 9px;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: var(--el-text-color-secondary);
}
.side-section-title .el-icon {
  font-size: 14px;
}
.side-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  box-sizing: border-box;
  border-radius: 9px;
  background: var(--el-fill-color-dark);
  color: var(--el-text-color-secondary);
  font-size: 11px;
  font-weight: 500;
}
.side-task-status {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}
.side-progress {
  margin-bottom: 10px;
}
.side-progress-text {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}
.side-progress-pct {
  flex-shrink: 0;
  font-weight: 600;
  color: var(--el-color-primary);
}
.side-alert {
  margin-bottom: 10px;
}
.side-note {
  padding: 9px 10px;
  border-radius: 8px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
}
.side-note-label {
  margin-bottom: 3px;
  font-size: 11px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}
.side-note-text {
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
  word-break: break-word;
}
.side-placeholder {
  font-size: 12px;
  line-height: 1.65;
  color: var(--el-text-color-secondary);
}
.side-placeholder-row {
  display: flex;
  align-items: flex-start;
  gap: 6px;
}
.side-tip {
  margin-bottom: 8px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}
.template-section {
  position: relative;
  padding: 9px 10px 8px;
  margin: 0 -2px 12px;
  border: 1px dashed var(--el-border-color);
  border-radius: 10px;
  background: var(--el-fill-color-lighter);
  transition: border-color 0.2s ease, background-color 0.2s ease, box-shadow 0.2s ease;
}
.template-section:last-child {
  padding: 9px 10px 8px;
  margin: 0 -2px 12px;
  border: 1px dashed var(--el-border-color);
}
.template-section:hover {
  border-color: var(--el-color-primary-light-5);
}
.template-section .side-section-head {
  margin-top: 0;
  margin-bottom: 2px;
}
.template-section.is-drag-over {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  box-shadow: inset 0 0 0 1px var(--el-color-primary);
}
.template-section.is-drag-over .side-section-title {
  color: var(--el-color-primary);
}
.template-picker {
  display: block;
  width: 100%;
}
.template-picker :deep(.el-upload) {
  display: block;
  width: 100%;
}
.template-picker :deep(.el-upload.is-disabled) {
  cursor: not-allowed;
  opacity: 0.65;
}
.template-picker.is-disabled {
  cursor: not-allowed;
  opacity: 0.65;
}
.template-picker.is-disabled .template-drop-hint {
  cursor: not-allowed;
}
.template-drop-hint {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 7px 4px;
  border-radius: 8px;
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.2s ease;
}
.template-drop-hint:hover {
  background: transparent;
}
.template-drop-hint:hover .drop-hint-title {
  color: var(--el-color-primary);
}
.drop-hint-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  border-radius: 8px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
  color: var(--el-color-primary);
  font-size: 17px;
}
.drop-hint-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.drop-hint-title {
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--el-text-color-regular);
}
.drop-hint-sub {
  font-size: 11px;
  line-height: 1.45;
  color: var(--el-text-color-secondary);
}
.side-file {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px 9px;
  margin-bottom: 6px;
  border-radius: 8px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
}
.side-file:last-child {
  margin-bottom: 0;
}
.side-file-top {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.side-file-top > .el-icon {
  flex-shrink: 0;
  color: var(--el-text-color-secondary);
}
.side-file-top > .el-tag {
  flex-shrink: 0;
}
.role-tag {
  flex-shrink: 0;
}
.role-tag-editable {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  cursor: pointer;
  transition: filter 0.18s ease, box-shadow 0.18s ease;
}
.role-tag-editable:hover {
  filter: brightness(0.96);
  box-shadow: 0 0 0 1px var(--el-color-primary-light-5);
}
.role-tag-editable.is-updating {
  opacity: 0.6;
  cursor: wait;
}
.role-tag-caret {
  font-size: 11px;
  margin-left: 1px;
}
.side-file-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  color: var(--el-text-color-primary);
}
.side-file-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.side-file-size {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--el-text-color-secondary);
}
.side-file-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 2px;
  row-gap: 0;
}
.side-file-actions .el-button + .el-button {
  margin-left: 0;
}
.role-action-btn {
  padding-left: 4px;
  padding-right: 4px;
}
.role-action-btn .el-icon--right {
  margin-left: 1px;
}
@media (max-width: 900px) {
  .detail-shell {
    flex-direction: column;
    height: auto;
    max-height: 76vh;
    overflow-y: auto;
  }
  .detail-sidebar {
    width: 100%;
    flex: none;
    border-right: none;
    border-bottom: 1px solid var(--el-border-color-lighter);
    overflow-y: visible;
  }
  .detail-main {
    overflow: visible;
  }
  .detail-tabs :deep(.el-tabs__content) {
    overflow-y: visible;
  }
}
.qa-empty {
  padding: 24px 0;
  text-align: center;
}
.qa-question-files {
  padding: 10px 18px 12px;
  background: var(--el-fill-color-lighter);
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.qa-question-files:last-child {
  border-bottom: none;
}
.qa-question-files-pending {
  background: var(--el-fill-color-lighter);
}
.qa-file-pending {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}
.qa-file-pending-error {
  color: var(--el-color-danger);
}
.qa-question-files-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 8px;
}
.qa-file-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.qa-file-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  padding: 6px 10px;
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  background: var(--el-bg-color);
  color: var(--el-text-color-primary);
  font: inherit;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s;
}
.qa-file-chip:hover {
  border-color: var(--el-color-primary);
  color: var(--el-color-primary);
}
.qa-file-format {
  padding: 1px 6px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 600;
  color: var(--el-color-success);
  background: var(--el-color-success-light-9);
}
.qa-file-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.qa-file-action {
  font-size: 12px;
  color: var(--el-color-primary);
  white-space: nowrap;
}
.qa-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.qa-report-entry {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 13px 16px;
  border-radius: 12px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
}
.qa-report-entry-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.qa-report-entry-sub {
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
.side-report-link {
  margin-top: 10px;
  padding-left: 0;
  font-size: 12.5px;
}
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
.qa-card {
  position: relative;
  border: 1px solid var(--el-border-color-light);
  border-radius: 12px;
  overflow: hidden;
  background: var(--el-bg-color);
  transition: border-color 0.35s ease, background-color 0.35s ease, box-shadow 0.35s ease;
}
/* 正在作答的题目：整体背景/边框明显高亮；单独定义亮/暗两套色值，保证两种主题下都清晰可读 */
.qa-card-active {
  --qa-active-bg: #eef2ff;
  --qa-active-head-bg: #e0e7ff;
  --qa-active-question-bg: #e8edff;
  --qa-active-border: #818cf8;
  --qa-active-glow: rgba(99, 102, 241, 0.2);
  --qa-active-badge-bg: #4f46e5;
  --qa-active-badge-fg: #ffffff;
  border-color: var(--qa-active-border);
  background: var(--qa-active-bg);
  box-shadow: 0 0 0 2px rgba(129, 140, 248, 0.28), 0 12px 30px var(--qa-active-glow);
}
.qa-card-active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 4px;
  z-index: 2;
  background: linear-gradient(180deg, #818cf8, #60a5fa);
}
.qa-card-active .qa-card-head {
  background: var(--qa-active-head-bg);
  border-bottom-color: var(--qa-active-border);
}
.qa-card-active .qa-question-block {
  background: var(--qa-active-question-bg);
}
.qa-card-active .qa-question-files {
  background: var(--qa-active-question-bg);
}
.qa-card-active .qa-reasoning-live,
.qa-card-active .qa-reasoning-done,
.qa-card-active .qa-reasoning-review,
.qa-card-active .qa-answer-section {
  background: var(--qa-active-bg);
}
.qa-active-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 18px;
  font-weight: 600;
  letter-spacing: 0.01em;
  color: var(--qa-active-badge-fg);
  background: var(--qa-active-badge-bg);
  white-space: nowrap;
}
.qa-active-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
  animation: qa-active-pulse 1.15s ease-in-out infinite;
}
@keyframes qa-active-pulse {
  0%,
  100% {
    opacity: 0.35;
    transform: scale(0.78);
  }
  50% {
    opacity: 1;
    transform: scale(1);
  }
}
.qa-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 16px;
  background: var(--el-fill-color-light);
  border-bottom: 1px solid var(--el-border-color-lighter);
  transition: background-color 0.35s ease, border-color 0.35s ease;
}
.qa-card-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.qa-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}
.qa-count {
  font-size: 12px;
}
.qa-question-block {
  padding: 14px 18px;
  background: var(--el-fill-color-lighter);
  border-bottom: 1px dashed var(--el-border-color);
  transition: background-color 0.35s ease;
}
.qa-question-label {
  font-size: 12px;
  letter-spacing: 1px;
  color: var(--el-text-color-secondary);
  margin-bottom: 4px;
}
.qa-body {
  font-size: 14px;
  line-height: 1.75;
  color: var(--el-text-color-regular);
  word-break: break-word;
  white-space: pre-wrap;
}
.qa-options {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.8;
  padding-left: 8px;
  margin-top: 6px;
  white-space: pre-wrap;
}
.qa-reasoning {
  padding: 11px 18px 12px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  transition: background-color 0.35s ease;
}
.qa-reasoning-live {
  background: var(--el-fill-color-lighter);
}
  .qa-reasoning-done {
    background: var(--el-bg-color);
  }
  .qa-reasoning-review {
    background: var(--el-fill-color-lighter);
  }
.qa-reasoning-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
  margin-bottom: 4px;
}
.qa-reasoning-live .qa-reasoning-head {
  color: var(--el-color-primary);
}
  .qa-reasoning-live-tag {
  margin-left: 2px;
  padding: 0 5px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 500;
  color: var(--el-color-primary);
    background: var(--el-color-primary-light-9);
  }
  .qa-reasoning-done-tag {
    margin-left: 2px;
    padding: 0 6px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 500;
    color: var(--el-color-success);
    background: var(--el-color-success-light-9);
  }
  .qa-reasoning-review .qa-reasoning-head {
    color: var(--el-color-success);
  }
  .qa-reasoning-review .qa-reasoning-text {
    color: var(--el-text-color-regular);
    max-height: 190px;
    overflow-y: auto;
  }
  .qa-reasoning-answer-reason {
    margin-top: 8px;
    padding-top: 8px;
    border-top: 1px dashed var(--el-border-color);
    font-size: 12.5px;
    line-height: 1.7;
    color: var(--el-text-color-regular);
    white-space: pre-wrap;
    word-break: break-word;
  }
  .qa-reasoning-answer-reason-label {
    color: var(--el-text-color-secondary);
    font-weight: 600;
  }
  .qa-answer-thinking .qa-reasoning-text {
    color: var(--el-text-color-regular);
  }
  .qa-answer-thinking-text {
    max-height: 220px;
    overflow-y: auto;
  }
  .qa-answer-reason.has-thinking {
    margin-top: 10px;
    padding-top: 10px;
    border-top: 1px dashed var(--el-border-color);
  }
  /* 思考过程 / 解析 / 答案出现时渐入上浮，避免整块信息突然“粘贴”出来 */
  .qa-reasoning-review,
  .qa-reasoning-done {
    animation: qa-reveal-up 0.42s cubic-bezier(0.22, 0.8, 0.3, 1) both;
  }
  .qa-reasoning-review .qa-reasoning-answer-reason {
    animation: qa-reveal-up 0.4s ease 0.14s both;
  }
  .qa-reasoning-done .qa-answer-thinking {
    animation: qa-reveal-up 0.4s ease both;
  }
  .qa-reasoning-done .qa-answer-reason.has-thinking {
    animation: qa-reveal-up 0.4s ease 0.14s both;
  }
  .qa-answer {
    animation: qa-reveal-up 0.42s ease 0.08s both;
  }
  .qa-answer-p {
    animation: qa-answer-line-in 0.38s ease both;
    animation-delay: calc(var(--p-index, 0) * 55ms);
  }
  @keyframes qa-reveal-up {
    from {
      opacity: 0;
      transform: translateY(9px);
      filter: blur(1.5px);
    }
    to {
      opacity: 1;
      transform: translateY(0);
      filter: blur(0);
    }
  }
  @keyframes qa-answer-line-in {
    from {
      opacity: 0;
      transform: translateY(6px);
    }
    to {
      opacity: 1;
      transform: translateY(0);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .qa-reasoning-review,
    .qa-reasoning-done,
    .qa-reasoning-review .qa-reasoning-answer-reason,
    .qa-reasoning-done .qa-answer-thinking,
    .qa-reasoning-done .qa-answer-reason.has-thinking,
    .qa-answer,
    .qa-answer-p {
      animation: none !important;
    }
  }
.qa-reasoning-text {
  font-size: 13px;
  line-height: 1.75;
  color: var(--el-text-color-secondary);
  white-space: pre-wrap;
  word-break: break-word;
  text-align: justify;
}
.qa-reasoning-live .qa-reasoning-text {
  color: var(--el-text-color-regular);
  font-size: 13.5px;
  max-height: 150px;
  overflow-y: auto;
}
.qa-thinking-text {
  scrollbar-width: thin;
}
.qa-answer-section {
  padding: 16px 20px 20px;
  background: var(--el-bg-color);
  transition: background-color 0.35s ease;
}
.qa-answer-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-color-success);
  margin-bottom: 10px;
}
.qa-confidence {
  margin-left: 4px;
  font-weight: 400;
}
.qa-answer {
  max-width: 880px;
  font-size: 15px;
  line-height: 1.95;
  color: var(--el-text-color-primary);
  letter-spacing: 0.01em;
  word-break: break-word;
}
.qa-answer-p {
  margin: 0 0 0.9em;
  white-space: pre-wrap;
  text-align: justify;
}
.qa-answer-p:last-child {
  margin-bottom: 0;
}
.qa-waiting {
  padding: 4px 0;
}
.task-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.task-progress {
  margin-bottom: 12px;
}
.progress-text {
  margin-top: 8px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  display: flex;
  align-items: center;
  gap: 6px;
}
.attach-box {
  background: var(--el-fill-color-light);
  border-radius: 6px;
  padding: 12px;
  margin-bottom: 12px;
}
.attach-title {
  font-weight: 600;
  margin-bottom: 8px;
  font-size: 14px;
}
.attach-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--el-border-color);
}
.attach-item:last-child {
  border-bottom: none;
}
.attach-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
}
.template-box {
  background: var(--el-fill-color-light);
  border-radius: 6px;
  padding: 12px;
  margin-bottom: 12px;
}
.template-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.template-title {
  font-weight: 600;
  font-size: 14px;
}
.template-tip {
  font-size: 12px;
  line-height: 1.6;
  margin: 6px 0 8px;
}
.template-item-wrap {
  padding: 6px 0;
  border-top: 1px dashed var(--el-border-color);
}
.template-item {
  display: flex;
  align-items: center;
  gap: 8px;
}
.template-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
}
.template-size {
  font-size: 12px;
}
.template-empty {
  font-size: 12px;
  padding-top: 4px;
}
.submission-box {
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  padding: 10px 12px;
  margin-bottom: 12px;
  background: var(--el-fill-color-light);
}
.submission-title {
  font-size: 13px;
  font-weight: 600;
  margin-bottom: 4px;
}
.submission-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 0;
}
.submission-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
}
.clickable-file {
  cursor: pointer;
}
.clickable-file:hover {
  color: var(--el-color-primary);
}
.submission-size {
  font-size: 12px;
}
.fp-compare {
  display: flex;
  gap: 12px;
  min-height: 300px;
}
.fp-col {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.fp-col-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
  padding: 6px 10px;
  background: var(--el-fill-color-light);
  border-radius: 6px 6px 0 0;
  border: 1px solid var(--el-border-color);
  border-bottom: none;
}
.fp-frame {
  width: 100%;
  height: 420px;
  border: 1px solid var(--el-border-color);
  border-radius: 0 0 6px 6px;
  background: var(--el-bg-color);
}
</style>

<style>
/* el-table 行点击手型（非 scoped，行是 el-table 内部元素） */
.clickable-row {
  cursor: pointer;
}
/* 作业查看面板：对话框本身不滚动，内部左侧资料栏与右侧作答区各自滚动 */
.detail-dialog {
  max-width: calc(100vw - 32px);
  padding: 0;
  border-radius: 16px;
  overflow: hidden;
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.18);
}
.detail-dialog .el-dialog__header {
  padding: 18px 24px 14px;
  margin-right: 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.detail-dialog .el-dialog__headerbtn {
  top: 16px;
  right: 18px;
  width: 32px;
  height: 32px;
}
.detail-dialog .el-dialog__body {
  padding: 0;
  max-height: none;
  overflow: hidden;
}
.detail-dialog .el-dialog__footer {
  padding: 12px 20px;
  border-top: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
}

/* 正在作答题目高亮：暗色主题覆盖（与亮色使用不同的深色底/高对比边框，保证可读性） */
html.dark .qa-card-active {
  --qa-active-bg: rgba(67, 56, 202, 0.22);
  --qa-active-head-bg: rgba(99, 102, 241, 0.32);
  --qa-active-question-bg: rgba(99, 102, 241, 0.16);
  --qa-active-border: #a5b4fc;
  --qa-active-glow: rgba(99, 102, 241, 0.3);
  --qa-active-badge-bg: rgba(129, 140, 248, 0.24);
  --qa-active-badge-fg: #e0e7ff;
  border-color: var(--qa-active-border);
  background: var(--qa-active-bg);
  box-shadow: 0 0 0 2px rgba(129, 140, 248, 0.32), 0 12px 30px var(--qa-active-glow);
}

/* ---- 成绩与批阅 ---- */
.grade-tab-status {
  display: inline-block;
  margin-left: 5px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--el-color-warning-light-9);
  color: var(--el-color-warning);
  font-size: 10.5px;
  font-weight: 600;
  line-height: 17px;
  vertical-align: 1px;
}
.grade-tab-status.is-reviewed {
  background: var(--el-color-success-light-9);
  color: var(--el-color-success);
}
.grade-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 2px 2px 14px;
}
.grade-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  min-height: 260px;
  padding: 30px 20px;
  border-radius: 13px;
  border: 1px dashed var(--el-border-color);
  background: var(--el-fill-color-lighter);
  text-align: center;
  font-size: 13px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}
.grade-state > .el-icon {
  font-size: 26px;
  color: var(--brand-primary);
}
.grade-state-error {
  color: var(--el-color-danger);
}
.grade-state-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.grade-state-desc {
  max-width: 460px;
  font-size: 12.5px;
  color: var(--el-text-color-secondary);
}
.grade-inline-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 9px;
  background: var(--el-color-danger-light-9);
  color: var(--el-color-danger);
  font-size: 12px;
}
.grade-progress-card,
.grade-score-card,
.grade-comment,
.grade-questions {
  border-radius: 13px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
  box-shadow: 0 3px 12px rgba(15, 23, 42, 0.04);
}
.grade-progress-card {
  padding: 15px 16px;
  background: linear-gradient(135deg, var(--el-color-primary-light-9), var(--el-fill-color-lighter) 62%, var(--el-bg-color));
}
.grade-section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.grade-questions-head {
  padding: 2px 2px 0;
}
.grade-section-title {
  font-size: 14px;
  font-weight: 700;
  line-height: 1.45;
  color: var(--el-text-color-primary);
}
.grade-section-sub {
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}
.grade-steps {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 9px;
  margin-top: 13px;
}
.grade-step {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  min-width: 0;
  padding: 10px 11px;
  border-radius: 10px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
  opacity: 0.72;
}
.grade-step.is-done {
  opacity: 1;
  border-color: var(--el-color-success-light-7);
  background: var(--el-color-success-light-9);
}
.grade-step.is-active {
  opacity: 1;
  border-color: var(--el-color-primary-light-5);
  background: var(--el-color-primary-light-9);
  box-shadow: 0 0 0 2px var(--el-color-primary-light-9);
}
.grade-step-dot {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 23px;
  height: 23px;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--el-fill-color-dark);
  color: var(--el-text-color-secondary);
  font-size: 11px;
  font-weight: 700;
}
.grade-step.is-done .grade-step-dot {
  background: var(--el-color-success);
  color: #fff;
}
.grade-step.is-active .grade-step-dot {
  background: var(--brand-primary);
  color: #fff;
}
.grade-step-body {
  min-width: 0;
}
.grade-step-title {
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--el-text-color-primary);
}
.grade-step-desc {
  margin-top: 2px;
  font-size: 11px;
  line-height: 1.55;
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;
}
.grade-score-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 16px 18px;
}
.grade-score-main {
  min-width: 0;
}
.grade-score-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}
.grade-score-value {
  display: flex;
  align-items: baseline;
  gap: 5px;
  margin-top: 4px;
  color: var(--el-text-color-secondary);
  line-height: 1.2;
}
.grade-score-value strong {
  font-size: 34px;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: var(--brand-primary);
  font-variant-numeric: tabular-nums;
}
.grade-score-value span {
  font-size: 14px;
  font-weight: 500;
}
.grade-score-value .grade-score-pending {
  font-size: 23px;
  color: var(--el-color-warning);
}
.grade-score-sub {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}
.grade-score-side {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
  flex-shrink: 0;
  max-width: 360px;
}
.grade-chip {
  display: flex;
  align-items: baseline;
  gap: 4px;
  padding: 5px 9px;
  border-radius: 8px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  font-size: 11px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}
.grade-chip b {
  font-size: 12px;
  font-weight: 700;
  color: var(--el-text-color-primary);
  font-variant-numeric: tabular-nums;
}
.grade-chip.is-correct b { color: var(--el-color-success); }
.grade-chip.is-wrong b { color: var(--el-color-danger); }
.grade-chip.is-partial b { color: var(--el-color-warning); }
.grade-chip.is-ungraded b { color: var(--el-color-warning); }
.grade-comment {
  padding: 14px 16px;
  background: linear-gradient(135deg, var(--el-color-warning-light-9), var(--el-fill-color-lighter));
  border-color: var(--el-color-warning-light-7);
}
.grade-comment-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 700;
  color: var(--el-color-warning-dark-2);
}
.grade-comment-title .el-icon {
  font-size: 15px;
}
.grade-comment-text {
  margin-top: 7px;
  font-size: 12.5px;
  line-height: 1.8;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.grade-questions {
  padding: 14px;
  background: transparent;
  border: none;
  box-shadow: none;
}
.grade-q-list {
  display: flex;
  flex-direction: column;
  gap: 11px;
  margin-top: 10px;
}
.grade-q-card {
  padding: 14px 15px;
  border-radius: 13px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
  box-shadow: 0 3px 12px rgba(15, 23, 42, 0.04);
  border-left: 3px solid var(--el-border-color);
}
.grade-q-card.is-correct { border-left-color: var(--el-color-success); }
.grade-q-card.is-wrong { border-left-color: var(--el-color-danger); }
.grade-q-card.is-partial { border-left-color: var(--el-color-warning); }
.grade-q-card.is-graded { border-left-color: var(--brand-primary); }
.grade-q-card.is-ungraded { border-left-color: var(--el-color-warning-light-3); }
.grade-q-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.grade-q-title-row {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
  min-width: 0;
}
.grade-q-no {
  font-size: 13px;
  font-weight: 700;
  color: var(--el-text-color-primary);
  white-space: nowrap;
}
.grade-judge-badge {
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color);
}
.grade-judge-badge.is-correct { color: var(--el-color-success); background: var(--el-color-success-light-9); }
.grade-judge-badge.is-wrong { color: var(--el-color-danger); background: var(--el-color-danger-light-9); }
.grade-judge-badge.is-partial { color: var(--el-color-warning); background: var(--el-color-warning-light-9); }
.grade-judge-badge.is-graded { color: var(--brand-primary); background: var(--el-color-primary-light-9); }
.grade-judge-badge.is-ungraded { color: var(--el-color-warning); background: var(--el-color-warning-light-9); }
.grade-q-score {
  flex-shrink: 0;
  white-space: nowrap;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  font-variant-numeric: tabular-nums;
}
.grade-q-score strong {
  font-size: 18px;
  font-weight: 800;
  color: var(--brand-primary);
}
.grade-q-card.is-wrong .grade-q-score strong { color: var(--el-color-danger); }
.grade-q-card.is-correct .grade-q-score strong { color: var(--el-color-success); }
.grade-q-score-pending {
  font-size: 12px;
  font-weight: 600;
  color: var(--el-color-warning);
}
.grade-q-title {
  margin-top: 7px;
  font-size: 13px;
  font-weight: 500;
  line-height: 1.75;
  color: var(--el-text-color-primary);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.grade-q-options {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
  gap: 4px 12px;
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
  font-size: 12px;
  line-height: 1.65;
  color: var(--el-text-color-secondary);
}
.grade-q-options li {
  padding: 4px 7px;
  border-radius: 6px;
  background: var(--el-fill-color-lighter);
  overflow-wrap: anywhere;
}
.grade-answer-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
  margin-top: 10px;
}
.grade-answer-block {
  min-width: 0;
  padding: 9px 11px;
  border-radius: 9px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
}
.grade-answer-label {
  margin-bottom: 4px;
  font-size: 11px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}
.grade-answer-text {
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.grade-answer-text.is-user { color: var(--el-text-color-primary); }
.grade-answer-text.is-correct { color: var(--el-color-success-dark-2); }
.grade-answer-text.is-empty { color: var(--el-text-color-placeholder); }
.grade-analysis {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin-top: 10px;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--el-color-primary-light-9);
  font-size: 12px;
  line-height: 1.75;
  color: var(--el-text-color-regular);
}
.grade-analysis-label {
  flex-shrink: 0;
  padding: 0 5px;
  border-radius: 4px;
  background: var(--el-color-primary-light-8);
  color: var(--brand-primary);
  font-size: 11px;
  font-weight: 600;
  line-height: 19px;
}
.grade-analysis-text {
  min-width: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.grade-q-pending-note {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 9px;
  font-size: 11.5px;
  line-height: 1.55;
  color: var(--el-text-color-secondary);
}
.grade-q-pending-note .el-icon {
  flex-shrink: 0;
}
@media (max-width: 760px) {
  .grade-steps {
    grid-template-columns: 1fr;
  }
  .grade-score-card {
    flex-direction: column;
    align-items: flex-start;
  }
  .grade-score-side {
    justify-content: flex-start;
    max-width: none;
  }
  .grade-answer-grid {
    grid-template-columns: 1fr;
  }
}
</style>
