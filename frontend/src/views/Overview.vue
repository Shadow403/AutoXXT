<script setup>
import { ref, computed, onMounted } from 'vue'
import { listAssignments } from '@/api/assignment'
import { listTasks } from '@/api/assignment'
import { listReports } from '@/api/report'
import { listNotices } from '@/api/notice'
import { getUsageSummary } from '@/api/setting'
import RefreshControls from '@/components/RefreshControls.vue'

const loading = ref(false)
const loadedOnce = ref(false)
const assignments = ref([])
const tasks = ref([])
const reports = ref([])
const notices = ref([])
const usageSummary = ref(null)

async function load(silent = false, manual = false) {
  if (!silent) loading.value = true
  try {
    const [a, t, r, n, u] = await Promise.all([
      listAssignments({ refresh: manual, silentError: silent }),
      listTasks({ silentError: silent }),
      listReports({ silentError: silent }),
      listNotices({ refresh: manual, silentError: silent }),
      getUsageSummary({ silentError: silent }).catch(() => null)
    ])
    assignments.value = a
    tasks.value = t
    reports.value = r
    notices.value = n
    if (u) usageSummary.value = u
  } catch (e) {
    /* 错误已统一处理 */
  } finally {
    if (!silent) loading.value = false
    loadedOnce.value = true
  }
}

// ---- 作业统计 ----
const assignmentStats = computed(() => {
  const list = assignments.value
  const byStatus = {}
  for (const a of list) {
    byStatus[a.status] = (byStatus[a.status] || 0) + 1
  }
  const byCourse = {}
  for (const a of list) {
    const c = a.course_name || '未分类'
    byCourse[c] = (byCourse[c] || 0) + 1
  }
  return { total: list.length, byStatus, byCourse }
})

// ---- 任务统计 ----
const taskStats = computed(() => {
  const list = tasks.value
  const byStatus = {}
  for (const t of list) {
    byStatus[t.status] = (byStatus[t.status] || 0) + 1
  }
  const submitted = list.filter((t) => t.status === 'submitted').length
  return { total: list.length, byStatus, submitted }
})

// ---- 报告统计 ----
const reportStats = computed(() => {
  const list = reports.value
  const withDocx = list.filter((r) => r && r.docx_path).length
  return { total: list.length, withDocx }
})

const taskStatusLabel = {
  pending: '排队中',
  running: '代做中',
  done: '待审核',
  approved: '已通过',
  submitting: '提交中',
  submitted: '已提交',
  failed: '失败'
}
const taskStatusType = {
  pending: 'info',
  running: 'warning',
  done: 'primary',
  approved: 'success',
  submitting: 'warning',
  submitted: 'success',
  failed: 'danger'
}

const assignmentStatusType = {
  已完成: 'success',
  未提交: 'warning',
  待批阅: 'primary'
}

// 课程分布条形图数据（取前 8）
const courseRows = computed(() => {
  const entries = Object.entries(assignmentStats.value.byCourse)
  entries.sort((a, b) => b[1] - a[1])
  const max = entries.length ? entries[0][1] : 1
  return entries.slice(0, 8).map(([name, count]) => ({
    name,
    count,
    pct: Math.round((count / max) * 100)
  }))
})

// ---- AI Token 用量 ----
const emptyUsageStats = () => ({
  prompt_tokens: 0,
  completion_tokens: 0,
  total_tokens: 0,
  calls: 0,
  estimated_calls: 0
})
const usageTotal = computed(() => usageSummary.value?.total || emptyUsageStats())
const usageToday = computed(() => usageSummary.value?.today || emptyUsageStats())
const usageSceneLabel = {
  answer: '逐题作答',
  docx: '模板 / 实验报告生成',
  submission_files: '提交文件生成',
  persona_prompt: '人格提示词生成',
  other: '其他 AI 调用'
}
const usageSceneRows = computed(() => {
  const map = usageSummary.value?.by_scene || {}
  const rows = Object.entries(map).map(([scene, stats]) => ({
    scene,
    label: usageSceneLabel[scene] || scene,
    ...stats
  }))
  rows.sort((a, b) => b.total_tokens - a.total_tokens)
  const max = Math.max(...rows.map((r) => r.total_tokens), 1)
  return rows.map((r) => ({
    ...r,
    pct: r.total_tokens ? Math.max(3, Math.round((r.total_tokens / max) * 100)) : 0
  }))
})
function formatTokens(n) {
  return Number(n || 0).toLocaleString('zh-CN')
}

