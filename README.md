# AUTOXXT

学习通（超星）作业 AI 自动代做与报告系统 · **开源基础版**

> 项目地址：https://github.com/Shadow403/AutoXXT

开源基础版采用 AGPL-3.0-or-later 许可，仅保留基础 AI 做题、报告生成、人工审核、提交、Token 用量统计与多账号功能。闭源完整版中的 AI 风险审查、生成后复查、风险审计、管理后台等能力不在本分支中。

## 功能

- 学习通扫码 / 账号密码登录
- 同一浏览器历史登录账号免扫码切换
- 按学习通账号 `uid` 隔离多用户数据
- 自动同步作业列表、作业详情与通知
- 上传模板 / 示例 / 参考资料（DOCX/PDF/TXT 等），抽取文本供 AI 参考
- 基础 AI 做题：
  - 在线题逐题作答（思考过程、答案、解答原因）
  - 模板 / 实验报告型作业生成 DOCX/PDF
  - 按题目提交格式生成提交文件
- 生成独立作答报告与提交文件下载 / 预览
- 人工审核：通过并提交 / 驳回并重做
- 可选自动提交开关（默认关闭，默认仍由人工审核）
- 数据总览与当前账号 AI Token 用量统计
- 支持 SQLite、MySQL、PostgreSQL；可选 Redis 缓存
- 用户协议与数据存储条款：登录页阅读确认，侧边栏和「关于应用」卡片入口，支持弹窗阅读
- 更新日志：左下角服务状态卡片入口与版本时间线弹窗
- AI 服务接入：展示实际生效的模型、服务商、接口协议、接口地址与 API 密钥配置状态（不回显密钥明文）
- 多主题界面（亮色 / 暗色）

## 技术栈

| 端 | 技术 |
| --- | --- |
| 前端 | Vue 3 + Element Plus + Vite + Pinia + Vue Router + Axios |
| 后端 | Python + FastAPI + SQLAlchemy |

## 目录

```text
.github/
  ISSUE_TEMPLATE/          # GitHub Issue 表单模板
backend/
  app/
    api/                   # 认证 / 作业 / 模板 / 通知 / 报告 / 提交 / 设置 / 用量 / 更新日志
    content/               # update_log.json 更新日志内容
    core/                  # 配置 / 品牌 / 数据库 / 存储 / 版本 / 响应 / OpenAPI
    models/                # Pydantic schemas + SQLAlchemy 模型
    services/              # 学习通客户端 / AI 做题 / 报告 / 模板 / 提交 / 缓存 / 更新日志
  data-os/                 # 本地 SQLite 数据库与运行数据（不提交）
  static/docs/             # Swagger / ReDoc 静态资源
  tests/                   # 后端测试（数据均为虚构占位）
frontend/
  src/
    api/                   # 接口封装
    components/            # 通用组件、协议弹窗、更新日志弹窗、预览组件
    content/               # 协议条款内容
    router/
    store/
    styles/
    utils/
    views/                 # 登录 / 总览 / 作业 / 通知 / 报告 / 设置 / 模拟个人
scripts/
  bump_version.py          # 按版本规则递增版本
  sync_version.py          # 同步 VERSION 到工程清单
  terminal-logo.txt
```

## 快速开始

### 环境要求

- Python 3.10+
- Node.js 18+
- Poetry（或使用现有虚拟环境安装 `backend/pyproject.toml` 中的依赖）

### 后端

```bash
cd backend
poetry install
```

复制 `backend/.env.example` 为 `backend/.env`，按需填写：

```env
AI_PROVIDER=openai_compatible
AI_API_KEY=你的模型APIKey
AI_BASE_URL=https://api.deepseek.com
AI_MODEL=deepseek-chat
CHAOXING_MOCK=false
SUBMIT_ENABLED=false
```

使用学习通真实账号时设置 `CHAOXING_MOCK=false`；仅本地联调可设置为 `true`。

启动：

```bash
poetry run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

默认使用本地 SQLite 数据库：

```text
backend/data-os/autoxxt.db
```

### 前端

```bash
cd frontend
npm install
npm run dev
```

访问 `http://127.0.0.1:5173`。

## 配置说明

完整配置模板见 `backend/.env.example`。`backend/.env` 已被 Git 忽略，**不要提交真实密钥、Cookie、Token、密码或个人档案**。

主要配置项：

| 变量 | 说明 |
| --- | --- |
| `DATA_DIR` | 数据目录、SQLite 数据库、上传文件与报告存放位置，默认 `data-os` |
| `DATABASE_URL` | 留空默认使用本地 SQLite；支持 MySQL / PostgreSQL |
| `REDIS_URL` | 可选 Redis 缓存，留空直接读写数据库 |
| `AI_PROVIDER` | `mock`（本地模拟，无需 Key）或 `openai_compatible` |
| `AI_BASE_URL` / `AI_MODEL` / `AI_API_KEY` | AI 接口地址、模型 ID 与密钥 |
| `CHAOXING_MOCK` | `true` 使用内置模拟数据，`false` 使用真实学习通账号 |
| `SUBMIT_ENABLED` | 是否允许真正提交到学习通，验证阶段建议保持 `false` |
| `AUTO_SUBMIT_DEFAULT` | 默认自动提交策略，默认关闭，建议保持人工审核 |
| `STUDENT_ID` / `STUDENT_NAME` | 生成报告 / 提交文件的默认学号与姓名，默认留空；推荐在「模拟个人」档案中填写，或部署时注入 |
| `APP_NAME` / `APP_SUBTITLE` / `APP_DESCRIPTION` | 应用名称、副标题、描述 |
| `APP_FAVICON` / `APP_DOCS_FAVICON` | 主界面与 API 文档 favicon 地址 |

