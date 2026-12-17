import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'
import fs from 'node:fs'
import path from 'node:path'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
// 从项目根目录读取统一版本号
const root = path.resolve(__dirname, '..')
const version = fs.readFileSync(path.join(root, 'VERSION'), 'utf-8').trim()
// 与后端共用同一份纯 ASCII 项目字符 LOGO
const logoArt = fs.readFileSync(path.join(root, 'scripts', 'terminal-logo.txt'), 'utf-8').trimEnd()

function printStartupLogo() {
  const useAnsi = Boolean(process.stdout.isTTY) && !process.env.NO_COLOR && process.env.TERM !== 'dumb'
  const color = (code, text) => (useAnsi ? `\x1b[${code}m${text}\x1b[0m` : text)
  const backendPort = process.env.BACKEND_PORT || '8000'
  const lines = [
    color('36', logoArt),
    '',
    `${color('1;96', 'AUTOXXT')}  ${color('96', 'AI 作业工作台')}  ${color('90', `v${version}`)}`,
    color('90', '前端 · Vue3 + Vite'),
    `  Web      ${color('94', 'http://127.0.0.1:5173/')}`,
    `  API      ${color('90', `→ http://127.0.0.1:${backendPort}/api`)}`,
    '',
    color('90', '-'.repeat(66)),
    ''
  ]
  process.stdout.write(lines.join('\n'))
}

export default defineConfig(({ command }) => {
  // 仅 dev（serve）在终端打印字符 LOGO；build 保持安静
  if (command === 'serve') printStartupLogo()
  return {
    plugins: [vue()],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url))
      }
    },
    define: {
      __APP_VERSION__: JSON.stringify(version)
    },
    server: {
      host: '127.0.0.1',
      port: 5173,
      // 保留终端中的项目字符 LOGO，避免 Vite 启动清屏把它擦掉
      clearScreen: false,
      proxy: {
        '/api': {
          // 后端端口可通过环境变量 BACKEND_PORT 覆盖（默认 8000）
          target: `http://127.0.0.1:${process.env.BACKEND_PORT || '8000'}`,
          changeOrigin: true
        }
        // API 文档也已迁移到 /api 下：/api/docs、/api/redoc、/api/openapi 统一由上面的 /api 代理
      }
    },
    build: {
      outDir: 'dist'
    }
  }
})
