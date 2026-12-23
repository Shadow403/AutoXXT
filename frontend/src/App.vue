<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/store/modules/user'
import { useThemeStore } from '@/store/modules/theme'
import { useBrandingStore } from '@/store/modules/branding'
import { getServerStatus } from '@/api/setting'
import { ElMessage, ElMessageBox } from 'element-plus'
import LegalDialog from '@/components/LegalDialog.vue'
import UpdateLogDialog from '@/components/UpdateLogDialog.vue'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const themeStore = useThemeStore()
const brandingStore = useBrandingStore()

const isLoginPage = computed(() => route.name === 'Login')
const legalDialogVisible = ref(false)
const legalDialogTab = ref('agreement')
const updateLogVisible = ref(false)

function openLegal(tab = 'agreement') {
  legalDialogTab.value = tab === 'storage' ? 'storage' : 'agreement'
  legalDialogVisible.value = true
}

const serverStatus = ref(null)
const serverOnline = ref(true)
let serverStatusTimer = null
const routeLoading = ref(false)
function hasBootBeenShown() {
  try {
    return sessionStorage.getItem('xxt_boot_shown') === '1'
  } catch (e) {
    return false
  }
}
const bootSeen = hasBootBeenShown()
const bootReady = ref(bootSeen)
const bootDone = ref(bootSeen)
let routeProgressTimer = null
let bootReadyTimer = null
let bootDoneTimer = null

const removeBeforeEach = router.beforeEach((to, from) => {
  if (to.path !== from.path) {
    if (routeProgressTimer) {
      clearTimeout(routeProgressTimer)
      routeProgressTimer = null
    }
    routeLoading.value = true
  }
})

const removeAfterEach = router.afterEach(() => {
  if (!routeLoading.value) return
  if (routeProgressTimer) clearTimeout(routeProgressTimer)
  routeProgressTimer = setTimeout(() => {
    routeLoading.value = false
    routeProgressTimer = null
  }, 240)
})

async function refreshServerStatus() {
  try {
    const data = await getServerStatus({ silentError: true })
    serverStatus.value = data
    serverOnline.value = true
  } catch (e) {
    serverOnline.value = false
  }
}

const menus = [
  { path: '/overview', title: '数据总览', icon: 'DataAnalysis' },
  { path: '/assignments', title: '作业列表', icon: 'List' },
  { path: '/notices', title: '收件中心', icon: 'Message' },
  { path: '/reports', title: '报告中心', icon: 'Document' },
  { path: '/student', title: '模拟个人', icon: 'UserFilled' },
  { path: '/settings', title: '系统设置', icon: 'Setting' }
]

const activePath = computed(() => route.path)

function onSelect(index) {
  router.push(index)
}

function onToggleTheme() {
  themeStore.toggle()
}

async function onLogout() {
  try {
    await ElMessageBox.confirm('确认退出登录？', '提示', {
      type: 'warning',
      closeOnClickModal: true
    })
  } catch (e) {
    return
  }
  userStore.logout()
  router.push('/login')
}