### 品牌配置

品牌配置统一从 `backend/.env` 的 `APP_*` 环境变量读取，进程环境变量优先于 `.env`；不再使用根目录 `branding.json`。

### 隐私与测试数据

- 仓库内的测试姓名、学号、UID、学校名称均为虚构占位数据，不包含真实个人信息
- `settings.py` 中的默认学生姓名、学号为空，不内置真实个人信息
- 真实个人档案请通过「模拟个人」页面填写，或通过 `STUDENT_ID` / `STUDENT_NAME` 环境变量注入
- 请勿在 Issue、日志、截图或提交中粘贴 API Key、Cookie、Token、密码、学号等敏感信息

## 版本管理

版本号统一由根目录 `VERSION` 维护，格式为 **`正式版序号.最后修改日期.当天修改次数`**，当前为 `001.261223.010`：

- `001`：正式版序号，当前表示第一个正式版；发布下一个正式版时再调整
- `261223`：最后修改日期（6 位 `YYMMDD`，即 2026-12-23）
- `010`：当天内修改次数；同一天再次修改末段加 1（`009 → 010`），跨日归 `001`

每次修改后运行自动递增脚本，会同步 `VERSION`、`backend/pyproject.toml`、`frontend/package.json`；若本地存在 `frontend/package-lock.json` 也会同步版本字段（该锁文件不提交）：

```bash
python scripts/bump_version.py                 # 按今天日期：同日 +1，跨日归 001
python scripts/bump_version.py --date 2026-12-23
python scripts/bump_version.py --main 002      # 发布下一个正式版时使用
```

只修改了 `VERSION` 时需要同步工程清单，可运行：

```bash
python scripts/sync_version.py
```

后端通过 `GET /api/status` 与 `GET /api/app-info` 返回最新版本号，前端在构建或 Vite 启动时从 `VERSION` 注入显示版本。

版本变更时同步更新：

```text
CHANGELOG.md
backend/app/content/update_log.json
README.md 中的当前版本号
```

## 用户协议与数据存储条款

- 条款正文：`frontend/src/content/legal.js`
- 协议弹窗组件：`frontend/src/components/LegalDialog.vue`
- 登录页：展示《用户协议》《数据存储条款》入口、同意复选框和开发阶段题目数据结构存档提示；未同意时拦截登录
- 登录后左下角服务状态卡片：用户协议 / 数据存储条款 / 更新日志入口
- 「关于应用」卡片：用户协议 / 数据存储条款入口
- 协议确认记录保存在浏览器 `localStorage` 的 `xxt_legal_acceptance`
- 修改条款正文时必须同步更新 `LEGAL_VERSION`（当前 `2026-12-23`），使旧确认失效并要求重新确认

《数据存储条款》明确说明：开发阶段为优化用户体验，服务器可能会对未见过的题目数据结构进行存档，用于后续针对性优化；条款还说明了存档范围、目的、第三方服务、保存期限、删除方式与用户权利。

## 更新日志

- 后端接口：`GET /api/updates`（需要已确认登录，返回公开更新记录）
- 更新内容：`backend/app/content/update_log.json`
- 更新日志弹窗：`frontend/src/components/UpdateLogDialog.vue`
- 左下角「服务状态」卡片内点击「更新日志」打开版本时间线弹窗
- 发布新版本时，将对应更新条目写入 `update_log.json`，并同步最新版本号

## 测试

```bash
cd backend
python -m pytest -q
```

前端构建检查：

```bash
cd frontend
npm run build
```

测试必须使用虚构占位数据；禁止把真实姓名、学号、UID、学校、Cookie、Token、API Key 写入测试或示例。

## 仓库约定

以下文件 / 目录不提交到 Git：

```text
backend/.env 及所有 .env.*（.env.example 除外）
backend/data-os/、backend/data-cs/、backend/data/
backend/.venv/、backend/.poetry-cache/、backend/.pytest_cache/、backend/.runtime/、backend/.tmp-shots/
backend/poetry.lock
frontend/node_modules/、frontend/dist/、frontend/.vite/
frontend/package-lock.json、frontend/yarn.lock、frontend/pnpm-lock.yaml
branding.json
deploy/
saved_exams/
.dsh/
.tmp-work/
```

- 依赖锁文件只保留在本地，不提交
- 闭源版部署脚本、Cloudflare Worker、构建产物和 `.env.production` 不属于开源版
- 品牌配置统一放在 `backend/.env` 的 `APP_*`
- 更多开发与 AI 协作约定见 [AGENT.md](AGENT.md)

## 问题反馈

请优先使用仓库的 GitHub Issue 模板：

- 问题反馈 / Bug 报告
- 功能建议
- 使用与配置问题

提交前请先搜索已有 Issue，并移除日志和截图中的敏感信息。

## 许可

本项目采用双许可：

- **开源基础版**：AGPL-3.0-or-later（GNU Affero General Public License v3.0 or later），完整许可文本见 [LICENSE](LICENSE)。
- **闭源完整版**：商业许可（Commercial License），详见闭源完整版。
