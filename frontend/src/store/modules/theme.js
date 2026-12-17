import { nextTick } from 'vue'
import { defineStore } from 'pinia'

const STORAGE_KEY = 'xxt_theme'
const TRANSITION_CLASS = 'theme-transitioning'
const VIEW_TRANSITION_CLASS = 'theme-view-transition'
const TRANSITION_MS = 380

function getInitialTheme() {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (saved === 'dark' || saved === 'light') return saved
  // 跟随系统
  return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches
    ? 'dark'
    : 'light'
}

function prefersReducedMotion() {
  return Boolean(
    window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  )
}

let fallbackTimer = null
let viewTransitionSeq = 0

export const useThemeStore = defineStore('theme', {
  state: () => ({
    theme: getInitialTheme()
  }),
  getters: {
    isDark: (state) => state.theme === 'dark'
  },
  actions: {
    async setTheme(theme) {
      const root = document.documentElement
      const reduceMotion = prefersReducedMotion()
      const commit = async () => {
        this.theme = theme
        localStorage.setItem(STORAGE_KEY, theme)
        applyTheme(theme)
        // 等 Vue 把 class 对应的样式更新到 DOM 后再让浏览器截取新快照
        await nextTick()
      }

      if (reduceMotion) {
        await commit()
        return
      }

      // 优先使用 View Transitions：整页新旧快照交叉淡入，所有板块一起平滑切换
      if (typeof document.startViewTransition === 'function') {
        const seq = ++viewTransitionSeq
        root.classList.add(VIEW_TRANSITION_CLASS)
        try {
          const transition = document.startViewTransition(async () => {
            await commit()
          })
          await transition.finished.catch(() => {})
        } catch (e) {
          root.classList.remove(VIEW_TRANSITION_CLASS)
          await this.applyFallbackTransition(commit, root)
          return
        }
        if (seq === viewTransitionSeq) {
          root.classList.remove(VIEW_TRANSITION_CLASS)
        }
        return
      }

      await this.applyFallbackTransition(commit, root)
    },
    async applyFallbackTransition(commit, root) {
      // 不支持 View Transitions 的浏览器：短暂开启全元素颜色过渡
      if (fallbackTimer) clearTimeout(fallbackTimer)
      root.classList.add(TRANSITION_CLASS)
      // 强制一次样式计算，确保过渡从旧颜色开始
      void root.offsetWidth
      await commit()
      fallbackTimer = window.setTimeout(() => {
        root.classList.remove(TRANSITION_CLASS)
        fallbackTimer = null
      }, TRANSITION_MS)
    },
    toggle() {
      return this.setTheme(this.theme === 'dark' ? 'light' : 'dark')
    },
    init() {
      applyTheme(this.theme)
    }
  }
})

function applyTheme(theme) {
  const root = document.documentElement
  if (theme === 'dark') {
    root.classList.add('dark')
  } else {
    root.classList.remove('dark')
  }
}
