<script setup>
import { reactive, ref, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { createQr, pollQr, passwordLogin, restoreLogin } from '@/api/auth'
import { useUserStore } from '@/store/modules/user'
import { useBrandingStore } from '@/store/modules/branding'
import { getErrorMessage } from '@/utils/error'
import LegalDialog from '@/components/LegalDialog.vue'
import { LEGAL_VERSION } from '@/content/legal'

const router = useRouter()
const userStore = useUserStore()
const brandingStore = useBrandingStore()

const activeTab = ref(userStore.history.length ? 'accounts' : 'qr')

// ---- 用户协议与数据存储条款确认 ----
const LEGAL_ACCEPTANCE_KEY = 'xxt_legal_acceptance'
const agreementAccepted = ref(false)
const legalDialogVisible = ref(false)
const legalDialogTab = ref('agreement')

try {
  const saved = JSON.parse(localStorage.getItem(LEGAL_ACCEPTANCE_KEY) || 'null')
  if (saved?.version === LEGAL_VERSION && saved?.accepted) agreementAccepted.value = true
} catch (e) {
  /* 本地记录损坏时重新确认 */
}

function openLegal(tab = 'agreement') {
  legalDialogTab.value = tab === 'storage' ? 'storage' : 'agreement'
  legalDialogVisible.value = true
}

function ensureAgreement() {
  if (agreementAccepted.value) return true
  ElMessage.warning('请先阅读并同意《用户协议》和《数据存储条款》')
  openLegal('agreement')
  return false
}

function persistAgreement() {
  try {
    localStorage.setItem(
      LEGAL_ACCEPTANCE_KEY,
      JSON.stringify({ version: LEGAL_VERSION, accepted: true, accepted_at: new Date().toISOString() })
    )
  } catch (e) {
    /* 本地存储不可用时本次会话内仍保持已同意状态 */
  }
}

function onAgreementChange(value) {
  if (value) {
    persistAgreement()
    if (activeTab.value === 'qr' && !qrImage.value) initQr()
    else if (activeTab.value === 'qr' && qrSession.value && !qrExpired.value) startPolling()
    return
  }
  stopPolling()
}

function onLegalAccept() {
  agreementAccepted.value = true
  onAgreementChange(true)
}

// ---- 二维码登录 ----
const qrImage = ref('')
const qrSession = ref('')
const qrTip = ref('请使用学习通 App 扫码登录')
const qrExpired = ref(false)
let pollTimer = null
let expireTimer = null

const switchingToken = ref('')

async function finishLogin(res, fallbackNickname = '') {
  if (!ensureAgreement()) return
  clearTimers()
  userStore.setToken(res.token)
  userStore.profile = {
    uid: res.uid || '',
    nickname: res.nickname || fallbackNickname || '学习通用户',
    school: res.school || '',
    avatar: res.avatar || '',
    token: res.token
  }
  userStore.rememberCurrentAccount()
  if (!res.school && !res.avatar) {
    // 扫码登录只返回 UID/昵称，资料与头像后台补齐，不阻塞进入工作台
    userStore.fetchProfile()
      .then(() => userStore.rememberCurrentAccount())
      .catch(() => {})
  } else {
    // 头像异步加载，不阻塞进入工作台
    userStore.loadAvatar()
  }
  ElMessage.success(`欢迎，${userStore.profile?.nickname || fallbackNickname || ''}`)
  router.push('/overview')
}

async function initQr() {
  if (!agreementAccepted.value) return
  clearTimers()
  qrExpired.value = false
  qrTip.value = '正在获取二维码…'
  try {
    const data = await createQr()
    qrImage.value = data.qr_image
    qrSession.value = data.session_id
    qrTip.value = '请使用学习通 App 扫码登录'
    startPolling()
    const expire = (data.expire_seconds || 120) * 1000
    expireTimer = setTimeout(() => {
      qrExpired.value = true
      qrTip.value = '二维码已过期，点击刷新'
      stopPolling()
    }, expire)
  } catch (e) {
    qrTip.value = getErrorMessage(e, '获取二维码失败，请重试')
  }
}

function startPolling() {
  stopPolling()
  pollTimer = setInterval(async () => {
    if (!qrSession.value || qrExpired.value) return
    try {
      const res = await pollQr(qrSession.value)
      if (res.status === 'confirmed') {
        stopPolling()
        qrTip.value = '登录成功'
        await finishLogin(res)
      } else if (res.status === 'scanned') {
        qrTip.value = `已扫码，请在手机上确认（${res.nickname || ''}）`
      }
    } catch (e) {
      /* 轮询错误忽略 */
    }
  }, 2000)
}

function stopPolling() {
  if (pollTimer) clearInterval(pollTimer)
  pollTimer = null
}

function clearTimers() {
  stopPolling()
  if (expireTimer) clearTimeout(expireTimer)
  expireTimer = null
}

function onTabChange(name) {
  if (name === 'qr') {
    if (!agreementAccepted.value) return
    if (!qrImage.value) initQr()
    else if (!qrExpired.value && qrSession.value) startPolling()
  } else {
    stopPolling()
  }
}

// ---- 密码登录 ----
const pwdForm = reactive({ username: '', password: '' })
const pwdLoading = ref(false)

async function onPasswordLogin() {
  if (!ensureAgreement()) return
  if (!pwdForm.username || !pwdForm.password) {
    ElMessage.warning('请输入账号和密码')
    return
  }
  pwdLoading.value = true
  try {
    const res = await passwordLogin(pwdForm.username, pwdForm.password)
    await finishLogin(res)
  } catch (e) {
    /* 错误已统一处理 */
  } finally {
    pwdLoading.value = false
  }
}

// ---- 历史登录账号：同一浏览器快捷登录/账号切换 ----
async function onHistoryLogin(account) {
  if (!ensureAgreement()) return
  if (!account?.token || switchingToken.value) return
  switchingToken.value = account.token
  try {
    const res = await restoreLogin(account.token)
    const token = res.token || account.token
    userStore.setToken(token)
    // restoreLogin 已校验并返回最新资料，直接使用，不再重复请求 profile
    userStore.profile = {
      uid: res.uid || account.uid,
      nickname: res.nickname || account.nickname || '学习通用户',
      school: res.school || account.school || '',
      avatar: res.avatar || account.avatar || '',
      token
    }
    userStore.rememberCurrentAccount()
    // 头像异步加载，不阻塞页面跳转
    userStore.loadAvatar()
    ElMessage.success(`欢迎回来，${userStore.profile?.nickname || account.nickname || ''}`)
    clearTimers()
    router.push('/overview')
  } catch (e) {
    const status = Number(e?.normalized?.status || e?.response?.status || 0)
    if ([401, 403, 404].includes(status)) {
      userStore.removeHistoryAccount(account.token)
      ElMessage.warning('该账号登录凭证已过期，请重新扫码或使用密码登录')
    } else if (!e?.normalized?.message) {
      ElMessage.error('快捷登录失败，请稍后重试')
    }
  } finally {
    switchingToken.value = ''
  }
}

function onRemoveHistory(account) {
  userStore.removeHistoryAccount(account.token)
  ElMessage.success(`已从本浏览器移除「${account.nickname || '学习通账号'}」`)
}

if (activeTab.value === 'qr') initQr()
onUnmounted(clearTimers)
</script>

<template>
  <div class="login-bg">
    <section class="login-brand-panel">
      <div class="brand-top">
        <div class="brand-mark">
          <img :src="brandingStore.info.favicon" :alt="brandingStore.info.name" />
        </div>
        <span>{{ brandingStore.info.name }}</span>
      </div>

      <div class="brand-copy">
        <div class="brand-eyebrow">{{ brandingStore.info.subtitle || 'AI 作业工作台' }}</div>
        <h1>把重复的作业，<br />交给 AI 认真完成。</h1>
        <p>
          连接学习通，自动同步作业与通知，生成作答、思考过程与可提交文件，提交前由你审核确认。
        </p>
      </div>

      <div class="brand-features">
        <div class="brand-feature">
          <span class="feature-icon"><el-icon><List /></el-icon></span>
          <div>
            <strong>自动同步作业</strong>
            <span>实时整理课程待办与截止时间</span>
          </div>
        </div>
        <div class="brand-feature">
          <span class="feature-icon"><el-icon><MagicStick /></el-icon></span>
          <div>
            <strong>实时思考与作答</strong>
            <span>逐题展示思考过程，支持文件题自动生成提交文件</span>
          </div>
        </div>
        <div class="brand-feature">
          <span class="feature-icon"><el-icon><CircleCheck /></el-icon></span>
          <div>
            <strong>提交前由你审核</strong>
            <span>默认人工审核，通过后才提交到学习通</span>
          </div>
        </div>
      </div>

      <div class="brand-foot">v{{ brandingStore.info.version }} · 本地 {{ brandingStore.info.subtitle || 'AI 作业工作台' }}</div>
    </section>

    <section class="login-form-panel">
      <div class="login-card">
        <div class="login-card-head">
          <h2>欢迎回来</h2>
          <p>使用学习通扫码登录、密码登录，或直接切换已登录账号</p>
        </div>

        <el-tabs v-model="activeTab" stretch @tab-change="onTabChange">
          <el-tab-pane label="扫码登录" name="qr">
            <div class="qr-wrap">
              <template v-if="agreementAccepted">
                <div v-if="qrImage" class="qr-box" :class="{ expired: qrExpired }">
                  <img :src="qrImage" alt="二维码" />
                  <div v-if="qrExpired" class="qr-mask" @click="initQr">
                    <el-icon><RefreshRight /></el-icon>
                    <span>点击刷新</span>
                  </div>
                </div>
                <el-empty v-else description="二维码加载中" :image-size="80" />
                <p class="qr-tip">{{ qrTip }}</p>
              </template>
              <div v-else class="qr-consent-block">
                <div class="qr-consent-mark">协议确认</div>
                <p>请先阅读并同意下方的《用户协议》与《数据存储条款》，再使用学习通扫码登录。</p>
                <el-button type="primary" plain size="small" @click="openLegal('storage')">
                  查看数据存储条款
                </el-button>
              </div>
            </div>
          </el-tab-pane>

          <el-tab-pane label="密码登录" name="password">
            <el-form label-position="top" @submit.prevent>
              <el-form-item label="账号">
                <el-input v-model="pwdForm.username" placeholder="手机号 / 学号" />
              </el-form-item>
              <el-form-item label="密码">
                <el-input
                  v-model="pwdForm.password"
                  type="password"
                  show-password
                  placeholder="请输入密码"
                  @keyup.enter="onPasswordLogin"
                />
              </el-form-item>
              <el-button
                type="primary"
                style="width: 100%"
                :loading="pwdLoading"
                @click="onPasswordLogin"
              >
                登录
              </el-button>
            </el-form>
          </el-tab-pane>

          <el-tab-pane label="切换账号" name="accounts">
            <div class="switch-account-pane">
              <div class="switch-head">
                <div>
                  <p class="switch-sub">同一浏览器登录过的账号，点击即可直接切换（凭证未过期）</p>
                </div>
                <span class="history-count">{{ userStore.history.length }} 个账号</span>
              </div>
              <div v-if="userStore.history.length" class="history-list">
                <div
                  v-for="account in userStore.history"
                  :key="account.token"
                  class="history-item"
                  :class="{ current: account.token === userStore.token }"
                  role="button"
                  tabindex="0"
                  @click="onHistoryLogin(account)"
                  @keyup.enter="onHistoryLogin(account)"
                >
                  <div class="history-avatar">{{ String(account.nickname || '学').slice(0, 1) }}</div>
                  <div class="history-info">
                    <div class="history-name">
                      {{ account.nickname || '学习通账号' }}
                      <span v-if="account.token === userStore.token" class="history-current-tag">当前</span>
                    </div>
                    <div class="history-meta">
                      {{ account.school || '学习通' }} · UID {{ account.uid || '—' }}
                    </div>
                  </div>
                  <el-button
                    class="history-login-btn"
                    type="primary"
                    size="small"
                    round
                    :loading="switchingToken === account.token"
                    @click.stop="onHistoryLogin(account)"
                  >
                    {{ account.token === userStore.token ? '进入' : '切换' }}
                  </el-button>
                  <button
                    type="button"
                    class="history-remove"
                    title="从本浏览器移除该账号"
                    @click.stop="onRemoveHistory(account)"
                  >
                    ×
                  </button>
                </div>
              </div>
              <el-empty v-else description="暂无历史登录账号，请先使用扫码或密码登录" :image-size="64" />
              <p class="history-tip">凭证过期后需重新扫码或密码登录；不会保存学习通密码。</p>
            </div>
          </el-tab-pane>
        </el-tabs>

        <div class="login-legal">
          <div class="legal-consent-line">
            <el-checkbox v-model="agreementAccepted" @change="onAgreementChange">我已阅读并同意</el-checkbox>
            <button type="button" class="legal-link" @click="openLegal('agreement')">《用户协议》</button>
            <span>和</span>
            <button type="button" class="legal-link" @click="openLegal('storage')">《数据存储条款》</button>
          </div>
          <p class="legal-dev-hint">
            开发阶段：为优化用户体验，服务器可能会存档部分未见过的题目数据结构，以便后续进行针对性优化。详情请查看《数据存储条款》。
          </p>
        </div>
        <div class="login-footer text-muted">登录凭证仅保存于当前浏览器与服务端会话</div>
      </div>
    </section>
  </div>
  <LegalDialog v-model="legalDialogVisible" :initial-tab="legalDialogTab" @accept="onLegalAccept" />
</template>

<style scoped>
.login-bg {
  display: flex;
  min-height: 100vh;
  background: var(--app-bg);
}
.login-brand-panel {
  position: relative;
  display: flex;
  flex-direction: column;
  width: 46%;
  max-width: 640px;
  min-height: 100vh;
  padding: 48px 56px;
  overflow: hidden;
  color: #fff;
  background: radial-gradient(circle at 15% 15%, rgba(129, 140, 248, 0.35), transparent 45%),
    linear-gradient(155deg, #1e1b4b 0%, #2b2470 55%, #4c1d95 100%);
}
.login-brand-panel::after {
  content: '';
  position: absolute;
  right: -160px;
  bottom: -160px;
  width: 420px;
  height: 420px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(139, 92, 246, 0.35), transparent 65%);
  pointer-events: none;
}
.brand-top {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.04em;
}
.brand-mark {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.1);
  border: 1px solid rgba(255, 255, 255, 0.16);
}
.brand-mark img {
  width: 26px;
  height: 26px;
}
.brand-copy {
  position: relative;
  z-index: 1;
  margin-top: auto;
  padding-top: 60px;
}
.brand-eyebrow {
  display: inline-flex;
  margin-bottom: 18px;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: rgba(255, 255, 255, 0.1);
  font-size: 11.5px;
  letter-spacing: 0.08em;
  color: #c7d2fe;
}
.brand-copy h1 {
  margin: 0;
  font-size: 40px;
  line-height: 1.28;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: #fff;
}
.brand-copy p {
  max-width: 450px;
  margin: 18px 0 0;
  font-size: 14px;
  line-height: 1.8;
  color: rgba(226, 232, 240, 0.72);
}
.brand-features {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin-top: 34px;
}
.brand-feature {
  display: flex;
  align-items: center;
  gap: 12px;
}
.feature-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  border-radius: 10px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  background: rgba(255, 255, 255, 0.08);
  color: #c7d2fe;
  font-size: 17px;
}
.brand-feature div {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.brand-feature strong {
  font-size: 13.5px;
  font-weight: 600;
  color: #f8fafc;
}
.brand-feature div span {
  font-size: 12px;
  color: rgba(226, 232, 240, 0.56);
}
.brand-foot {
  position: relative;
  z-index: 1;
  margin-top: auto;
  padding-top: 40px;
  font-size: 11.5px;
  color: rgba(226, 232, 240, 0.42);
}
.login-form-panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  padding: 40px 28px;
  background: var(--app-bg);
}
.login-card {
  width: min(400px, 100%);
  padding: 32px;
  border-radius: 20px;
  border: 1px solid var(--app-border);
  background: var(--el-bg-color);
  box-shadow: 0 24px 70px rgba(15, 23, 42, 0.1);
}
.login-card-head {
  margin-bottom: 18px;
}
.login-card-head h2 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  color: var(--el-text-color-primary);
}
.login-card-head p {
  margin: 6px 0 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.login-card :deep(.el-tabs__header) {
  margin-bottom: 14px;
}
.login-card :deep(.el-tabs__item) {
  font-size: 13.5px;
}
.qr-wrap {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 8px 0 4px;
}
.qr-box {
  position: relative;
  width: 220px;
  height: 220px;
  padding: 10px;
  border-radius: 14px;
  border: 1px solid var(--el-border-color-lighter);
  background: #fff;
  overflow: hidden;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.08);
}
.qr-box img {
  width: 100%;
  height: 100%;
  border-radius: 8px;
  object-fit: contain;
}
.qr-box.expired img {
  filter: blur(4px) grayscale(0.5);
}
.qr-mask {
  position: absolute;
  inset: 10px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border-radius: 8px;
  background: rgba(0, 0, 0, 0.55);
  color: #fff;
  cursor: pointer;
  font-size: 14px;
}
.qr-tip {
  margin-top: 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  text-align: center;
}
.switch-account-pane {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 2px;
}
.switch-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 0;
}
.switch-sub {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--el-text-color-secondary);
}
.history-count {
  flex-shrink: 0;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(99, 102, 241, .1);
  color: var(--el-color-primary);
  font-size: 11px;
  white-space: nowrap;
}
.history-list {
  display: flex;
  flex-direction: column;
  gap: 7px;
  max-height: 248px;
  overflow-y: auto;
}
.history-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 9px;
  border-radius: 11px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
  cursor: pointer;
  transition: background .15s, border-color .15s;
}
.history-item:hover, .history-item:focus-visible {
  background: var(--el-bg-color);
  border-color: var(--el-color-primary-light-5);
  outline: none;
}
.history-item.current {
  background: rgba(99, 102, 241, .08);
  border-color: rgba(99, 102, 241, .36);
}
.history-avatar {
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: 700;
  color: #fff;
  background: linear-gradient(135deg, #6366f1, #a855f7);
}
.history-info {
  flex: 1;
  min-width: 0;
}
.history-name {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.history-current-tag {
  flex-shrink: 0;
  padding: 0 5px;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 500;
  color: var(--el-color-primary);
  background: rgba(99, 102, 241, .12);
}
.history-meta {
  margin-top: 2px;
  font-size: 10.5px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.history-login-btn {
  flex-shrink: 0;
}
.history-remove {
  flex-shrink: 0;
  width: 20px;
  height: 20px;
  padding: 0;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: var(--el-text-color-secondary);
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
}
.history-remove:hover {
  color: var(--el-color-danger);
  background: rgba(239, 68, 68, .10);
}
.history-tip {
  margin: 2px 0 0;
  font-size: 11px;
  line-height: 1.55;
  color: var(--el-text-color-secondary);
}
.login-footer {
  margin-top: 12px;
  text-align: center;
  font-size: 12px;
}
.login-legal {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid var(--el-border-color-lighter);
}
.legal-consent-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}
.legal-consent-line :deep(.el-checkbox) {
  margin-right: 2px;
  height: 24px;
}
.legal-consent-line :deep(.el-checkbox__label) {
  padding-left: 6px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.legal-link {
  padding: 0 1px;
  border: 0;
  background: transparent;
  color: var(--el-color-primary);
  font-size: 12px;
  font-family: inherit;
  line-height: 1.6;
  cursor: pointer;
}
.legal-link:hover {
  text-decoration: underline;
}
.legal-dev-hint {
  margin: 6px 0 0;
  padding: 7px 9px;
  border-radius: 8px;
  background: var(--el-fill-color-lighter);
  color: var(--el-text-color-secondary);
  font-size: 11px;
  line-height: 1.65;
}
.qr-consent-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  width: 100%;
  min-height: 238px;
  padding: 18px 14px;
  border: 1px dashed var(--el-border-color);
  border-radius: 12px;
  background: var(--el-fill-color-lighter);
  text-align: center;
}
.qr-consent-mark {
  display: inline-flex;
  padding: 3px 9px;
  border-radius: 999px;
  background: rgba(99, 102, 241, 0.1);
  color: var(--el-color-primary);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.05em;
}
.qr-consent-block p {
  max-width: 260px;
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 12.5px;
  line-height: 1.75;
}
@media (max-width: 900px) {
  .login-bg {
    flex-direction: column;
  }
  .login-brand-panel {
    width: 100%;
    max-width: none;
    min-height: auto;
    padding: 30px 28px;
  }
  .brand-copy {
    padding-top: 28px;
  }
  .brand-copy h1 {
    font-size: 28px;
  }
  .brand-features,
  .brand-foot {
    display: none;
  }
  .login-form-panel {
    padding: 26px 20px 40px;
  }
}
</style>
