<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { getSettings, updateSettings, getStorageInfo } from '@/api/setting'
import { useBrandingStore } from '@/store/modules/branding'
import RefreshControls from '@/components/RefreshControls.vue'
import LegalDialog from '@/components/LegalDialog.vue'
import AGPL_LICENSE_TEXT from '@/assets/licenses/AGPL-3.0-or-later.txt?raw'

const settings = ref(null)
const storage = ref(null)
const loading = ref(false)
const savingAutoSubmit = ref(false)
const brandingStore = useBrandingStore()
const isProduction = import.meta.env.PROD
const GITHUB_URL = 'https://github.com/Shadow403/AutoXXT'
const AGPL_URL = 'https://www.gnu.org/licenses/agpl-3.0.html'
const licenseDialogVisible = ref(false)
const legalDialogVisible = ref(false)
const legalDialogTab = ref('agreement')

function openLegal(tab = 'agreement') {
  legalDialogTab.value = tab === 'storage' ? 'storage' : 'agreement'
  legalDialogVisible.value = true
}

const heroSub = computed(() =>
  isProduction
    ? '配置 AI 完成作业后的提交策略，查看应用版本与品牌信息。'
    : '配置 AI 完成作业后的提交策略，查看当前模型接入、数据存储与版本信息。'
)

const providerLabel = computed(() => {
  const provider = settings.value?.ai_provider || ''
  if (provider === 'openai_compatible') return 'OpenAI 兼容接口'
  if (provider === 'mock') return '本地模拟 Mock'
  return provider || '未配置'
})

const aiServiceLabel = computed(() => settings.value?.ai_service_name || providerLabel.value)
const aiModelLabel = computed(() => settings.value?.ai_model_label || settings.value?.ai_model || '未配置模型')
const aiProtocolLabel = computed(() => settings.value?.ai_protocol_label || providerLabel.value)
const aiReady = computed(() => {
  const s = settings.value
  if (!s) return false
  if (typeof s.ai_configured === 'boolean') return s.ai_configured
  return Boolean(s.ai_model) && (s.ai_provider === 'mock' || Boolean(s.ai_api_key_configured))
})
const aiModelSummary = computed(() => {
  const label = aiModelLabel.value
  const modelId = settings.value?.ai_model || ''
  if (modelId && modelId !== label) return `${label}（${modelId}）`
  return label || '—'
})
const aiEndpointLabel = computed(() => {
  const s = settings.value
  if (!s) return '—'
  if (s.ai_provider === 'mock') return '本地模拟，不发起外部请求'
  return s.ai_base_url || '未配置接口地址'
})
const aiKeyLabel = computed(() => {
  const s = settings.value
  if (!s) return '—'
  if (s.ai_provider === 'mock') return '本地模拟，无需 API 密钥'
  if (!s.ai_api_key_configured) return '未配置 AI_API_KEY'
  return `已配置（${aiServiceLabel.value} API 密钥，明文已隐藏）`
})

const backendLabel = computed(() => {
  const backend = String(storage.value?.database?.backend || '').toLowerCase()
  if (backend === 'sqlite') return 'SQLite 本地数据库'
  if (backend === 'mysql') return 'MySQL 数据库'
  if (backend === 'postgresql') return 'PostgreSQL 数据库'
  return storage.value?.database?.dialect || backend || '未知数据库'
})

const storageHealthy = computed(() => Boolean(storage.value?.database?.healthy?.ok))

const statusText = computed(() => {
  if (!settings.value) return '—'
  return settings.value.auto_submit ? '自动提交' : '人工审核'
})

const statusSummary = computed(() => {
  if (!settings.value) return '正在读取当前策略'
  return settings.value.auto_submit
    ? 'AI 完成后直接提交，无需人工确认'
    : 'AI 完成后等待人工确认再提交'
})

const redisState = computed(() => {
  const redis = storage.value?.redis
  if (!redis) return { text: '—', type: 'info', desc: '' }
  if (redis.enabled && redis.connected) {
    return { text: '已连接', type: 'success', desc: 'Redis 缓存已启用并连接正常' }
  }
  if (redis.enabled) {
    return { text: '已配置未连接', type: 'warning', desc: 'Redis 已配置但当前未连接，自动降级使用数据库' }
  }
  return { text: '未配置', type: 'info', desc: '未启用 Redis，缓存直接使用本地数据库' }
})

const COLLECTION_LABELS = {
  assignments: '作业缓存',
  notices: '收件通知',
  tasks: '代做任务',
  reports: '报告记录',
  templates: '资料模板',
  sessions: '登录会话',
  config: '账号配置',
  token_usage: 'Token 记录',
  remote_cache: '远程缓存'
}