onMounted(load)
</script>

<template>
  <div class="page-shell">
    <div class="page-hero">
      <div>
        <div class="page-eyebrow">Overview</div>
        <h2 class="page-hero-title">数据总览</h2>
        <div class="page-hero-sub">
          学习通作业、AI 代做任务与报告产出的整体运行情况。
        </div>
      </div>
      <div class="page-actions">
        <RefreshControls :on-refresh="load" />
      </div>
    </div>

    <div v-if="loading && !loadedOnce" class="stat-cards">
      <div v-for="n in 5" :key="n" class="stat-card">
        <div class="skeleton-block sk-stat-icon"></div>
        <div class="sk-stat-lines">
          <div class="skeleton-block sk-line" style="width: 52px"></div>
          <div class="skeleton-block" style="width: 76px; height: 26px"></div>
          <div class="skeleton-block sk-line" style="width: 86px"></div>
        </div>
      </div>
    </div>
    <div v-else class="stat-cards content-fade">
      <div class="stat-card">
        <div class="stat-icon tone-indigo"><el-icon><List /></el-icon></div>
        <div class="stat-body">
          <div class="stat-label">作业总数</div>
          <div class="stat-num">{{ assignmentStats.total }}</div>
          <div class="stat-hint">未提交 {{ assignmentStats.byStatus['未提交'] || 0 }} 项</div>
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-icon tone-amber"><el-icon><Cpu /></el-icon></div>
        <div class="stat-body">
          <div class="stat-label">代做任务</div>
          <div class="stat-num">{{ taskStats.total }}</div>
          <div class="stat-hint">已提交 {{ taskStats.submitted }} 项</div>
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-icon tone-emerald"><el-icon><Document /></el-icon></div>
        <div class="stat-body">
          <div class="stat-label">报告总数</div>
          <div class="stat-num">{{ reportStats.total }}</div>
          <div class="stat-hint">含文档 {{ reportStats.withDocx }} 份</div>
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-icon tone-slate"><el-icon><Message /></el-icon></div>
        <div class="stat-body">
          <div class="stat-label">通知总数</div>
          <div class="stat-num">{{ notices.length }}</div>
          <div class="stat-hint">收件中心累计</div>
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-icon tone-cyan"><el-icon><Coin /></el-icon></div>
        <div class="stat-body">
          <div class="stat-label">Token 消耗</div>
          <div class="stat-num">{{ formatTokens(usageTotal.total_tokens) }}</div>
          <div class="stat-hint">今日 {{ formatTokens(usageToday.total_tokens) }} · 调用 {{ usageTotal.calls }} 次</div>
        </div>
      </div>
    </div>

    <section v-if="loadedOnce" class="surface-card token-card content-fade">
      <div class="surface-head token-card-head">
        <div>
          <div class="surface-title">AI Token 消耗</div>
          <div class="surface-sub">按 AI 接口返回的 usage 统计；覆盖 AI 做题、模板生成与提交文件生成等全部调用</div>
          <div class="token-note token-note-head">
            <span v-if="usageSummary?.tracking_since">统计起始：{{ usageSummary.tracking_since }} · </span>
            优先采用模型返回的实际 usage；接口未返回 usage 时按字符估算并计入“估算调用”。历史版本已产生的消耗无法追溯；后续线上计费可按模型单价换算本页总额。
          </div>
        </div>
        <div class="token-total">
          <span class="token-total-label">累计消耗</span>
          <strong>{{ formatTokens(usageTotal.total_tokens) }}</strong>
          <span class="token-total-unit">Token</span>
        </div>
      </div>
      <div class="surface-body">
        <div class="token-metrics">
          <div class="token-mini">
            <span>今日消耗</span>
            <b>{{ formatTokens(usageToday.total_tokens) }}</b>
            <small>今日调用 {{ usageToday.calls }} 次</small>
          </div>
          <div class="token-mini">
            <span>输入 Token</span>
            <b>{{ formatTokens(usageTotal.prompt_tokens) }}</b>
            <small>Prompt / 上下文</small>
          </div>
          <div class="token-mini">
            <span>输出 Token</span>
            <b>{{ formatTokens(usageTotal.completion_tokens) }}</b>
            <small>AI 生成的回答 / 内容</small>
          </div>
          <div class="token-mini">
            <span>AI 调用次数</span>
            <b>{{ formatTokens(usageTotal.calls) }}</b>
            <small v-if="usageTotal.estimated_calls">其中 {{ usageTotal.estimated_calls }} 次为字符估算</small>
            <small v-else>按实际 usage 统计</small>
          </div>
        </div>

        <div v-if="usageSceneRows.length" class="token-breakdown">
          <div class="token-breakdown-title">按用途分布</div>
          <div v-for="row in usageSceneRows" :key="row.scene" class="token-scene-row">
            <span class="token-scene-name">{{ row.label }}</span>
            <div class="token-bar">
              <div class="token-bar-inner" :style="{ width: row.pct + '%' }"></div>
            </div>
            <span class="token-scene-value">{{ formatTokens(row.total_tokens) }} Token · {{ row.calls }} 次</span>
          </div>
        </div>
        <div v-else class="token-empty">
          暂无 Token 消耗记录。发起 AI 做题任务后，会按当前学习通账号自动累计。
        </div>

      </div>
    </section>

    <div v-if="loading && !loadedOnce" class="overview-grid">
      <section v-for="n in 4" :key="n" class="surface-card">
        <div class="surface-head">
          <div style="flex: 1">
            <div class="skeleton-block" style="width: 120px; height: 15px; margin-bottom: 8px"></div>
            <div class="skeleton-block sk-line" style="width: 190px"></div>
          </div>
        </div>
        <div class="surface-body">
          <div v-for="m in n === 1 ? 3 : 2" :key="m" class="skeleton-row" style="padding: 12px 0">
            <span class="skeleton-block" style="width: 72px"></span>
            <span class="skeleton-block" style="flex: 1"></span>
            <span class="skeleton-block" style="width: 24px"></span>
          </div>
        </div>
      </section>
    </div>
    <div v-else class="overview-grid content-fade">
      <section class="surface-card">
        <div class="surface-head">
          <div>
            <div class="surface-title">作业状态分布</div>
            <div class="surface-sub">按学习通返回的作业状态统计</div>
          </div>
        </div>
        <div class="surface-body">
          <div v-if="!assignmentStats.total" class="panel-empty">暂无数据</div>
          <div v-else class="status-list">
            <div v-for="(count, status) in assignmentStats.byStatus" :key="status" class="status-row">
              <el-tag :type="assignmentStatusType[status] || 'info'" size="small">{{ status }}</el-tag>
              <el-progress
                :percentage="Math.round((count / assignmentStats.total) * 100)"
                :stroke-width="8"
                :show-text="false"
                class="status-progress"
              />
              <span class="status-count">{{ count }}</span>
            </div>
          </div>
        </div>
      </section>

      <section class="surface-card">
        <div class="surface-head">
          <div>
            <div class="surface-title">代做任务状态</div>
            <div class="surface-sub">从排队、作答到审核与提交的任务进度</div>
          </div>
        </div>
        <div class="surface-body">
          <div v-if="!taskStats.total" class="panel-empty">暂无数据</div>
          <div v-else class="status-list">
            <div
              v-for="(count, status) in taskStats.byStatus"
              :key="status"
              class="status-row"
            >
              <el-tag :type="taskStatusType[status] || 'info'" size="small">
                {{ taskStatusLabel[status] || status }}
              </el-tag>
              <el-progress
                :percentage="Math.round((count / taskStats.total) * 100)"
                :stroke-width="8"
                :show-text="false"
                class="status-progress"
              />
              <span class="status-count">{{ count }}</span>
            </div>
          </div>
        </div>
      </section>

      <section class="surface-card">
        <div class="surface-head">
          <div>
            <div class="surface-title">课程作业分布</div>
            <div class="surface-sub">按课程统计的作业数量（前 8 门）</div>
          </div>
        </div>
        <div class="surface-body">
          <div v-if="!courseRows.length" class="panel-empty">暂无数据</div>
          <div v-else class="course-list">
            <div v-for="row in courseRows" :key="row.name" class="course-row">
              <div class="course-name" :title="row.name">{{ row.name }}</div>
              <div class="course-bar">
                <div class="course-bar-inner" :style="{ width: row.pct + '%' }"></div>
              </div>
              <span class="status-count">{{ row.count }}</span>
            </div>
          </div>
        </div>
      </section>

      <section class="surface-card">
        <div class="surface-head">
          <div>
            <div class="surface-title">报告产出</div>
            <div class="surface-sub">AI 作答完成后生成的文字报告与文档</div>
          </div>
        </div>
        <div class="surface-body">
          <div class="metric-grid">
            <div class="metric-tile">
              <span class="metric-label">报告总数</span>
              <span class="metric-value">{{ reportStats.total }}</span>
            </div>
            <div class="metric-tile">
              <span class="metric-label">含 docx 文档</span>
              <span class="metric-value">{{ reportStats.withDocx }}</span>
            </div>
            <div class="metric-tile">
              <span class="metric-label">已提交任务</span>
              <span class="metric-value">{{ taskStats.submitted }}</span>
            </div>
          </div>
          <div class="panel-note">报告包含 AI 生成文字版与可下载文档，可在报告中心查看详情。</div>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
  .stat-cards {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
    gap: 16px;
  }
