<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { getSettings, updateSettings, getStorageInfo } from '@/api/setting'
import { useBrandingStore } from '@/store/modules/branding'
import RefreshControls from '@/components/RefreshControls.vue'

const settings = ref(null)
const storage = ref(null)
const loading = ref(false)
const brandingStore = useBrandingStore()

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    const [s, st] = await Promise.all([
      getSettings({ silentError: silent }),
      getStorageInfo({ silentError: silent })
    ])
    settings.value = s
    storage.value = st
  } catch (e) {
    /* 请求层已统一提示；自动刷新时静默 */
  } finally {
    if (!silent) loading.value = false
  }
}

function collectionsText(info) {
  const cols = info?.collections || {}
  const labels = {
    sessions: '会话',
    tasks: '任务',
    reports: '报告',
    assignments: '作业',
    notices: '通知',
    config: '配置'
  }
  return Object.entries(cols)
    .map(([key, value]) => `${labels[key] || key} ${value}`)
    .join(' · ')
}

async function onToggle(val) {
  try {
    await updateSettings(val)
    ElMessage.success(val ? '已开启自动提交（AI 完成后直接提交，无需审核）' : '已关闭自动提交（AI 完成后需人工审核）')
  } catch (e) {
    // 保存失败时回滚开关，避免界面状态与后端不一致
    if (settings.value) settings.value.auto_submit = !val
  }
}

onMounted(() => {
  brandingStore.load()
  load()
})
</script>

