# 更新日志

本文件记录开源基础版的重要变更。更细的界面更新内容同步维护在 `backend/app/content/update_log.json`，可在应用左下角「更新日志」中查看。

## 001.261223.009 — 2026-12-23

### 文档

- 全面更新 README：功能、项目结构、快速开始、配置说明、品牌配置、隐私约定、版本管理、协议条款、更新日志、测试与仓库约定
- 重写 CHANGELOG，补齐开源版版本记录
- 新增 `AGENT.md`：面向开发与 AI 协作代理的项目结构、提交规范、版本规则、隐私要求和验证流程

## 001.261223.008 — 2026-12-23

### 隐私与安全

- 测试文件与项目代码中的真实姓名、学号、UID、学校名称等个人信息全部替换为虚构占位数据
- `settings.py` 的默认学生姓名、学号改为空，不再内置真实个人信息；由「模拟个人」档案或 `STUDENT_ID` / `STUDENT_NAME` 环境变量提供
- `.env.example` 增加空的 `STUDENT_ID`、`STUDENT_NAME` 占位配置
- 重写 `opensource` 分支历史提交，清除历史提交文件中的敏感个人信息
- README 与更新日志补充隐私和测试数据说明

## 001.261223.007 — 2026-12-23

### 仓库清理

- 移除根目录 `branding.json`，品牌配置统一迁移到 `backend/.env` 的 `APP_*` 环境变量
- 删除闭源版残留目录 `deploy/`、`saved_exams/`，并加入 `.gitignore`
- `backend/poetry.lock`、`frontend/package-lock.json` 从 Git 取消跟踪并加入 `.gitignore`；本地保留用于安装依赖
- `.gitignore` 继续忽略 `backend/.venv/`、`node_modules/`、`.poetry-cache/`、`.pytest_cache/`、`.runtime/`、`.tmp-shots/`、`.tmp-work/`、`dist/` 等缓存和依赖目录
- 更新日志内容同步记录本次仓库清理

### 品牌配置

- `backend/app/core/branding.py` 改为读取 `backend/.env` 与进程环境变量（进程环境变量优先），不再读取 `branding.json`
- `.env.example` 增加 `APP_NAME`、`APP_SUBTITLE`、`APP_DESCRIPTION`、`APP_FAVICON`、`APP_DOCS_FAVICON` 品牌配置模板
- 更新相关注释与品牌测试

## 001.261223.006 — 2026-12-23

### GitHub

- 新增 `.github/ISSUE_TEMPLATE/` 问题反馈模板
- 新增 Bug 报告、功能建议、使用与配置问题三个 Issue 表单
- 新增 `config.yml`，提供 README 与更新日志入口
- 模板要求提交前搜索已有 Issue，并提醒移除 API Key、Cookie、Token、密码等敏感信息

## 001.261223.005 — 2026-12-23

### 更新日志

- 新增后端更新日志服务与公开接口 `GET /api/updates`
- 新增 `backend/app/content/update_log.json` 更新记录
- 左下角服务状态卡片新增「更新日志」入口
- 新增版本更新记录弹窗：版本时间线、按日期切换、按更新类型分组展示

## 001.261223.004 — 2026-12-23

### 样式与体验

- 《用户协议》《数据存储条款》入口移入「关于应用」展示面板内部
- 左下角协议与更新日志入口移入服务状态卡片内部
- 左右卡片保持等高、等宽与底边对齐

## 001.261223.003 — 2026-12-23

### 样式与体验

- 「关于应用」卡片底部新增用户协议与数据存储条款入口
- 调整左右两列卡片为等高布局，展示区自动填满剩余空间
- 设置页顶部摘要的当前 AI 模型改为展示实际模型名称与服务商

## 001.261223.002 — 2026-12-23

### 新功能

- AI 服务接入展示实际生效配置：服务商、模型名称、模型 ID、接入协议、接口地址与 API 密钥配置状态
- 当前 DeepSeek V4 Flash 显示为「DeepSeek V4 Flash（deepseek-flash）」；API 密钥仅显示是否已配置，不回显明文
- 新增《用户协议》与《数据存储条款》
- 登录页增加协议入口、同意复选框和开发阶段题目数据结构存档提示；未同意时拦截登录
- 登录后左下角服务状态卡片与「关于应用」卡片增加协议入口
- 协议正文明确开发阶段为优化用户体验，服务器可能会对未见过的题目数据结构进行存档，用于后续针对性优化

## 001.261223.001 — 2026-12-23

### 配置与维护

- 规范版本号格式为 `正式版序号.最后修改日期.当天修改次数`，当前首个正式版为 `001`
- 新增 `scripts/bump_version.py` 自动递增版本
- 更新 `scripts/sync_version.py`，同步 `VERSION`、`backend/pyproject.toml`、`frontend/package.json` 及本地存在的 `frontend/package-lock.json`
- 补充版本格式与递增规则测试

## 20261216.101.001 — 2026-12-16

### 初始版本

- 学习通扫码 / 密码登录、同浏览器历史账号切换
- 多用户数据按学习通账号 UID 隔离
- 作业 / 通知同步、模板与附件上传解析
- 基础 AI 做题：逐题作答、模板 / 实验报告生成、提交文件生成
- 报告生成与下载 / 预览、人工审核通过 / 驳回、可选自动提交
- 数据总览与当前账号 AI Token 用量统计
- SQLite / MySQL / PostgreSQL 存储支持，可选 Redis 缓存
- 多主题界面（亮色 / 暗色）
