import request from './request'

export const listReports = (options = {}) =>
  request.get('/reports', { silentError: Boolean(options.silentError) })

export const getReport = (reportId, options = {}) =>
  request.get(`/reports/${reportId}`, { silentError: Boolean(options.silentError) })

export const getReportMarkdown = (reportId) =>
  request.get(`/reports/${reportId}/markdown`)

// 下载实验报告 docx（后端返回文件流）
export const downloadReportDocx = (reportId) =>
  request.get(`/reports/${reportId}/docx`, { responseType: 'blob' })

// 获取 docx 在线预览的 HTML 字符串（用于 iframe srcdoc）
// source=0 预览完成后文件，source=1 预览原始模板源文件
export const getReportPreviewHtml = (reportId, source = 0) =>
  request.get(`/reports/${reportId}/preview`, { params: { source } })

// 下载 AI 按提交形式要求生成的交付文件（PDF/DOCX 等）
export const downloadSubmissionFile = (reportId, index) =>
  request.get(`/reports/${reportId}/submission-files/${index}/download`, {
    responseType: 'blob'
  })

// 在线预览提交文件：PDF/图片用 blob，DOCX/TXT/MD/HTML 用 HTML 文本
export const getSubmissionFilePreview = (reportId, index, responseType = 'text') =>
  request.get(`/reports/${reportId}/submission-files/${index}/preview`, {
    responseType,
    timeout: 120000
  })
