import { defineStore } from 'pinia'
import { ref } from 'vue'
import { getAppInfo } from '@/api/setting'
import APP_VERSION from '@/utils/version'

const FALLBACK = {
  name: 'AUTOXXT',
  subtitle: 'AI 作业工作台',
  description: '学习通作业 AI 自动代做与报告系统',
  version: APP_VERSION,
  favicon: '/favicon.svg',
  docs_favicon: '/api/docs/static/favicon.svg'
}

function applyDocumentBranding(info) {
  if (typeof document === 'undefined') return
  document.title = info.name || FALLBACK.name
  const href = info.favicon || FALLBACK.favicon
  let links = Array.from(document.querySelectorAll('link[rel*="icon"]'))
  if (!links.length) {
    const link = document.createElement('link')
    link.rel = 'icon'
    document.head.appendChild(link)
    links = [link]
  }
  links.forEach((link) => {
    link.setAttribute('href', href)
    if (/\.svg(\?|$)/i.test(href)) link.setAttribute('type', 'image/svg+xml')
    else link.removeAttribute('type')
  })
}

export const useBrandingStore = defineStore('branding', () => {
  const info = ref({ ...FALLBACK })
  const loaded = ref(false)
  let loadingPromise = null

  async function load() {
    if (loaded.value) return info.value
    if (loadingPromise) return loadingPromise
    loadingPromise = (async () => {
      try {
        const data = await getAppInfo({ silentError: true })
        if (data && typeof data === 'object') {
          info.value = { ...info.value, ...data }
        }
      } catch (e) {
        // 保留本地兜底品牌信息；不打扰用户
      } finally {
        loaded.value = true
        applyDocumentBranding(info.value)
        loadingPromise = null
      }
      return info.value
    })()
    return loadingPromise
  }

  return { info, loaded, load, applyDocumentBranding }
})
