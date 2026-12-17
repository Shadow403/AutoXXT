<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/store/modules/user'
import { useThemeStore } from '@/store/modules/theme'
import { useBrandingStore } from '@/store/modules/branding'
import { getServerStatus } from '@/api/setting'
import { ElMessage, ElMessageBox } from 'element-plus'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const themeStore = useThemeStore()
const brandingStore = useBrandingStore()

const isLoginPage = computed(() => route.name === 'Login')
const serverStatus = ref(null)
const serverOnline = ref(true)
let serverStatusTimer = null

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
  { path: '/', title: '作业列表', icon: 'List' },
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
      window.location.assign('/')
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
  if (userStore.token) {
    userStore.fetchProfile()
      .then(() => userStore.rememberCurrentAccount())
      .catch(() => {
        /* 网络异常时保留默认昵称 */
      })
  }
})

onBeforeUnmount(() => {
  if (serverStatusTimer) clearInterval(serverStatusTimer)
})
</script>

<template>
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
        <router-view />
      </el-main>
    </el-container>
  </el-container>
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
  align-items: center;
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
@media (max-width: 800px) {
  .header {
    padding: 0 18px;
  }
  .main {
    padding: 18px;
  }
}
</style>