const collectionItems = computed(() => {
  const info = storage.value
  if (!info) return []
  const cols = info.collections || {}
  const order = ['assignments', 'notices', 'tasks', 'reports', 'templates', 'sessions', 'config', 'token_usage']
  const items = []
  const seen = new Set()
  for (const key of order) {
    if (key === 'templates') {
      if (info.templates !== undefined) {
        items.push({ key, label: COLLECTION_LABELS.templates, count: info.templates })
        seen.add(key)
      }
    } else if (key in cols) {
      items.push({ key, label: COLLECTION_LABELS[key] || key, count: cols[key] })
      seen.add(key)
    }
  }
  for (const [key, count] of Object.entries(cols)) {
    if (!seen.has(key)) items.push({ key, label: COLLECTION_LABELS[key] || key, count })
  }
  return items
})

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    const requests = [getSettings({ silentError: silent })]
    // 生产环境不展示配置信息，也不请求存储配置/数据库路径等敏感运维数据
    if (!isProduction) requests.push(getStorageInfo({ silentError: silent }))
    const [s, st] = await Promise.all(requests)
    settings.value = s
    storage.value = isProduction ? null : st
  } catch (e) {
    /* 请求层已统一提示；自动刷新时静默 */
  } finally {
    if (!silent) loading.value = false
  }
}

async function onToggle(val) {
  if (!settings.value) return
  savingAutoSubmit.value = true
  try {
    await updateSettings(val)
    settings.value.auto_submit = val
    ElMessage.success(
      val
        ? '已开启自动提交（AI 完成后直接提交，无需审核）'
        : '已关闭自动提交（AI 完成后需人工审核）'
    )
  } catch (e) {
    // 保存失败时回滚开关，避免界面状态与后端不一致
    settings.value.auto_submit = !val
  } finally {
    savingAutoSubmit.value = false
  }
}

onMounted(() => {
  brandingStore.load()
  load()
})
</script>

