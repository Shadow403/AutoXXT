import request from './request'

// 创建二维码登录会话
export const createQr = () =>
  request.post('/auth/qr/create', {}, { silentError: true })

// 查询扫码状态
export const pollQr = (sessionId) =>
  request.post('/auth/qr/status', { session_id: sessionId }, { silentError: true })

// 账号密码登录
export const passwordLogin = (username, password) =>
  request.post('/auth/password', { username, password })

// 获取当前用户信息
export const getProfile = () => request.get('/auth/profile')

// 获取当前账号的学习通头像（后端代理图片字节，避免 CDN Referer 校验导致 403）
export const getAvatarBlob = () =>
  request.get('/auth/avatar', { responseType: 'blob', silentError: true })

// 历史账号免扫码恢复/切换登录（校验服务端会话与学习通凭证是否仍有效）
export const restoreLogin = (token) =>
  request.post('/auth/restore', { token }, { silentError: true })