.stat-card {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 20px 22px;
  border-radius: var(--app-card-radius);
  background: var(--el-bg-color);
  border: 1px solid var(--app-border);
  box-shadow: var(--app-card-shadow);
  transition: background-color 0.25s ease, border-color 0.25s ease,
    box-shadow 0.25s ease, transform 0.25s ease;
}
.stat-card:hover {
  transform: translateY(-2px);
  box-shadow: var(--app-card-shadow-hover);
}
.stat-icon {
  width: 50px;
  height: 50px;
  border-radius: 14px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-size: 23px;
  flex-shrink: 0;
}
.stat-icon.tone-indigo {
  background: linear-gradient(135deg, #6366f1, #8b5cf6);
  box-shadow: 0 8px 18px rgba(99, 102, 241, 0.28);
}
.stat-icon.tone-amber {
  background: linear-gradient(135deg, #f59e0b, #f97316);
  box-shadow: 0 8px 18px rgba(245, 158, 11, 0.24);
}
.stat-icon.tone-emerald {
  background: linear-gradient(135deg, #10b981, #059669);
  box-shadow: 0 8px 18px rgba(16, 185, 129, 0.24);
}
  .stat-icon.tone-slate {
    background: linear-gradient(135deg, #64748b, #475569);
    box-shadow: 0 8px 18px rgba(71, 85, 105, 0.22);
  }
  .stat-icon.tone-cyan {
    background: linear-gradient(135deg, #06b6d4, #3b82f6);
    box-shadow: 0 8px 18px rgba(6, 182, 212, 0.26);
  }
  .token-card {
    margin-top: 16px;
  }
  .token-card-head {
    align-items: center;
    gap: 16px;
  }
  .token-total {
    display: flex;
    align-items: baseline;
    gap: 6px;
    flex-shrink: 0;
    white-space: nowrap;
  }
  .token-total-label {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .token-total strong {
    font-size: 28px;
    line-height: 1;
    font-weight: 800;
    color: var(--el-color-primary);
    font-variant-numeric: tabular-nums;
  }
  .token-total-unit {
    font-size: 12px;
    font-weight: 600;
    color: var(--el-text-color-secondary);
  }
  .token-metrics {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
  }
  .token-mini {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 12px 14px;
    border-radius: 12px;
    border: 1px solid var(--el-border-color-extra-light);
    background: var(--el-fill-color-lighter);
  }
  .token-mini span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .token-mini b {
    font-size: 19px;
    line-height: 1.25;
    color: var(--el-text-color-primary);
    font-variant-numeric: tabular-nums;
  }
  .token-mini small {
    font-size: 11px;
    color: var(--el-text-color-secondary);
  }
  .token-breakdown {
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin-top: 18px;
    padding-top: 16px;
    border-top: 1px solid var(--app-border);
  }
  .token-breakdown-title {
    font-size: 12px;
    font-weight: 700;
    color: var(--el-text-color-regular);
  }
  .token-scene-row {
    display: grid;
    grid-template-columns: 150px minmax(80px, 1fr) 190px;
    align-items: center;
    gap: 12px;
    font-size: 12px;
  }
  .token-scene-name {
    color: var(--el-text-color-regular);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .token-bar {
    height: 8px;
    border-radius: 999px;
    background: var(--el-fill-color-darker);
    overflow: hidden;
  }
  .token-bar-inner {
    height: 100%;
    border-radius: inherit;
    background: linear-gradient(90deg, #06b6d4, #6366f1);
    transition: width 0.35s ease;
  }
  .token-scene-value {
    text-align: right;
    color: var(--el-text-color-secondary);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .token-empty {
    margin-top: 16px;
    padding: 18px 14px;
    border-radius: 12px;
    border: 1px dashed var(--el-border-color);
    text-align: center;
    font-size: 12.5px;
    color: var(--el-text-color-secondary);
  }
  .token-note {
    margin-top: 14px;
    font-size: 11.5px;
    line-height: 1.65;
    color: var(--el-text-color-secondary);
  }
  .token-note-head {
    margin-top: 6px;
    max-width: 900px;
  }
.sk-stat-icon {
  width: 50px;
  height: 50px;
  border-radius: 14px;
  flex-shrink: 0;
}
.sk-stat-lines {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
}
.stat-body {
  min-width: 0;
}
.stat-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.stat-num {
  font-size: 28px;
  font-weight: 700;
  line-height: 1.25;
  color: var(--el-text-color-primary);
}
.stat-hint {
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--el-text-color-secondary);
}
.overview-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}
.panel-empty {
  color: var(--el-text-color-secondary);
  text-align: center;
  padding: 36px 0;
  font-size: 13px;
}
.status-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.status-row {
  display: flex;
  align-items: center;
  gap: 12px;
}
.status-row .el-tag {
  width: 76px;
  flex-shrink: 0;
  justify-content: center;
}
.status-progress {
  flex: 1;
}
.status-count {
  width: 28px;
  text-align: right;
  font-weight: 600;
  color: var(--el-text-color-primary);
  flex-shrink: 0;
}
.course-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.course-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.course-name {
  width: 140px;
  flex-shrink: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
}
.course-bar {
  flex: 1;
  height: 10px;
  background: var(--el-fill-color-lighter);
  border-radius: 999px;
  overflow: hidden;
}
.course-bar-inner {
  height: 100%;
  background: var(--brand-gradient);
  border-radius: 999px;
  transition: width 0.4s ease;
}
.metric-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.metric-tile {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 14px;
  border-radius: 12px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
}
.metric-label {
  font-size: 11.5px;
  line-height: 1.4;
  color: var(--el-text-color-secondary);
}
.metric-value {
  font-size: 23px;
  font-weight: 700;
  line-height: 1.1;
  color: var(--el-text-color-primary);
}
.panel-note {
  margin-top: 14px;
  font-size: 12px;
  line-height: 1.65;
  color: var(--el-text-color-secondary);
}
@media (max-width: 1000px) {
  .stat-cards {
    grid-template-columns: repeat(2, 1fr);
  }
  .overview-grid {
    grid-template-columns: 1fr;
  }
  .token-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .token-scene-row {
    grid-template-columns: 120px minmax(60px, 1fr);
  }
  .token-scene-value {
    grid-column: 2;
    text-align: left;
  }
}
@media (max-width: 560px) {
  .stat-cards {
    grid-template-columns: 1fr;
  }
  .token-metrics {
    grid-template-columns: 1fr;
  }
  .token-card-head {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