<template>
  <div class="page-shell settings-page">
    <div class="page-hero">
      <div>
        <div class="page-eyebrow">Settings</div>
        <h2 class="page-hero-title">系统设置</h2>
        <div class="page-hero-sub">
          {{ heroSub }}
        </div>
      </div>
      <div class="page-actions">
        <RefreshControls :on-refresh="load" />
      </div>
    </div>

    <div class="summary-grid" :class="{ 'is-production': isProduction }">
      <div class="summary-card">
        <div class="summary-icon tone-indigo"><el-icon><Promotion /></el-icon></div>
        <div class="summary-content">
          <div class="summary-label">自动提交策略</div>
          <div class="summary-value">{{ statusText }}</div>
          <div class="summary-sub">{{ statusSummary }}</div>
        </div>
      </div>
      <div v-if="!isProduction" class="summary-card">
        <div class="summary-icon tone-violet"><el-icon><MagicStick /></el-icon></div>
        <div class="summary-content">
          <div class="summary-label">当前 AI 模型</div>
          <div class="summary-value summary-value-model">{{ aiModelLabel }}</div>
          <div class="summary-sub">{{ aiServiceLabel }} · {{ aiProtocolLabel }}</div>
        </div>
      </div>
      <div v-if="!isProduction" class="summary-card">
        <div class="summary-icon tone-teal"><el-icon><Coin /></el-icon></div>
        <div class="summary-content">
          <div class="summary-label">数据存储</div>
          <div class="summary-value summary-value-model">{{ storage ? (storage.database?.backend || '—') : '—' }}</div>
          <div class="summary-sub">
            <span class="inline-dot" :class="{ ok: storageHealthy }"></span>
            {{ storage ? (storageHealthy ? '连接正常' : '连接异常') : '正在检查' }}
          </div>
        </div>
      </div>
      <div class="summary-card">
        <div class="summary-icon tone-amber"><el-icon><Monitor /></el-icon></div>
        <div class="summary-content">
          <div class="summary-label">应用版本</div>
          <div class="summary-value summary-value-model">v{{ settings?.version || '—' }}</div>
          <div class="summary-sub">{{ brandingStore.info.name || 'AUTOXXT' }} · 后端服务</div>
        </div>
      </div>
    </div>

    <section class="surface-card strategy-card">
      <div class="surface-body strategy-body">
        <div class="strategy-main">
          <div class="feature-icon"><el-icon><Promotion /></el-icon></div>
          <div class="feature-text">
            <div class="feature-title-row">
              <span class="feature-title">自动提交策略</span>
              <el-tag
                v-if="settings"
                :type="settings.auto_submit ? 'success' : 'info'"
                effect="plain"
                size="small"
                round
              >
                {{ settings.auto_submit ? '已开启' : '未开启' }}
              </el-tag>
            </div>
            <div class="feature-desc">
              开启后，AI 完成作业并生成报告后将直接提交，无需人工审核；关闭时会在「待审核」状态停下，由你确认后再提交。
            </div>
          </div>
          <div class="strategy-control">
            <div class="strategy-control-text">
              <span class="strategy-control-label">{{ settings?.auto_submit ? '自动提交' : '人工审核' }}</span>
              <span class="strategy-control-sub">{{ savingAutoSubmit ? '正在保存…' : '切换后立即生效' }}</span>
            </div>
            <el-switch
              v-if="settings"
              v-model="settings.auto_submit"
              :loading="savingAutoSubmit"
              :disabled="savingAutoSubmit"
              size="large"
              @change="onToggle"
            />
          </div>
        </div>
        <div class="strategy-tips">
          <div class="tip-item" :class="{ active: !settings?.auto_submit }">
            <el-icon><CircleCheck /></el-icon>
            <span>人工审核：AI 完成 → 待审核 → 通过后提交</span>
          </div>
          <div class="tip-item" :class="{ active: settings?.auto_submit, warning: settings?.auto_submit }">
            <el-icon><Warning /></el-icon>
            <span>自动提交：AI 完成 → 直接提交，跳过人工审核</span>
          </div>
        </div>
      </div>
    </section>

    <div class="settings-columns" :class="{ 'is-production': isProduction }">
      <section v-if="!isProduction" class="surface-card">
        <div class="surface-head settings-card-head">
          <div class="head-left">
            <span class="card-icon"><el-icon><MagicStick /></el-icon></span>
            <div>
              <div class="surface-title">AI 服务接入</div>
              <div class="surface-sub">当前用于 AI 做题、报告与文件生成的模型服务</div>
            </div>
          </div>
          <el-tag size="small" type="info" effect="plain">只读配置</el-tag>
        </div>
        <div class="surface-body">
          <div class="model-banner">
            <div class="model-icon"><el-icon><MagicStick /></el-icon></div>
            <div class="model-info">
              <div class="model-name">{{ aiModelLabel }}</div>
              <div class="model-provider">{{ aiServiceLabel }} · {{ aiProtocolLabel }}</div>
            </div>
            <span class="status-badge" :class="{ ok: aiReady }">
              {{ aiReady ? '已接入' : (settings?.ai_model ? '密钥未配置' : '未配置') }}
            </span>
          </div>
          <div class="info-list">
            <div class="info-row">
              <span class="info-key">AI 服务商</span>
              <span class="info-val">{{ aiServiceLabel }}</span>
            </div>
            <div class="info-row">
              <span class="info-key">模型名称</span>
              <span class="info-val">{{ aiModelSummary }}</span>
            </div>
            <div class="info-row">
              <span class="info-key">接入协议</span>
              <span class="info-val">{{ aiProtocolLabel }}</span>
            </div>
            <div class="info-row">
              <span class="info-key">接口地址</span>
              <span class="info-val">{{ aiEndpointLabel }}</span>
            </div>
            <div class="info-row">
              <span class="info-key">API 密钥</span>
              <span class="info-val" :class="{ 'ai-ready-text': aiReady && settings?.ai_provider !== 'mock' }">{{ aiKeyLabel }}</span>
            </div>
            <div class="info-row info-row-note">
              <span class="info-key">配置说明</span>
              <span class="info-val">
                此处读取后端实际生效的 AI 服务配置；密钥只显示是否已配置，不会在页面或接口中回显明文。修改 backend/.env 中的 AI_PROVIDER、AI_MODEL、AI_BASE_URL、AI_API_KEY 后重启后端生效。作答风格与答案详细度请前往「模拟个人」设置。
              </span>
            </div>
          </div>
        </div>
      </section>

      <section class="surface-card about-card">
        <div class="surface-head settings-card-head">
          <div class="head-left">
            <span class="card-icon"><el-icon><Monitor /></el-icon></span>
            <div>
              <div class="surface-title">关于应用</div>
              <div class="surface-sub">品牌信息与当前版本</div>
            </div>
          </div>
        </div>
        <div class="surface-body">
          <div class="about-showcase">
            <span class="about-aurora about-aurora-teal" aria-hidden="true"></span>
            <span class="about-aurora about-aurora-indigo" aria-hidden="true"></span>
            <span class="about-dots" aria-hidden="true"></span>

            <div class="about-main">
              <div class="about-mark">
                <img
                  v-if="brandingStore.info.favicon"
                  :src="brandingStore.info.favicon"
                  class="about-logo"
                  :alt="brandingStore.info.name || 'AUTOXXT'"
                />
                <span v-else class="about-mark-fallback">
                  {{ (brandingStore.info.name || 'A').slice(0, 1) }}
                </span>
              </div>
              <div class="about-info">
                <div class="about-heading">
                  <span class="about-name">{{ brandingStore.info.name || 'AUTOXXT' }}</span>
                  <span class="about-badge">
                    {{ brandingStore.info.subtitle || 'AI 作业工作台' }}
                  </span>
                </div>
                <p class="about-desc">
                  {{ brandingStore.info.description || '学习通作业 AI 自动代做与报告系统' }}
                </p>
                <div class="about-meta">
                  <a
                    class="about-link"
                    :href="GITHUB_URL"
                    target="_blank"
                    rel="noopener noreferrer"
                    :title="GITHUB_URL"
                  >
                    <el-icon><Link /></el-icon>
                    <span class="about-link-text">{{ GITHUB_URL }}</span>
                    <el-icon class="about-link-arrow"><TopRight /></el-icon>
                  </a>
                  <button
                    type="button"
                    class="license-chip license-chip-button"
                    title="点击查看开源许可协议详情"
                    aria-haspopup="dialog"
                    aria-label="查看开源基础版 AGPL-3.0-or-later 许可详情"
                    @click="licenseDialogVisible = true"
                  >
                    <el-icon class="license-chip-icon"><Document /></el-icon>
                    <span class="license-chip-label">开源基础版</span>
                    <span class="license-chip-sep" aria-hidden="true"></span>
                    <strong>AGPL-3.0-or-later</strong>
                    <el-icon class="license-chip-arrow"><ArrowRight /></el-icon>
                  </button>
                </div>
              </div>
            </div>

            <div class="about-versions">
              <div class="versions-head">
                <span class="versions-eyebrow">RELEASE</span>
                <span class="versions-title">版本信息</span>
              </div>
              <div class="version-list">
                <div class="version-row">
                  <span class="version-icon version-icon-fe">
                    <el-icon><Monitor /></el-icon>
                  </span>
                  <div class="version-copy">
                    <span class="version-label">前端版本</span>
                    <span class="version-hint">Web 界面</span>
                  </div>
                  <strong class="version-value">
                    v{{ brandingStore.info.version || '—' }}
                  </strong>
                </div>
                <div class="version-row">
                  <span class="version-icon version-icon-be">
                    <el-icon><Cpu /></el-icon>
                  </span>
                  <div class="version-copy">
                    <span class="version-label">后端版本</span>
                    <span class="version-hint">API 服务</span>
                  </div>
                  <strong class="version-value">
                    v{{ settings?.version || '—' }}
                  </strong>
                </div>
              </div>
            </div>
            <div class="about-legal">
              <div class="about-legal-copy">
                <span class="about-legal-title">用户协议与数据存储条款</span>
                <span class="about-legal-sub">了解服务规则与开发阶段题目数据结构存档说明</span>
              </div>
              <div class="about-legal-actions">
                <button type="button" class="about-legal-link" @click="openLegal('agreement')">
                  <el-icon><Document /></el-icon>
                  <span>用户协议</span>
                </button>
                <button type="button" class="about-legal-link" @click="openLegal('storage')">
                  <el-icon><Document /></el-icon>
                  <span>数据存储条款</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section v-if="!isProduction" class="surface-card storage-card settings-card-wide">
        <div class="surface-head settings-card-head">
          <div class="head-left">
            <span class="card-icon"><el-icon><Coin /></el-icon></span>
            <div>
              <div class="surface-title">数据存储</div>
              <div class="surface-sub">数据库、Redis 缓存与当前账号的业务记录</div>
            </div>
          </div>
          <el-tag
            v-if="storage"
            size="small"
            :type="storageHealthy ? 'success' : 'danger'"
            effect="plain"
            round
          >
            {{ storageHealthy ? '连接正常' : '连接异常' }}
          </el-tag>
        </div>
        <div class="surface-body">
          <template v-if="storage">
            <div class="storage-overview">
              <div class="storage-block">
                <div class="storage-block-title">
                  <el-icon><Coin /></el-icon>
                  <span>数据库</span>
                  <el-tag size="small" type="info" effect="plain">{{ storage.database?.backend || '—' }}</el-tag>
                </div>
                <div class="storage-value mono">{{ storage.database?.url || '—' }}</div>
                <div class="storage-caption">
                  {{ backendLabel }} · {{ storageHealthy ? '连接正常' : '连接异常，请检查数据库配置' }}
                </div>
              </div>
              <div class="storage-block">
                <div class="storage-block-title">
                  <el-icon><Connection /></el-icon>
                  <span>Redis 缓存</span>
                  <el-tag size="small" :type="redisState.type" effect="plain">{{ redisState.text }}</el-tag>
                </div>
                <div class="storage-value mono">{{ storage.redis?.url || '未配置' }}</div>
                <div class="storage-caption">{{ redisState.desc }}</div>
              </div>
            </div>

            <div class="collections-section">
              <div class="section-label">业务记录</div>
              <div class="collection-grid">
                <div v-for="item in collectionItems" :key="item.key" class="collection-item">
                  <span>{{ item.label }}</span>
                  <strong>{{ item.count ?? 0 }}</strong>
                </div>
              </div>
            </div>

            <div class="settings-note">
              本地默认 SQLite；线上通过 backend/.env 的 DATABASE_URL 切换 MySQL / PostgreSQL；配置 REDIS_URL 后可启用 Redis 缓存，Redis 不可用时自动回退到数据库。
            </div>
          </template>
          <div v-else class="storage-loading">正在读取存储状态…</div>
        </div>
      </section>
    </div>

    <el-dialog
      v-model="licenseDialogVisible"
      width="760px"
      align-center
      class="license-dialog"
      destroy-on-close
    >
      <template #header>
        <div class="license-dialog-head">
          <div class="license-dialog-eyebrow">开源许可协议</div>
          <div class="license-dialog-title">GNU Affero General Public License</div>
          <div class="license-dialog-sub">版本 3 · AGPL-3.0-or-later · 适用于开源基础版</div>
        </div>
      </template>
      <div class="license-dialog-body">
        <p class="license-dialog-note">
          开源基础版以 GNU Affero General Public License v3.0 or later（AGPL-3.0-or-later）授权。
          你可以自由使用、修改和分发本软件，但需遵守协议条款；完整许可文本如下：
        </p>
        <pre class="license-text">{{ AGPL_LICENSE_TEXT }}</pre>
      </div>
      <template #footer>
        <div class="license-dialog-footer">
          <a
            class="license-official-link"
            :href="AGPL_URL"
            target="_blank"
            rel="noopener noreferrer"
          >
            GNU 官方许可页面 ↗
          </a>
          <el-button type="primary" @click="licenseDialogVisible = false">我已了解</el-button>
        </div>
      </template>
    </el-dialog>
    <LegalDialog v-model="legalDialogVisible" :initial-tab="legalDialogTab" />
  </div>
