// 版本号在构建时由 vite.config.js 注入（来源：项目根 VERSION）
export const APP_VERSION =
  typeof __APP_VERSION__ !== 'undefined' ? __APP_VERSION__ : '0.0.0'

export default APP_VERSION
