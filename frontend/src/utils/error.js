import { ElMessage } from 'element-plus'

const STATUS_MESSAGES = {
  400: '请求参数有误，请检查后重试',
  401: '登录已失效，请重新登录',
  403: '没有权限执行该操作',
  404: '请求的资源不存在',
  405: '请求方法不被允许',
  408: '请求超时，请稍后重试',
  409: '当前操作与已有数据冲突，请刷新后重试',
  413: '文件过大，超出允许范围',
  415: '该文件格式暂不支持在线预览，请下载后查看',
  422: '提交的内容格式有误，请检查后重试',
  429: '操作过于频繁，请稍后再试',
  500: '服务器处理失败，请稍后重试',
  502: '服务暂时不可用，请稍后重试',
  503: '服务暂时不可用，请稍后重试',
  504: '服务响应超时，请稍后重试'
}

const STATUS_CODES = {
  400: 'BAD_REQUEST',
  401: 'UNAUTHORIZED',
  403: 'FORBIDDEN',
  404: 'NOT_FOUND',
  405: 'METHOD_NOT_ALLOWED',
  408: 'REQUEST_TIMEOUT',
  409: 'CONFLICT',
  413: 'PAYLOAD_TOO_LARGE',
  415: 'UNSUPPORTED_MEDIA_TYPE',
  422: 'VALIDATION_ERROR',
  429: 'TOO_MANY_REQUESTS',
  500: 'INTERNAL_ERROR',
  502: 'BAD_GATEWAY',
  503: 'SERVICE_UNAVAILABLE',
  504: 'GATEWAY_TIMEOUT'
}

const recentToasts = new Map()

export function isCanceledError(error) {
  return Boolean(
    error &&
      (error.code === 'ERR_CANCELED' ||
        error.name === 'CanceledError' ||
        error.name === 'AbortError' ||
        error.__CANCEL__)
  )
}

function translateValidationMessage(msg) {
  const text = String(msg || '').trim()
  if (!text) return '格式不正确'
  if (text === 'Field required') return '不能为空'
  if (text.startsWith('Value error, ')) return text.slice('Value error, '.length)
  if (text.startsWith('Input should be')) return '格式或类型不正确'
  if (text.startsWith('String should')) return '文本格式不符合要求'
  if (text.startsWith('JSON')) return 'JSON 格式不正确'
  return text
}

function formatValidationList(list) {
  return list
    .map((item) => {
      if (typeof item === 'string') return item
      if (!item || typeof item !== 'object') return ''
      const loc = Array.isArray(item.loc)
        ? item.loc.filter((part) => !['body', 'query', 'path'].includes(part)).join('.')
        : ''
      const msg = translateValidationMessage(item.msg || item.message)
      return loc ? `${loc}：${msg}` : msg
    })
    .filter(Boolean)
    .join('；')
}

function safeParseMaybeJson(data) {
  if (typeof data !== 'string') return data
  const text = data.trim()
  if (!text || (!text.startsWith('{') && !text.startsWith('['))) return data
  try {
    return JSON.parse(text)
  } catch (e) {
    return data
  }
}

function extractDetail(data) {
  if (data == null) return { detail: '', code: '' }
  if (typeof data === 'string') return { detail: data.trim(), code: '' }
  if (Array.isArray(data)) return { detail: formatValidationList(data), code: '' }
  if (typeof data === 'object') {
    const raw = data.detail ?? data.message ?? data.messgae ?? data.error ?? data.msg
    let detail = ''
    if (Array.isArray(raw)) detail = formatValidationList(raw)
    else if (typeof raw === 'string') detail = raw.trim()
    else if (raw && typeof raw === 'object') {
      detail = String(raw.message || raw.detail || raw.msg || '').trim()
    }
    if (!detail && data.data && typeof data.data === 'object' && Array.isArray(data.data.errors)) {
      detail = formatValidationList(data.data.errors)
    }
    const rawCode = data.code ?? data.errorCode
    let code = ''
    if (typeof rawCode === 'string') code = rawCode
    else if (typeof rawCode === 'number' && rawCode !== 0) code = STATUS_CODES[rawCode] || String(rawCode)
    return { detail, code }
  }
  return { detail: String(data), code: '' }
}

