import request from './request'

export const getSettings = (options = {}) =>
  request.get('/settings', { silentError: Boolean(options.silentError) })

export const updateSettings = (autoSubmit) =>
  request.put('/settings', { auto_submit: autoSubmit })

// 原 /health 与 /api/version 已合并为 /api/status：返回在线人数、运行时间、版本等服务器数据
export const getServerStatus = (options = {}) =>
  request.get('/status', { silentError: Boolean(options.silentError) })

// 应用品牌信息：名称 / 副标题 / 描述 / 版本 / favicon（后端从 branding.json + VERSION 解析）
export const getAppInfo = (options = {}) =>
  request.get('/app-info', { silentError: Boolean(options.silentError) })

// 兼容旧调用：从服务器状态中取版本号
export const getVersion = async () => {
  const status = await getServerStatus()
  return { version: status?.version || '' }
}

export const getStorageInfo = (options = {}) =>
  request.get('/settings/storage', { silentError: Boolean(options.silentError) })

// 当前账号 AI Token 消耗汇总（累计/今日/按用途/按模型）
export const getUsageSummary = (options = {}) =>
  request.get('/usage/summary', { silentError: Boolean(options.silentError) })
