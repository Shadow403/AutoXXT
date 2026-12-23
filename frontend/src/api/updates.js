import request from './request'

// 更新日志：开源版仅返回公开更新记录
export const getUpdateLogs = (options = {}) =>
  request.get('/updates', { silentError: Boolean(options.silentError) })