/**
 * 把 Axios 错误 / 普通 Error / 字符串统一规范化为可展示的错误对象。
 * 返回：{ status, code, message, detail, raw, isCanceled, isNetwork, isTimeout, isAuth }
 */
export function normalizeError(error, fallback = '操作失败，请稍后重试') {
  const fallbackMsg = fallback || '操作失败，请稍后重试'
  if (error && error.normalized && error.normalized.message) {
    return error.normalized
  }
  if (typeof error === 'string') {
    return {
      status: 0,
      code: '',
      message: error.trim() || fallbackMsg,
      detail: error.trim(),
      raw: error,
      isCanceled: false,
      isNetwork: false,
      isTimeout: false,
      isAuth: false
    }
  }
  if (isCanceledError(error)) {
    return {
      status: 0,
      code: 'CANCELED',
      message: '',
      detail: '',
      raw: error,
      isCanceled: true,
      isNetwork: false,
      isTimeout: false,
      isAuth: false
    }
  }

  const raw = error || {}
  const response = raw.response
  const status = Number(response?.status || raw.status || 0)
  const data = safeParseMaybeJson(response?.data)
  const extracted = extractDetail(data)
  const detail = extracted.detail || String(raw.userMessage || '').trim()
  let code = extracted.code

  const lowered = String(raw.message || '').toLowerCase()
  const isTimeout =
    raw.code === 'ECONNABORTED' ||
    raw.code === 'ETIMEDOUT' ||
    lowered.includes('timeout') ||
    status === 408 ||
    status === 504
  const isNetwork = Boolean(
    !response &&
      !isTimeout &&
      (raw.code === 'ERR_NETWORK' ||
        raw.isAxiosError ||
        lowered === 'network error' ||
        lowered.includes('network'))
  )

  let message = detail
  if (!message) {
    if (isTimeout) message = STATUS_MESSAGES[408]
    else if (isNetwork) message = '网络连接失败，请检查后端服务是否正常运行'
    else if (status) message = STATUS_MESSAGES[status] || '请求失败，请稍后重试'
    else if (raw.message && !/request failed|network error/i.test(raw.message)) {
      message = String(raw.message)
    } else message = fallbackMsg
  }

  if (!code) {
    if (isTimeout) code = 'TIMEOUT'
    else if (isNetwork) code = 'NETWORK_ERROR'
    else code = STATUS_CODES[status] || (status ? `HTTP_${status}` : '')
  }

  return {
    status,
    code,
    message,
    detail: detail || message,
    raw: error,
    isCanceled: false,
    isNetwork,
    isTimeout,
    isAuth: status === 401
  }
}

export function getErrorMessage(error, fallback = '操作失败，请稍后重试') {
  return normalizeError(error, fallback).message || fallback
}

/** 统一提示：同一消息在短时间窗口内只弹一次，避免并发请求重复刷屏。 */
export function showErrorOnce(message, type = 'error', options = {}) {
  const text = String(message || '').trim() || '操作失败，请稍后重试'
  const now = Date.now()
  const windowMs = options.dedupeWindowMs ?? 1600
  const last = recentToasts.get(text) || 0
  if (now - last < windowMs) return
  recentToasts.set(text, now)
  // 清理过期记录，避免长期运行后 Map 增长
  if (recentToasts.size > 40) {
    for (const [key, ts] of recentToasts.entries()) {
      if (now - ts > 60000) recentToasts.delete(key)
    }
  }
  ElMessage({
    message: text,
    type,
    duration: options.duration ?? 3200,
    showClose: true,
    grouping: true
  })
}

/** 供事件回调 / 轮询 / 手动操作复用的统一提示入口；取消类错误静默。 */
export function notifyError(error, options = {}) {
  const info = normalizeError(error, options.fallback)
  if (!info.isCanceled && !options.silent) {
    showErrorOnce(info.message, options.type || 'error', options)
  }
  return info
}
