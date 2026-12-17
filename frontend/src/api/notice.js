import request from './request'

// 收件箱通知列表（refresh=true 时强制远端刷新）
export const listNotices = (options = {}) =>
  request.get('/notices', {
    params: { refresh: options.refresh ? true : undefined },
    silentError: Boolean(options.silentError)
  })

// 标记通知已读（打开详情或执行操作时调用）
export const markNoticeRead = (noticeId) =>
  request.post(`/notices/${noticeId}/read`, { silentError: true })

// 对某条通知发起自动化处理
export const runNotice = (noticeId, autoSubmit = null) =>
  request.post(`/notices/${noticeId}/run`, { auto_submit: autoSubmit })