async function onUserCommand(command) {
  if (command === 'logout') {
    await onLogout()
    return
  }
  if (command === 'manage_accounts') {
    router.push('/login')
    return
  }
  if (String(command || '').startsWith('switch:')) {
    const token = String(command).slice('switch:'.length)
    try {
      await userStore.switchAccount(token)
        window.location.assign('/overview')
    } catch (e) {
      const status = Number(e?.normalized?.status || e?.response?.status || 0)
      if ([401, 403, 404].includes(status)) {
        userStore.removeHistoryAccount(token)
        ElMessage.warning('该账号登录凭证已过期，请重新登录')
      }
    }
  }
}

  onMounted(() => {
    themeStore.init()
    brandingStore.load()
    refreshServerStatus()
    serverStatusTimer = setInterval(refreshServerStatus, 30000)
    if (userStore.token && !userStore.profile) {
      userStore.fetchProfile()
        .then(() => userStore.rememberCurrentAccount())
        .catch(() => {
          /* 网络异常时保留默认昵称 */
        })
    } else if (userStore.token) {
      userStore.loadAvatar()
    }
    if (!bootSeen) {
      const reduceMotion =
        typeof window !== 'undefined' &&
        typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches
      bootReadyTimer = setTimeout(() => {
        bootReady.value = true
        try {
          sessionStorage.setItem('xxt_boot_shown', '1')
        } catch (e) {
          /* ignore */
        }
      }, reduceMotion ? 60 : 460)
      bootDoneTimer = setTimeout(() => {
        bootDone.value = true
      }, reduceMotion ? 180 : 1080)
    }
  })
  
  onBeforeUnmount(() => {
    if (serverStatusTimer) clearInterval(serverStatusTimer)
    if (routeProgressTimer) clearTimeout(routeProgressTimer)
    if (bootReadyTimer) clearTimeout(bootReadyTimer)
    if (bootDoneTimer) clearTimeout(bootDoneTimer)
    if (typeof removeBeforeEach === 'function') removeBeforeEach()
    if (typeof removeAfterEach === 'function') removeAfterEach()
  })
  </script>
  
  <template>
    <div
      v-if="!bootDone"
      class="app-boot-splash"
      :class="{ 'is-hidden': bootReady }"
      role="status"
      aria-label="正在加载应用"
    >
      <div class="boot-orbit" aria-hidden="true">
        <span class="boot-ring ring-one"></span>
        <span class="boot-ring ring-two"></span>
        <span class="boot-orbit-dot dot-one"></span>
        <span class="boot-orbit-dot dot-two"></span>
        <div class="boot-mark">
          <img v-if="brandingStore.info.favicon" :src="brandingStore.info.favicon" alt="" />
          <span v-else>{{ (brandingStore.info.name || 'A').slice(0, 1) }}</span>
        </div>
      </div>
      <div class="boot-name">{{ brandingStore.info.name || 'AUTOXXT' }}</div>
      <div class="boot-sub">{{ brandingStore.info.subtitle || 'AI 作业工作台' }}</div>
      <div class="boot-bar"><span></span></div>
    </div>
    <div class="route-progress" :class="{ active: routeLoading }" aria-hidden="true"></div>

    <router-view v-if="isLoginPage" />

  <el-container v-else class="layout">
    <el-aside width="232px" class="aside">
      <div class="brand">
        <div class="brand-mark">
          <img :src="brandingStore.info.favicon" class="brand-logo" :alt="brandingStore.info.name" />
        </div>
        <div class="brand-text">
          <span class="brand-name">{{ brandingStore.info.name }}</span>
          <span class="brand-sub">{{ brandingStore.info.subtitle }}</span>
        </div>
      </div>

      <div class="menu-caption">导航</div>
      <el-menu :default-active="activePath" router @select="onSelect">
        <el-menu-item v-for="m in menus" :key="m.path" :index="m.path">
          <el-icon><component :is="m.icon" /></el-icon>
          <span>{{ m.title }}</span>
        </el-menu-item>
      </el-menu>

      <div class="aside-footer">
        <div class="server-card" :class="{ 'is-offline': !serverOnline }">
          <div class="server-head">
            <span class="aside-status-dot" :class="{ 'is-offline': !serverOnline }"></span>
            <span class="server-state">{{ serverOnline ? '服务在线' : '服务离线' }}</span>
            <span class="server-version" title="服务端版本">
              v{{ serverStatus?.version || brandingStore.info.version }}
            </span>
          </div>
          <div class="aside-legal">
            <button type="button" class="aside-legal-link" @click="openLegal('agreement')">用户协议</button>
            <span class="aside-legal-sep" aria-hidden="true">·</span>
            <button type="button" class="aside-legal-link" @click="openLegal('storage')">数据存储条款</button>
            <span class="aside-legal-sep" aria-hidden="true">·</span>
            <button type="button" class="aside-legal-link" @click="updateLogVisible = true">更新日志</button>
          </div>
        </div>
      </div>
    </el-aside>

    <el-container class="content-wrap">
      <el-header class="header">
        <div class="header-left">
          <span class="crumb-root">工作台</span>
          <span class="crumb-sep">/</span>
          <span class="page-name">{{ route.meta.title || '作业列表' }}</span>
        </div>
        <div class="header-right">
          <el-tooltip :content="themeStore.isDark ? '切换到亮色' : '切换到暗色'" placement="bottom">
            <el-button class="theme-toggle" circle text @click="onToggleTheme">
              <el-icon :size="18">
                <Sunny v-if="themeStore.isDark" />
                <Moon v-else />
              </el-icon>
            </el-button>
          </el-tooltip>
          <el-dropdown @command="onUserCommand">
            <span class="user">
              <el-avatar :size="28" class="avatar" :src="userStore.avatar || undefined">
                {{ userStore.nickname[0] }}
              </el-avatar>
              <span>{{ userStore.nickname }}</span>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item
                  v-for="account in userStore.otherAccounts"
                  :key="account.token"
                  :command="`switch:${account.token}`"
                >
                  切换至 {{ account.nickname }}
                </el-dropdown-item>
                <el-dropdown-item :divided="userStore.otherAccounts.length > 0" command="manage_accounts">
                  切换账号
                </el-dropdown-item>
                <el-dropdown-item :divided="!userStore.otherAccounts.length" command="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <el-main class="main">
        <router-view v-slot="{ Component }">
          <transition name="page-swap" mode="out-in">
            <component :is="Component" :key="route.path" />
          </transition>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
  <LegalDialog v-model="legalDialogVisible" :initial-tab="legalDialogTab" />
  <UpdateLogDialog v-model="updateLogVisible" />
