import axios from 'axios'
import { isCanceledError, normalizeError, showErrorOnce } from '@/utils/error'

const request = axios.create({
  baseURL: '/api',
  timeout: 30000
})

// 请求拦截：附加登录 token
request.interceptors.request.use((config) => {
  const token = localStorage.getItem('xxt_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

async function readBlobText(blob) {
  if (typeof blob.text === 'function') return blob.text()
  return new Response(blob).text()
}

async function parseErrorPayload(data) {
  if (typeof Blob === 'undefined' || !(data instanceof Blob)) return data
  try {
    const text = await readBlobText(data)
    try {
      return JSON.parse(text)
    } catch (e) {
      return text
    }
  } catch (e) {
    return data
  }
}

let authRedirecting = false

// 响应拦截：统一解包 {code, messgae, data}（default.json 格式）、统一错误规范化、统一提示与登录失效处理
request.interceptors.response.use(
  (response) => {
    const payload = response.data
    if (
      payload &&
      typeof payload === 'object' &&
      !Array.isArray(payload) &&
      Object.prototype.hasOwnProperty.call(payload, 'code') &&
      Object.prototype.hasOwnProperty.call(payload, 'messgae') &&
      Object.prototype.hasOwnProperty.call(payload, 'data')
    ) {
      return payload.data
    }
    return payload
  },
  async (error) => {
    // 主动取消的请求不提示、不跳转
    if (isCanceledError(error)) return Promise.reject(error)

    // 文件流下载/预览失败时后端返回 JSON 但 responseType=blob，这里先解析出真实 detail
    if (error?.response && typeof Blob !== 'undefined' && error.response.data instanceof Blob) {
      error.response.data = await parseErrorPayload(error.response.data)
    }

    const normalized = normalizeError(error)
    // 附加到原始错误对象，调用方既可用 getErrorMessage(e) 也可用 e.normalized
    error.normalized = normalized
    error.userMessage = normalized.message

    const config = error.config || {}
    const silent = Boolean(config.silentError || config.suppressErrorToast)
    const status = normalized.status
    const isRestoreRequest = String(config.url || '').includes('/auth/restore')

    if (status === 401 && isRestoreRequest) {
      // 历史账号恢复失败只影响该历史凭证，不能让当前登录账号被错误登出或跳转
    } else if (status === 401) {
      localStorage.removeItem('xxt_token')
      const onLoginPage = window.location.pathname === '/login'
      if (!onLoginPage) {
        showErrorOnce(normalized.message || '登录已失效，请重新登录')
        if (!authRedirecting) {
          authRedirecting = true
          window.location.href = '/login'
        }
      } else if (!silent) {
        showErrorOnce(normalized.message || '登录已失效，请重新登录')
      }
    } else if (!silent) {
      showErrorOnce(normalized.message)
    }

    return Promise.reject(error)
  }
)

export default request