</template>

<style scoped>
.settings-page {
  gap: 18px;
}
.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}
.summary-card {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
  padding: 16px 16px 15px;
  border-radius: var(--app-card-radius);
  border: 1px solid var(--app-border);
  background: var(--el-bg-color);
  box-shadow: var(--app-card-shadow);
  transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
}
.summary-card:hover {
  transform: translateY(-1px);
  border-color: var(--el-color-primary-light-7);
  box-shadow: 0 8px 22px rgba(99, 102, 241, 0.1);
}
.summary-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  flex-shrink: 0;
  border-radius: 11px;
  font-size: 19px;
  color: #fff;
}
.tone-indigo {
  background: linear-gradient(135deg, #6366f1, #818cf8);
  box-shadow: 0 7px 16px rgba(99, 102, 241, 0.24);
}
.tone-violet {
  background: linear-gradient(135deg, #8b5cf6, #c084fc);
  box-shadow: 0 7px 16px rgba(139, 92, 246, 0.24);
}
.tone-teal {
  background: linear-gradient(135deg, #14b8a6, #2dd4bf);
  box-shadow: 0 7px 16px rgba(20, 184, 166, 0.22);
}
.tone-amber {
  background: linear-gradient(135deg, #f59e0b, #fbbf24);
  box-shadow: 0 7px 16px rgba(245, 158, 11, 0.22);
}
.summary-content {
  min-width: 0;
  flex: 1;
}
.summary-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}
.summary-value {
  margin-top: 4px;
  font-size: 20px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--el-text-color-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.summary-value-model {
  font-size: 16px;
}
.summary-sub {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 4px;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.inline-dot {
  width: 6px;
  height: 6px;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--el-color-danger);
}
.inline-dot.ok {
  background: var(--el-color-success);
}
.strategy-card {
  overflow: hidden;
}
.strategy-body {
  padding: 18px 20px 0;
}
.strategy-main {
  display: flex;
  align-items: center;
  gap: 14px;
  padding-bottom: 16px;
}
.feature-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  flex-shrink: 0;
  border-radius: 13px;
  color: #fff;
  font-size: 22px;
  background: linear-gradient(135deg, #6366f1, #8b5cf6);
  box-shadow: 0 8px 18px rgba(99, 102, 241, 0.26);
}
.feature-text {
  flex: 1;
  min-width: 0;
}
.feature-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.feature-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.feature-desc {
  max-width: 780px;
  margin-top: 4px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}
.strategy-control {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
  padding: 8px 12px;
  border-radius: 12px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
}
.strategy-control-text {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
}
.strategy-control-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.strategy-control-sub {
  font-size: 11px;
  color: var(--el-text-color-secondary);
}
.strategy-tips {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0;
  margin: 0 -20px;
  border-top: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
}
.tip-item {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 10px 20px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
  border-right: 1px solid var(--el-border-color-lighter);
  transition: background-color 0.18s ease, color 0.18s ease;
}
.tip-item:last-child {
  border-right: none;
}
.tip-item.active {
  color: var(--el-text-color-primary);
  background: var(--el-bg-color);
  font-weight: 600;
}
.tip-item.warning {
  color: var(--el-color-warning);
}
.tip-item .el-icon {
  flex-shrink: 0;
  font-size: 14px;
}
.settings-columns {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  align-items: stretch;
}
.settings-columns > .surface-card {
  display: flex;
  flex-direction: column;
}
.settings-columns > .surface-card > .surface-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.about-card .surface-body {
  padding: 14px 16px 16px;
}
.settings-card-wide {
  grid-column: 1 / -1;
}
.settings-card-head {
  align-items: center;
}
.head-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.card-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  border-radius: 10px;
  color: var(--brand-primary);
  background: var(--el-color-primary-light-9);
  font-size: 17px;
}
.model-banner {
  position: relative;
  overflow: hidden;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 13px 14px;
  border-radius: 12px;
  border: 1px solid rgba(99, 102, 241, 0.18);
  background-color: var(--el-fill-color-lighter);
  background-image: linear-gradient(135deg, rgba(99, 102, 241, 0.1), rgba(139, 92, 246, 0.04) 55%, transparent);
}
.model-banner::after {
  content: '';
  position: absolute;
  right: -36px;
  top: -54px;
  width: 180px;
  height: 180px;
  border-radius: 50%;
  pointer-events: none;
  background: radial-gradient(circle, rgba(129, 140, 248, 0.22), transparent 66%);
}
.model-banner > * {
  position: relative;
  z-index: 1;
}
.model-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  flex-shrink: 0;
  border-radius: 11px;
  color: #fff;
  font-size: 19px;
  background: linear-gradient(135deg, #8b5cf6, #6366f1);
  box-shadow: 0 6px 14px rgba(139, 92, 246, 0.24);
}
.model-info {
  min-width: 0;
  flex: 1;
}
.model-name {
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  color: var(--el-text-color-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.model-provider {
  margin-top: 2px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.status-badge {
  flex-shrink: 0;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-dark);
}
.status-badge.ok {
  color: var(--el-color-success);
  background: var(--el-color-success-light-9);
}
.info-list {
  margin-top: 14px;
  border-radius: 12px;
  border: 1px solid var(--el-border-color-lighter);
  overflow: hidden;
}
.info-row {
  display: flex;
  align-items: flex-start;
  gap: 16px;
  padding: 11px 14px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  font-size: 12.5px;
  line-height: 1.65;
}
.info-row:last-child {
  border-bottom: none;
}
.info-key {
  width: 82px;
  flex-shrink: 0;
  color: var(--el-text-color-secondary);
}
.info-val {
  flex: 1;
  min-width: 0;
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
}
.info-val.ai-ready-text {
  color: var(--el-color-success);
  font-weight: 600;
}
.info-row-note {
  background: var(--el-fill-color-lighter);
}
.about-showcase {
  --about-text: #0f172a;
  --about-muted: #64748b;
  --about-accent: #0f766e;
  --about-soft: rgba(15, 118, 110, 0.08);
  --about-line: rgba(15, 23, 42, 0.08);
  --about-action-bg: rgba(255, 255, 255, 0.7);
  --about-action-border: rgba(15, 23, 42, 0.1);
  --about-action-hover-bg: #ffffff;
  --about-version-bg: rgba(255, 255, 255, 0.56);
  --about-version-icon-fe-bg: rgba(15, 118, 110, 0.1);
  --about-version-icon-fe-text: #0f766e;
  --about-version-icon-be-bg: rgba(79, 70, 229, 0.1);
  --about-version-icon-be-text: #4f46e5;
  position: relative;
  isolation: isolate;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  flex: 1;
  gap: 18px;
  min-height: 132px;
  padding: 22px 24px;
  border-radius: 16px;
  border: 1px solid rgba(15, 118, 110, 0.13);
  background:
    radial-gradient(circle at 8% 0%, rgba(20, 184, 166, 0.11), transparent 38%),
    linear-gradient(135deg, #f8fbff 0%, #f4f8ff 50%, #f7f5ff 100%);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.85), 0 10px 28px rgba(15, 23, 42, 0.05);
}
.about-legal {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding-top: 14px;
  border-top: 1px solid var(--about-line);
}
.about-legal-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.about-legal-title {
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--about-text);
}
.about-legal-sub {
  font-size: 11px;
  line-height: 1.5;
  color: var(--about-muted);
}
.about-legal-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.about-legal-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 10px;
  border: 1px solid var(--about-action-border);
  border-radius: 8px;
  background: var(--about-action-bg);
  color: var(--about-muted);
  font-family: inherit;
  font-size: 11.5px;
  line-height: 1;
  cursor: pointer;
  transition: color 0.15s, border-color 0.15s, background 0.15s;
}
.about-legal-link .el-icon {
  font-size: 13px;
  color: var(--about-accent);
}
.about-legal-link:hover,
.about-legal-link:focus-visible {
  outline: none;
  color: var(--about-accent);
  border-color: rgba(15, 118, 110, 0.35);
  background: var(--about-action-hover-bg);
}
.about-aurora {
  position: absolute;
  z-index: -1;
  border-radius: 50%;
  pointer-events: none;
}
.about-aurora-teal {
  top: -190px;
  right: 16%;
  width: 320px;
  height: 320px;
  background: radial-gradient(circle, rgba(45, 212, 191, 0.15), transparent 68%);
}
.about-aurora-indigo {
  right: -90px;
  bottom: -170px;
  width: 280px;
  height: 280px;
  background: radial-gradient(circle, rgba(129, 140, 248, 0.18), transparent 68%);
}
.about-dots {
  position: absolute;
  z-index: -1;
  inset: 0;
  background-image: radial-gradient(rgba(15, 23, 42, 0.08) 1px, transparent 1px);
  background-size: 16px 16px;
  opacity: 0.42;
  pointer-events: none;
  -webkit-mask-image: linear-gradient(90deg, transparent 0%, #000 55%, transparent 100%);
  mask-image: linear-gradient(90deg, transparent 0%, #000 55%, transparent 100%);
}
.about-main {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 18px;
  flex: 1;
  min-width: 0;
}
.about-mark {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 66px;
  height: 66px;
  flex: 0 0 66px;
  border-radius: 19px;
  background: linear-gradient(145deg, #ffffff, #ecfdf5);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.8), 0 12px 26px rgba(13, 148, 136, 0.15),
    0 0 0 6px rgba(20, 184, 166, 0.06);
}
.about-logo {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  object-fit: contain;
}
.about-mark-fallback {
  font-size: 26px;
  font-weight: 800;
  color: var(--about-accent);
}
.about-info {
  flex: 1;
  min-width: 0;
}
.about-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.about-name {
  font-size: 24px;
  font-weight: 800;
  line-height: 1.1;
  letter-spacing: -0.025em;
  color: var(--about-text);
}
.about-badge {
  display: inline-flex;
  align-items: center;
  padding: 4px 9px;
  border-radius: 999px;
  background: var(--about-soft);
  color: var(--about-accent);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.2;
  letter-spacing: 0.01em;
  white-space: nowrap;
}
.about-desc {
  margin: 8px 0 0;
  max-width: 560px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--about-muted);
}
.about-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
}
.about-link,
.license-chip {
  box-sizing: border-box;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  height: 30px;
  padding: 0 10px;
  border-radius: 9px;
  border: 1px solid var(--about-action-border);
  background: var(--about-action-bg);
  color: var(--about-muted);
  font-family: inherit;
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1;
  text-decoration: none;
  white-space: nowrap;
  transition: border-color var(--app-transition), background-color var(--app-transition),
    color var(--app-transition);
}
.about-link {
  height: auto;
  min-height: 30px;
  padding-top: 5px;
  padding-bottom: 5px;
  line-height: 1.35;
  white-space: normal;
}
.about-link:hover,
.about-link:focus-visible {
  outline: none;
  border-color: rgba(15, 118, 110, 0.35);
  background: var(--about-action-hover-bg);
  color: var(--about-accent);
}
.about-link:focus-visible,
.license-chip-button:focus-visible {
  box-shadow: 0 0 0 2px rgba(45, 212, 191, 0.22);
}
.about-link .el-icon {
  flex-shrink: 0;
  font-size: 13px;
  color: var(--about-accent);
}
.about-link-text {
  min-width: 0;
  overflow: visible;
  text-overflow: clip;
  overflow-wrap: anywhere;
  word-break: break-word;
}
.about-link-arrow {
  font-size: 11px !important;
  opacity: 0.65;
}
.license-chip {
  appearance: none;
  cursor: pointer;
}
.license-chip-icon {
  flex-shrink: 0;
  font-size: 13px;
  color: var(--about-accent);
}
.license-chip-label {
  color: var(--about-muted);
}
.license-chip-sep {
  width: 1px;
  height: 11px;
  margin: 0 1px;
  background: var(--about-line);
}
.license-chip strong {
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.01em;
  color: var(--about-text);
  transition: color var(--app-transition);
}
.license-chip-button:hover,
.license-chip-button:focus-visible {
  outline: none;
  border-color: rgba(15, 118, 110, 0.35);
  background: var(--about-action-hover-bg);
}
.license-chip-button:hover strong,
.license-chip-button:focus-visible strong {
  color: var(--about-accent);
}
.license-chip-arrow {
  margin-left: 1px;
  font-size: 11px;
  color: var(--about-accent);
  opacity: 0.85;
  transition: transform var(--app-transition);
}
.license-chip-button:hover .license-chip-arrow {
  transform: translateX(2px);
}
.about-versions {
  position: relative;
  z-index: 1;
  flex: none;
  width: 100%;
  min-width: 0;
  padding-top: 16px;
  border-top: 1px solid var(--about-line);
}
.versions-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.versions-eyebrow {
  font-size: 9.5px;
  font-weight: 700;
  letter-spacing: 0.14em;
  color: var(--about-accent);
}
.versions-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--about-muted);
}
.version-list {
  display: flex;
  flex-direction: row;
  gap: 8px;
}
.version-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1;
  min-width: 0;
  min-height: 46px;
  padding: 7px 9px;
  border-radius: 11px;
  border: 1px solid var(--about-line);
  background: var(--about-version-bg);
}
.version-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  flex: 0 0 30px;
  border-radius: 9px;
  font-size: 15px;
}
.version-icon-fe {
  color: var(--about-version-icon-fe-text);
  background: var(--about-version-icon-fe-bg);
}
.version-icon-be {
  color: var(--about-version-icon-be-text);
  background: var(--about-version-icon-be-bg);
}
.version-copy {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.version-label {
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--about-text);
  white-space: nowrap;
}
.version-hint {
  font-size: 10px;
  line-height: 1.2;
  color: var(--about-muted);
  opacity: 0.78;
  white-space: nowrap;
}
.version-value {
  flex-shrink: 0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11.5px;
  font-weight: 700;
  letter-spacing: -0.01em;
  color: var(--about-text);
  white-space: nowrap;
}
.license-dialog-head {
  min-width: 0;
  padding-right: 24px;
}
.license-dialog-eyebrow {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: var(--brand-primary);
}
.license-dialog-title {
  margin-top: 4px;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.4;
  color: var(--el-text-color-primary);
}
.license-dialog-sub {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.license-dialog-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.license-dialog-note {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}
.license-text {
  margin: 0;
  padding: 14px 16px;
  max-height: 55vh;
  overflow: auto;
  border-radius: 12px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
  color: var(--el-text-color-regular);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11.5px;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  overscroll-behavior: contain;
}
.license-dialog-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
}
.license-official-link {
  font-size: 12px;
  color: var(--brand-primary);
  text-decoration: none;
}
.license-official-link:hover {
  text-decoration: underline;
}
.storage-overview {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.storage-block {
  min-width: 0;
  padding: 13px 14px;
  border-radius: 12px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
}
.storage-block-title {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.storage-block-title .el-icon {
  color: var(--el-text-color-secondary);
}
.storage-value {
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
  font-size: 12px;
  line-height: 1.55;
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
}
.storage-caption {
  margin-top: 8px;
  font-size: 11.5px;
  line-height: 1.55;
  color: var(--el-text-color-secondary);
}
.collections-section {
  margin-top: 16px;
}
.section-label {
  margin-bottom: 9px;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}
.collection-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: 9px;
}
.collection-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 9px 11px;
  border-radius: 10px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
.collection-item strong {
  font-size: 14px;
  font-weight: 700;
  color: var(--el-text-color-primary);
  font-variant-numeric: tabular-nums;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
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
.storage-loading {
  padding: 26px 0;
  text-align: center;
  font-size: 12.5px;
  color: var(--el-text-color-secondary);
}
:global(html.dark) .model-banner {
  background-color: var(--el-bg-color);
  background-image: linear-gradient(120deg, rgba(99, 102, 241, 0.22), rgba(139, 92, 246, 0.1) 50%, rgba(20, 184, 166, 0.04));
  border-color: rgba(129, 140, 248, 0.28);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.05), 0 8px 22px rgba(0, 0, 0, 0.18);
}
:global(html.dark) .model-banner::after {
  background: radial-gradient(circle, rgba(129, 140, 248, 0.28), transparent 68%);
}
.summary-grid.is-production {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.settings-columns.is-production {
  grid-template-columns: 1fr;
}
.settings-columns.is-production .about-showcase {
  flex-direction: row;
  align-items: center;
  gap: 24px;
}
.settings-columns.is-production .about-versions {
  flex: 0 1 306px;
  width: 306px;
  padding-top: 0;
  padding-left: 22px;
  border-top: none;
  border-left: 1px solid var(--about-line);
}
.settings-columns.is-production .version-list {
  flex-direction: column;
}
.settings-columns.is-production .version-row {
  flex: none;
}
@media (max-width: 1100px) {
  .summary-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 900px) {
  .settings-columns {
    grid-template-columns: 1fr;
  }
  .settings-card-wide {
    grid-column: auto;
  }
  .strategy-main {
    flex-wrap: wrap;
  }
  .strategy-control {
    margin-left: 60px;
  }
  .strategy-tips {
    grid-template-columns: 1fr;
  }
  .tip-item {
    border-right: none;
    border-bottom: 1px solid var(--el-border-color-lighter);
  }
  .tip-item:last-child {
    border-bottom: none;
  }
  .storage-overview {
    grid-template-columns: 1fr;
  }
  .settings-columns.is-production .about-showcase {
    flex-direction: column;
    align-items: stretch;
    gap: 18px;
  }
  .settings-columns.is-production .about-versions {
    flex: none;
    width: 100%;
    padding-top: 16px;
    padding-left: 0;
    border-top: 1px solid var(--about-line);
    border-left: none;
  }
  .settings-columns.is-production .version-list {
    flex-direction: row;
  }
  .settings-columns.is-production .version-row {
    flex: 1;
  }
}
@media (max-width: 560px) {
  .about-showcase {
    padding: 16px;
    gap: 16px;
  }
  .about-main {
    align-items: flex-start;
    gap: 12px;
  }
  .about-mark {
    width: 52px;
    height: 52px;
    flex-basis: 52px;
    border-radius: 15px;
  }
  .about-logo {
    width: 36px;
    height: 36px;
    border-radius: 10px;
  }
  .about-name {
    font-size: 21px;
  }
  .about-meta {
    gap: 6px;
    margin-top: 12px;
  }
  .license-chip {
    height: 28px;
    padding: 0 8px;
    font-size: 11px;
  }
  .about-link {
    height: auto;
    min-height: 28px;
    padding: 4px 8px;
    font-size: 11px;
  }
  .license-chip strong {
    font-size: 11px;
  }
  .version-list,
  .settings-columns.is-production .version-list {
    flex-direction: column;
  }
  .version-row,
  .settings-columns.is-production .version-row {
    flex: none;
  }
  .summary-grid {
    grid-template-columns: 1fr;
  }
  .strategy-control {
    margin-left: 0;
    width: 100%;
    justify-content: space-between;
  }
  .info-row {
    flex-direction: column;
    gap: 3px;
  }
  .info-key {
    width: auto;
  }
}
</style>
