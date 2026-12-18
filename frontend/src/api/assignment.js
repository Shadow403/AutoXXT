import request from './request'

// 作业列表（可按课程过滤；refresh=true 时强制远端刷新）
export const listAssignments = (options = {}) =>
  request.get('/assignments', {
    params: {
      course_id: options.courseId || undefined,
      refresh: options.refresh ? true : undefined
    },
    silentError: Boolean(options.silentError)
  })

// 查看作业详情（题目列表；refresh=true 时强制远端刷新）
export const getAssignmentDetail = (assignmentId, options = {}) =>
  request.get(`/assignments/${assignmentId}/detail`, {
    params: { refresh: options.refresh ? true : undefined },
    silentError: Boolean(options.silentError)
  })

// 读取已提交作业的学习通成绩、逐题批阅情况与审批进度
export const getAssignmentGrade = (assignmentId, options = {}) =>
  request.get(`/assignments/${assignmentId}/grade`, {
    silentError: Boolean(options.silentError)
  })

// ---- 作业模板/示例文件（AI 代写前上传）----
export const listAssignmentTemplates = (assignmentId, options = {}) =>
  request.get(`/assignments/${assignmentId}/templates`, {
    silentError: Boolean(options.silentError)
  })

export const uploadAssignmentTemplate = (assignmentId, file) => {
  const form = new FormData()
  form.append('file', file)
  return request.post(`/assignments/${assignmentId}/templates`, form, {
    timeout: 120000
  })
}

export const downloadAssignmentTemplate = (assignmentId, templateId) =>
  request.get(`/assignments/${assignmentId}/templates/${templateId}/download`, {
    responseType: 'blob'
  })

export const getAssignmentTemplatePreview = (
  assignmentId,
  templateId,
  responseType = 'text'
) =>
  request.get(`/assignments/${assignmentId}/templates/${templateId}/preview`, {
    responseType,
    timeout: 120000
  })

export const deleteAssignmentTemplate = (assignmentId, templateId) =>
  request.delete(`/assignments/${assignmentId}/templates/${templateId}`)

// 把学习通附件加入资料库，role: template（模板）/ example（示例）/ reference（参考资料）
export const addAttachmentToTemplates = (assignmentId, payload) =>
  request.post(`/assignments/${assignmentId}/templates/from-attachment`, payload, {
    timeout: 120000
  })

// 修改已上传资料/附件的用途：template / example / reference
export const updateAssignmentTemplateRole = (assignmentId, templateId, role) =>
  request.patch(`/assignments/${assignmentId}/templates/${templateId}`, { role })

// 下载附件（后端代理，返回 blob）
export const downloadAttachment = (objectid) =>
  request.get(`/attachments/${objectid}/download`, { responseType: 'blob' })

// 在线预览学习通附件（后端统一转换 PDF / 图片，返回 blob）
export const getAttachmentPreview = (objectid, filename = '') =>
  request.get(`/attachments/${objectid}/preview`, {
    responseType: 'blob',
    timeout: 120000,
    params: { filename: filename || undefined }
  })

// 发起 AI 代做任务
export const runAssignment = (assignmentId, autoSubmit = null) =>
  request.post('/assignments/run', {
    assignment_id: assignmentId,
    auto_submit: autoSubmit
  })

// 任务列表
export const listTasks = (options = {}) =>
  request.get('/tasks', { silentError: Boolean(options.silentError) })

// 任务详情
export const getTask = (taskId, options = {}) =>
  request.get(`/tasks/${taskId}`, { silentError: Boolean(options.silentError) })

// 审核：approve / reject
export const reviewTask = (taskId, action) =>
  request.post(`/tasks/${taskId}/review`, { action })

// 手动提交
export const submitTask = (taskId) => request.post(`/submit/${taskId}`)