</template>

<style scoped>
.layout {
  height: 100%;
}
.aside {
  display: flex;
  flex-direction: column;
  padding-bottom: 14px;
  background: var(--app-aside-bg);
  box-shadow: 8px 0 30px rgba(15, 23, 42, 0.12);
  transition: background-color var(--app-transition);
  z-index: 2;
}
.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  height: 76px;
  padding: 0 20px;
  color: #fff;
}
.brand-mark {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  flex-shrink: 0;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.12);
}
.brand-logo {
  width: 24px;
  height: 24px;
  flex-shrink: 0;
  filter: drop-shadow(0 2px 4px rgba(139, 92, 246, 0.5));
}
.brand-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.brand-name {
  font-size: 16px;
  font-weight: 700;
  line-height: 1.2;
  letter-spacing: 0.04em;
}
.brand-sub {
  font-size: 11px;
  font-weight: 400;
  letter-spacing: 0.02em;
  color: rgba(226, 232, 240, 0.55);
}
.menu-caption {
  padding: 12px 24px 6px;
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.12em;
  color: rgba(226, 232, 240, 0.42);
  text-transform: uppercase;
}
.aside :deep(.el-menu) {
  border-right: none;
  padding: 0 10px;
  background: transparent;
  --el-menu-bg-color: transparent;
  --el-menu-text-color: var(--app-aside-text);
  --el-menu-hover-bg-color: rgba(255, 255, 255, 0.07);
  --el-menu-active-color: #fff;
  --el-menu-item-height: 44px;
}
.aside :deep(.el-menu-item) {
  height: 44px;
  line-height: 44px;
  margin: 2px 0;
  padding: 0 14px !important;
  border-radius: 10px;
  font-size: 13.5px;
  color: var(--app-aside-text);
  transition: all var(--app-transition);
}
.aside :deep(.el-menu-item .el-icon) {
  margin-right: 10px;
  font-size: 17px;
}
.aside :deep(.el-menu-item:hover) {
  background: rgba(255, 255, 255, 0.07);
  color: #eef2ff;
}
.aside :deep(.el-menu-item.is-active) {
  background: var(--app-aside-active);
  color: #fff;
  font-weight: 600;
  box-shadow: 0 8px 20px rgba(99, 102, 241, 0.34);
}
.aside-footer {
  margin-top: auto;
  padding: 10px 12px 12px;
}
.server-card {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 6px;
  padding: 10px 12px;
  border-radius: 12px;
  background: linear-gradient(145deg, rgba(255, 255, 255, 0.055), rgba(255, 255, 255, 0.025));
  border: 1px solid rgba(255, 255, 255, 0.075);
  box-shadow: 0 6px 16px rgba(0, 0, 0, 0.12), inset 0 1px 0 rgba(255, 255, 255, 0.04);
  color: rgba(226, 232, 240, 0.72);
}
.server-head {
  display: flex;
  align-items: center;
  gap: 7px;
  width: 100%;
  min-width: 0;
}
.server-state {
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.4;
  letter-spacing: 0.01em;
  color: rgba(236, 242, 250, 0.9);
  white-space: nowrap;
}
.server-version {
  margin-left: auto;
  padding: 2px 6px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.07);
  font-size: 9.5px;
  line-height: 1.35;
  letter-spacing: 0.01em;
  font-variant-numeric: tabular-nums;
  color: rgba(226, 232, 240, 0.5);
  white-space: nowrap;
  max-width: 112px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.server-card.is-offline .server-state {
  color: rgba(248, 113, 113, 0.9);
}
.aside-legal {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 1px;
  padding-top: 6px;
  border-top: 1px solid rgba(255, 255, 255, 0.07);
  line-height: 1.5;
}
.aside-legal-link {
  padding: 1px 2px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: rgba(226, 232, 240, 0.48);
  font-family: inherit;
  font-size: 10.5px;
  line-height: 1.5;
  cursor: pointer;
  transition: color 0.15s, background 0.15s;
}
.aside-legal-link:hover,
.aside-legal-link:focus-visible {
  color: #c7d2fe;
  background: rgba(255, 255, 255, 0.06);
  outline: none;
  text-decoration: underline;
}
.aside-legal-sep {
  color: rgba(226, 232, 240, 0.26);
  font-size: 10px;
  user-select: none;
}
.aside-status-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  flex-shrink: 0;
  border-radius: 50%;
  background: #34d399;
  animation: asideStatusBreath 2.2s ease-in-out infinite;
}
@keyframes asideStatusBreath {
  0%, 100% {
    opacity: 0.8;
    transform: scale(0.9);
    box-shadow: 0 0 0 3px rgba(52, 211, 153, 0.14), 0 0 4px rgba(52, 211, 153, 0.35);
  }
  50% {
    opacity: 1;
    transform: scale(1.08);
    box-shadow: 0 0 0 6px rgba(52, 211, 153, 0.03), 0 0 12px rgba(52, 211, 153, 0.85);
  }
}
.aside-status-dot.is-offline {
  animation: none;
  background: #f87171;
  box-shadow: 0 0 0 3px rgba(248, 113, 113, 0.14);
  opacity: 1;
  transform: none;
}
@media (prefers-reduced-motion: reduce) {
  .aside-status-dot { animation: none; }
}
.content-wrap {
  min-width: 0;
}
.header {
  position: sticky;
  top: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 64px;
  padding: 0 28px;
  background: var(--app-header-bg);
  border-bottom: 1px solid var(--app-border);
  backdrop-filter: blur(14px);
  transition: background-color var(--app-transition), border-color var(--app-transition);
}
.header-left {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}
.crumb-root {
  color: var(--el-text-color-secondary);
}
.crumb-sep {
  color: var(--el-text-color-placeholder);
}
.header-left .page-name {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}
.theme-toggle {
  color: var(--el-text-color-secondary);
}
.theme-toggle:hover {
  color: var(--brand-primary);
  background: var(--el-fill-color-light);
}
.user {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px 4px 5px;
  border-radius: 999px;
  cursor: pointer;
  font-size: 13px;
  color: var(--el-text-color-primary);
  transition: background-color var(--app-transition);
}
.user:hover {
  background: var(--el-fill-color-light);
}
.avatar {
  background: var(--brand-gradient);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
}
.main {
  padding: 24px 28px 32px;
  overflow: auto;
  background: var(--app-bg);
}

