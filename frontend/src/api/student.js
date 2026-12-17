import request from './request'

// 读取「模拟个人」档案
export const getStudentProfile = (options = {}) =>
  request.get('/student', { silentError: Boolean(options.silentError) })

// 保存档案（字段 + 自定义提示词）
export const updateStudentProfile = (data) => request.put('/student', data)

// 让 AI 根据档案生成人格提示词
export const generateStudentPrompt = () =>
  request.post('/student/generate-prompt', {}, { timeout: 180000 })

// 从当前学习通登录态同步姓名、学校、UID
export const syncStudentFromChaoxing = () =>
  request.post('/student/sync', {}, { timeout: 60000 })