<template>
  <div class="page-shell">
    <div class="page-hero">
      <div>
        <div class="page-eyebrow">Settings</div>
        <h2 class="page-hero-title">系统设置</h2>
        <div class="page-hero-sub">
          配置自动提交策略，查看 AI 模型接入、数据存储与版本信息。
        </div>
      </div>
      <div class="page-actions">
        <RefreshControls :on-refresh="load" />
      </div>
    </div>

    <div class="settings-grid">
      <section class="surface-card settings-strategy">
        <div class="surface-body setting-feature">
          <div class="feature-icon">
            <el-icon><Promotion /></el-icon>
          </div>
          <div class="feature-text">
            <div class="feature-title">自动提交策略</div>
            <div class="feature-desc">
              开启后，AI 完成作业并生成报告后将直接提交，无需人工审核；关闭时会在「待审核」状态停下，由你确认后再提交。
            </div>
          </div>
          <el-switch v-if="settings" v-model="settings.auto_submit" @change="onToggle" />
        </div>
        <div v-if="settings" class="strategy-status">
          <span class="status-dot" :class="{ on: settings.auto_submit }"></span>
          <span>{{ settings.auto_submit ? '当前：AI 完成后直接提交' : '当前：AI 完成后等待你人工审核' }}</span>
        </div>
      </section>

      <section class="surface-card">
        <div class="surface-head">
          <div>
            <div class="surface-title">AI 配置</div>
            <div class="surface-sub">当前接入的模型服务</div>
          </div>
          <el-tag size="small" type="info" effect="plain">只读</el-tag>
        </div>
        <div class="surface-body">
          <div class="kv-list">
            <div class="kv-row">
              <span class="kv-key">AI 提供方</span>
              <span class="kv-val">{{ settings?.ai_provider || '—' }}</span>
            </div>
            <div class="kv-row">
              <span class="kv-key">模型</span>
              <span class="kv-val">{{ settings?.ai_model || '—' }}</span>
            </div>
            <div class="kv-row">
              <span class="kv-key">配置说明</span>
              <span class="kv-val">
                在 backend/.env 中配置 AI_API_KEY 等，并将 AI_PROVIDER 设为 openai_compatible 可接入真实大模型。
              </span>
            </div>
          </div>
        </div>
      </section>

      <section class="surface-card">
        <div class="surface-head">
          <div>
            <div class="surface-title">关于</div>
            <div class="surface-sub">当前应用版本</div>
          </div>
        </div>
        <div class="surface-body">
          <div class="version-tiles">
            <div class="version-tile">
              <span>前端版本</span>
              <strong>v{{ brandingStore.info.version }}</strong>
            </div>
            <div class="version-tile">
              <span>后端版本</span>
              <strong>v{{ settings?.version || '—' }}</strong>
            </div>
          </div>
        </div>
      </section>

      <section class="surface-card storage-card">
        <div class="surface-head">
          <div>
            <div class="surface-title">数据存储</div>
            <div class="surface-sub">数据库、缓存与业务记录</div>
          </div>
          <el-tag
            v-if="storage"
            size="small"
            :type="storage.database?.healthy?.ok ? 'success' : 'danger'"
            effect="plain"
          >
            {{ storage.database?.healthy?.ok ? '连接正常' : '连接异常' }}
          </el-tag>
        </div>
        <div class="surface-body">
          <div v-if="storage" class="kv-list">
            <div class="kv-row">
              <span class="kv-key">数据库后端</span>
              <span class="kv-val">{{ storage.database?.backend || '—' }}</span>
            </div>
            <div class="kv-row">
              <span class="kv-key">连接地址</span>
              <span class="kv-val mono">{{ storage.database?.url || '—' }}</span>
            </div>
            <div class="kv-row">
              <span class="kv-key">Redis 缓存</span>
              <span class="kv-val">
                <el-tag v-if="storage.redis?.enabled && storage.redis?.connected" size="small" type="success" effect="plain">已连接</el-tag>
                <el-tag v-else-if="storage.redis?.enabled" size="small" type="warning" effect="plain">已配置但未连接（自动降级数据库）</el-tag>
                <el-tag v-else size="small" type="info" effect="plain">未配置</el-tag>
                <span v-if="storage.redis?.url" class="redis-url">{{ storage.redis.url }}</span>
              </span>
            </div>
            <div class="kv-row">
              <span class="kv-key">业务记录</span>
              <span class="kv-val">{{ collectionsText(storage) }}</span>
            </div>
            <div class="kv-row">
              <span class="kv-key">作业资料 / 模板</span>
              <span class="kv-val">
                {{ storage.templates ?? 0 }} 个（模板、示例、参考资料的原文件与抽取文本均存数据库）
              </span>
            </div>
          </div>
          <div class="settings-note">
            本地默认 SQLite；线上通过 backend/.env 的 DATABASE_URL 切换 MySQL / PostgreSQL；配置 REDIS_URL 后可启用 Redis 缓存，Redis 不可用时自动回退到数据库。
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.settings-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  align-items: start;
}
.settings-strategy,
.storage-card {
  grid-column: 1 / -1;
}
.settings-strategy {
  overflow: hidden;
}
.setting-feature {
  display: flex;
  align-items: center;
  gap: 14px;
  padding-bottom: 14px;
}
.feature-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  flex-shrink: 0;
  border-radius: 12px;
  color: #fff;
  font-size: 20px;
  background: linear-gradient(135deg, #6366f1, #8b5cf6);
  box-shadow: 0 8px 18px rgba(99, 102, 241, 0.26);
}
.feature-text {
  flex: 1;
  min-width: 0;
}
.feature-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.feature-desc {
  margin-top: 4px;
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--el-text-color-secondary);
}
.strategy-status {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 10px 20px;
  border-top: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #94a3b8;
}
.status-dot.on {
  background: #10b981;
  box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.14);
}
.version-tiles {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.version-tile {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 14px;
  border-radius: 12px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
}
.version-tile span {
  font-size: 11.5px;
  color: var(--el-text-color-secondary);
}
.version-tile strong {
  font-size: 18px;
  font-weight: 700;
  color: var(--el-text-color-primary);
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}
.redis-url {
  display: inline-block;
  margin-left: 8px;
  font-size: 11.5px;
  color: var(--el-text-color-secondary);
  word-break: break-all;
}
.settings-note {
  margin-top: 16px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
  font-size: 12px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}
@media (max-width: 900px) {
  .settings-grid {
    grid-template-columns: 1fr;
  }
  .settings-strategy,
  .storage-card {
    grid-column: auto;
  }
  .setting-feature {
    flex-wrap: wrap;
  }
}
</style>
