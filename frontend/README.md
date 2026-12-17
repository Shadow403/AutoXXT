# 学习通 AI 自动代做程序 —— 前端

基于 Vue 3 + Element Plus + Vite + Pinia + Vue Router 的模块化前端。

## 目录说明

```
frontend/
├── index.html
├── vite.config.js          # 构建配置（从根 VERSION 注入版本号，/api 代理）
├── package.json            # 版本由根 VERSION 同步
└── src/
    ├── main.js             # 应用入口
    ├── App.vue             # 布局（侧边栏 + 顶栏）
    ├── router/             # 路由
    ├── store/              # Pinia 状态（user / task）
    ├── api/                # Axios 接口封装（request/auth/course/assignment/report/setting）
    ├── views/              # 页面（Login/Dashboard/Reports/Settings）
    ├── components/         # 通用组件（StatusTag 等）
    ├── utils/              # 工具（版本号等）
    └── styles/             # 全局样式
```

## 启动

```bash
npm install
npm run dev        # http://127.0.0.1:5173（/api 已代理到后端 8000）
npm run build      # 生产构建，产物在 dist/
```