/* ===================== 启动过渡：极光轨道 ===================== */
.app-boot-splash {
  position: fixed;
  inset: 0;
  z-index: 5000;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  background:
    radial-gradient(52% 48% at 50% 42%, rgba(99, 102, 241, 0.16), transparent 72%),
    radial-gradient(38% 36% at 68% 66%, rgba(34, 211, 238, 0.1), transparent 70%),
    var(--app-bg);
  opacity: 1;
  visibility: visible;
  transform: scale(1);
  transition:
    opacity 0.58s cubic-bezier(0.22, 1, 0.36, 1),
    transform 0.58s cubic-bezier(0.22, 1, 0.36, 1),
    visibility 0.58s;
  will-change: opacity, transform;
}
.app-boot-splash.is-hidden {
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transform: scale(1.015);
}
.boot-orbit {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 112px;
  height: 112px;
}
.boot-ring {
  position: absolute;
  border-radius: 50%;
  pointer-events: none;
}
.ring-one {
  inset: 0;
  border: 2px solid transparent;
  border-top-color: #6366f1;
  border-right-color: #8b5cf6;
  filter: drop-shadow(0 0 7px rgba(99, 102, 241, 0.42));
  animation: boot-orbit-spin 1.9s cubic-bezier(0.45, 0.05, 0.55, 0.95) infinite;
}
.ring-two {
  inset: 13px;
  border: 2px solid transparent;
  border-bottom-color: #22d3ee;
  border-left-color: #a78bfa;
  opacity: 0.8;
  animation: boot-orbit-spin-reverse 2.6s linear infinite;
}
.boot-orbit-dot {
  position: absolute;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  pointer-events: none;
  animation: boot-dot-pulse 2.2s ease-in-out infinite;
}
.dot-one {
  top: 7px;
  right: 18px;
  background: #a5b4fc;
  box-shadow: 0 0 10px rgba(129, 140, 248, 0.85);
}
.dot-two {
  left: 12px;
  bottom: 17px;
  width: 4px;
  height: 4px;
  background: #67e8f9;
  box-shadow: 0 0 9px rgba(34, 211, 238, 0.8);
  animation-delay: 0.55s;
}
.boot-mark {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 68px;
  height: 68px;
  border-radius: 21px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  box-shadow:
    0 16px 38px rgba(99, 102, 241, 0.24),
    inset 0 1px 0 rgba(255, 255, 255, 0.16);
  animation: boot-mark-breathe 2.7s ease-in-out infinite;
}
.boot-mark img {
  width: 42px;
  height: 42px;
  object-fit: contain;
  border-radius: 12px;
}
.boot-mark > span {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 42px;
  height: 42px;
  border-radius: 12px;
  background: linear-gradient(135deg, #6366f1, #8b5cf6 55%, #22d3ee);
  color: #fff;
  font-size: 20px;
  font-weight: 800;
}
.boot-name {
  margin-top: 24px;
  font-size: 23px;
  font-weight: 800;
  letter-spacing: 0.02em;
  line-height: 1.3;
  background: linear-gradient(110deg, var(--el-text-color-primary) 15%, #6366f1 52%, #22d3ee 95%);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
  color: transparent;
}
.boot-sub {
  margin-top: 5px;
  font-size: 12px;
  line-height: 1.6;
  letter-spacing: 0.08em;
  color: var(--el-text-color-secondary);
}
.boot-bar {
  position: relative;
  width: 148px;
  height: 3px;
  margin-top: 24px;
  border-radius: 999px;
  overflow: hidden;
  background: var(--el-fill-color-dark);
}
.boot-bar span {
  display: block;
  width: 46%;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, #6366f1, #8b5cf6 48%, #22d3ee);
  box-shadow: 0 0 12px rgba(99, 102, 241, 0.55);
  animation: boot-bar-slide 1.16s cubic-bezier(0.65, 0, 0.35, 1) infinite;
  will-change: transform;
}
@keyframes boot-orbit-spin {
  to { transform: rotate(360deg); }
}
@keyframes boot-orbit-spin-reverse {
  to { transform: rotate(-360deg); }
}
@keyframes boot-dot-pulse {
  0%, 100% { opacity: 0.35; transform: scale(0.8); }
  50% { opacity: 1; transform: scale(1.15); }
}
@keyframes boot-mark-breathe {
  0%, 100% { transform: translateY(0) scale(1); box-shadow: 0 16px 38px rgba(99, 102, 241, 0.22), inset 0 1px 0 rgba(255, 255, 255, 0.16); }
  50% { transform: translateY(-3px) scale(1.025); box-shadow: 0 20px 46px rgba(99, 102, 241, 0.32), inset 0 1px 0 rgba(255, 255, 255, 0.22); }
}
@keyframes boot-bar-slide {
  0% { transform: translateX(-110%); }
  100% { transform: translateX(245%); }
}

/* ===================== 路由切换顶部流光条 ===================== */
.route-progress {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 4000;
  height: 3px;
  pointer-events: none;
  opacity: 0;
  transition: opacity 0.28s ease;
  overflow: hidden;
}
.route-progress.active {
  opacity: 1;
}
.route-progress::before {
  content: '';
  position: absolute;
  inset: 0;
  transform-origin: left center;
  transform: scaleX(0.06);
  border-radius: 0 999px 999px 0;
  background: linear-gradient(90deg, #6366f1, #8b5cf6 46%, #22d3ee);
  box-shadow:
    0 0 12px rgba(99, 102, 241, 0.6),
    0 0 24px rgba(34, 211, 238, 0.3);
}
.route-progress.active::before {
  animation: route-progress-grow 1.4s cubic-bezier(0.22, 1, 0.36, 1) forwards;
}
.route-progress::after {
  content: '';
  position: absolute;
  top: 0;
  right: 0;
  width: 90px;
  height: 100%;
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.75));
  filter: blur(1px);
  opacity: 0;
}
.route-progress.active::after {
  opacity: 0.8;
  animation: route-progress-glint 1.05s ease-in-out infinite alternate;
}
@keyframes route-progress-grow {
  0% { transform: scaleX(0.04); }
  38% { transform: scaleX(0.52); }
  76% { transform: scaleX(0.82); }
  100% { transform: scaleX(0.93); }
}
@keyframes route-progress-glint {
  from { transform: translateX(-18px); opacity: 0.45; }
  to { transform: translateX(0); opacity: 1; }
}
@media (prefers-reduced-motion: reduce) {
  .app-boot-splash,
  .boot-ring,
  .boot-orbit-dot,
  .boot-mark,
  .boot-bar span,
  .route-progress::before,
  .route-progress::after {
    animation: none !important;
    transition: none !important;
  }
}
@media (max-width: 800px) {
  .header {
    padding: 0 18px;
  }
  .main {
    padding: 18px;
  }
}
</style>
