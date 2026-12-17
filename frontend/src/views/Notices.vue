<script setup>
import { ref, onMounted } from 'vue'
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

const kindMap = {
  file: { text: '文件型作业', type: 'warning' },
  online: { text: '在线答题', type: 'primary' },
  other: { text: '其他', type: 'info' }
}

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

async function onRun(notice) {
  if (notice.kind === 'other') {
    ElMessage.info('该通知非作业，无需自动化处理')
    return
  }
  running.value = notice.notice_id
  try {
    await runNotice(notice.notice_id, autoSubmit.value ? true : false)
    ElMessage.success(`已发起自动化处理：${notice.title}`)
    router.push('/')
  } catch (e) {
    /* 错误已统一处理 */
  } finally {
    running.value = ''
  }
}

function attachmentCount(notice) {
  return notice.attachments?.length || 0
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
          自动识别「文件型作业 / 在线答题」并一键发起 AI 处理，非作业通知会自动忽略。
        </div>
      </div>
      <div class="page-actions">
        <div class="switch-pill">
          <span class="switch-pill-label">提交策略</span>
          <el-switch v-model="autoSubmit" active-text="自动提交" inactive-text="人工审核" />
        </div>
        <RefreshControls :on-refresh="load" />
      </div>
    </div>

    <section class="surface-card">
      <div class="list-table-head">
        <div>
          <div class="surface-title">通知列表</div>
          <div class="surface-sub">来自学习通的消息与作业通知</div>
        </div>
        <span class="list-count">
          {{ loading && !loadedOnce ? '加载中…' : `共 ${notices.length} 条` }}
        </span>
      </div>
      <div v-if="loading && !loadedOnce" class="table-skeleton">
        <div v-for="n in 8" :key="n" class="skeleton-row">
          <span class="skeleton-block" style="width: 82px"></span>
          <span class="skeleton-block" style="width: 22%; margin-left: 24px"></span>
          <span class="skeleton-block" style="width: 11%; margin-left: auto"></span>
          <span class="skeleton-block" style="width: 8%"></span>
          <span class="skeleton-block" style="width: 12%"></span>
          <span class="skeleton-block" style="width: 9%"></span>
        </div>
      </div>
      <el-table v-else :data="notices" empty-text="暂无通知" class="content-fade">
        <el-table-column label="类型" width="120">
          <template #default="{ row }">
            <el-tag :type="kindMap[row.kind]?.type || 'info'" size="small" effect="plain">
              {{ kindMap[row.kind]?.text || row.kind }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
        <el-table-column prop="course_name" label="课程" width="150" />
        <el-table-column prop="creator" label="发送人" width="110" />
        <el-table-column label="附件/链接" width="130">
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
        <el-table-column prop="complete_time" label="时间" width="160" />
        <el-table-column label="操作" width="130" fixed="right" align="right">
          <template #default="{ row }">
            <el-button
              v-if="row.kind !== 'other'"
              type="primary"
              size="small"
              :loading="running === row.notice_id"
              @click="onRun(row)"
            >
              自动完成
            </el-button>
            <span v-else class="text-muted">无需处理</span>
          </template>
        </el-table-column>
      </el-table>
    </section>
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
.notice-meta {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  color: var(--el-text-color-secondary);
}
</style>
