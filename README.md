<div align="center">

<img src="docs/assets/preview/overview.webp" alt="AUTOXXT 数据总览" width="880" />

<h1>AUTOXXT</h1>

<p><strong>把重复的作业，交给 AI 认真完成。</strong></p>

<p>学习通（超星）作业 AI 自动代做与报告系统 · <strong>开源基础版</strong></p>

<p>
  <img src="https://img.shields.io/badge/版本-001.261223.013-6366f1?style=for-the-badge" alt="版本" />
  <img src="https://img.shields.io/badge/许可-AGPL--3.0--or--later-10b981?style=for-the-badge" alt="许可" />
  <img src="https://img.shields.io/badge/前端-Vue%203%20%2B%20Vite-42b883?style=for-the-badge" alt="前端" />
  <img src="https://img.shields.io/badge/后端-FastAPI-009688?style=for-the-badge" alt="后端" />
  <img src="https://img.shields.io/badge/开源版-基础 AI 做题-8b5cf6?style=for-the-badge" alt="开源版" />
</p>

<p>
  <a href="#-项目亮点">项目亮点</a> ·
  <a href="#-项目预览">项目预览</a> ·
  <a href="#-快速开始">快速开始</a> ·
  <a href="#-配置说明">配置说明</a> ·
  <a href="#-版本管理">版本管理</a> ·
  <a href="#-隐私与数据">隐私与数据</a>
</p>

</div>

> [!NOTE]
> 开源基础版采用 **AGPL-3.0-or-later** 许可，只保留基础 AI 做题、报告生成、人工审核、提交、Token 统计与多账号能力。闭源完整版中的 AI 风险审查、风险审计、管理后台等能力不在本分支中。

---

## ✨ 项目亮点

| | |
| :--- | :--- |
| 🧠 **基础 AI 做题** | 在线题逐题作答，展示思考过程、答案与解析；支持模板 / 实验报告与提交文件生成 |
| 📄 **报告与交付文件** | 自动生成独立作答报告，支持文件下载、在线预览与人工审核 |
| 🛡️ **人工审核，可控提交** | 通过并提交 / 驳回并重做；可选自动提交开关（默认关闭，推荐人工确认） |
| 👤 **多账号隔离** | 按学习通 `uid` 隔离作业、任务、报告、档案、模板与 Token 数据；支持历史账号快捷切换 |
| 📚 **资料与模板** | 上传 DOCX / PDF / TXT 等模板、示例和参考资料，自动抽取内容供 AI 参考 |
| 📊 **数据总览** | 作业、任务、报告、通知与当前账号 AI Token 用量一目了然 |
| 🔎 **信息透明** | 展示实际生效的 AI 服务商、模型、接口协议、地址与 API 密钥配置状态（密钥不回显） |
| 📜 **协议与隐私** | 用户协议与数据存储条款、开发阶段题目数据结构存档说明、协议确认与版本化更新 |
| 🗞️ **更新日志** | 左下角入口与版本时间线弹窗，按日期和类型查看更新记录 |
| 🎨 **多主题界面** | Vue 3 + Element Plus，内置亮色 / 暗色主题与响应式桌面 / 移动端布局 |

---

## 📸 项目预览

> 以下截图由独立临时数据库与**虚构演示数据**生成（示例同学 / 示例大学 / 示例课程），不包含真实账号或真实课程数据。

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/preview/login.webp" alt="登录页" /><br />
      <sub><b>登录页</b> · 扫码 / 密码 / 历史账号快捷登录与协议确认</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/preview/assignments.webp" alt="作业列表" /><br />
      <sub><b>作业列表</b> · 课程、状态、截止时间筛选与一键代做</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/preview/settings.webp" alt="系统设置" /><br />
      <sub><b>系统设置</b> · 实际 AI 服务接入、协议入口与关于应用</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/preview/update-log.webp" alt="更新日志" /><br />
      <sub><b>更新日志</b> · 版本时间线、日期切换与分类更新记录</sub>
    </td>
  </tr>
</table>

---

## 🏗️ 技术架构

```mermaid
flowchart LR
    U["浏览器 / Vue 3"] <-->|REST API| B["FastAPI 后端"]
    B --> DB[("SQLite / MySQL / PostgreSQL")]
    B -. 可选缓存 .-> R[("Redis")]
    B <-->|OpenAI 兼容接口| AI["AI 模型服务"]
    B -->|读取 / 写入| FS[("本地数据目录 data-os")]
```

| 层级 | 技术 |
| :--- | :--- |
| 前端 | Vue 3 · Element Plus · Vite · Pinia · Vue Router · Axios |
| 后端 | Python 3.10+ · FastAPI · SQLAlchemy · Pydantic |
| 数据存储 | SQLite（默认）· MySQL · PostgreSQL · 可选 Redis |
| 文档与预览 | DOCX / PDF / TXT 解析、报告生成、文件预览 |
| 开源许可 | AGPL-3.0-or-later |

---

## 🚀 快速开始

### 1. 准备环境

- Python 3.10+
- Node.js 18+
- [Poetry](https://python-poetry.org/)（或使用现有虚拟环境安装 `backend/pyproject.toml` 中的依赖）

### 2. 启动后端

```bash
cd backend
poetry install
cp .env.example .env
```

编辑 `backend/.env`，至少配置 AI 服务：

```env
AI_PROVIDER=openai_compatible
AI_API_KEY=你的模型APIKey
AI_BASE_URL=https://api.deepseek.com
AI_MODEL=deepseek-chat
CHAOXING_MOCK=false
SUBMIT_ENABLED=false
```

启动服务：

```bash
poetry run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

默认使用本地 SQLite：

```text
backend/data-os/autoxxt.db
```

> 仅做本地联调时可设置 `CHAOXING_MOCK=true`；使用真实学习通账号时设置为 `false`。验证阶段建议保持 `SUBMIT_ENABLED=false`。

### 3. 启动前端

```bash
cd frontend
npm install
npm run dev
```

打开 `http://127.0.0.1:5173/`。

### 4. 常见启动问题

- **本地没有 MySQL / Redis**：保持 `DATABASE_URL`、`REDIS_URL` 留空即可直接使用 SQLite。
- **修改 AI 配置后页面没变化**：AI 配置在**后端启动时**读取，修改 `backend/.env` 后请重启后端。
- **浏览器仍显示旧数据**：点击页面刷新，或在系统设置中使用刷新控件。

---

## 📁 项目结构

<details>
<summary>点击展开目录</summary>

```text
.github/
  ISSUE_TEMPLATE/            # Bug / 功能 / 使用问题 Issue 表单
backend/
  app/
    api/                     # 认证、作业、通知、报告、设置、用量、更新日志等路由
    content/update_log.json  # 更新日志内容
    core/                    # 配置、品牌、数据库、存储、版本、OpenAPI
    models/                  # Pydantic schemas + SQLAlchemy 模型
    services/                # 学习通客户端、AI 做题、报告、模板、提交、缓存、更新日志
  static/docs/               # Swagger / ReDoc 静态资源
  tests/                     # 后端测试（全部使用虚构占位数据）
frontend/
  src/
    api/                     # REST API 封装
    components/              # 协议弹窗、更新日志弹窗、文件预览等
    content/legal.js         # 用户协议与数据存储条款
    router/ store/ styles/ utils/
    views/                   # 登录、总览、作业、通知、报告、设置、模拟个人
scripts/
  bump_version.py            # 版本递增
  sync_version.py            # 同步版本到工程清单
docs/assets/preview/         # README 预览截图（虚构演示数据）
AGENT.md                     # 开发代理与贡献规范
CHANGELOG.md                 # 版本变更记录
VERSION                      # 版本唯一来源
```

</details>

---

## ⚙️ 配置说明

完整模板见 [`backend/.env.example`](backend/.env.example)。真实 `backend/.env` 已被 Git 忽略，请勿提交任何密钥、Cookie、Token 或个人资料。

| 配置项 | 说明 |
| :--- | :--- |
| `DATA_DIR` | 数据目录，默认 `data-os`；SQLite 数据库、上传文件与报告存放在此 |
| `DATABASE_URL` | 留空使用 SQLite；可配置 MySQL / PostgreSQL |
| `REDIS_URL` | 可选 Redis 缓存；留空直接读写数据库 |
| `AI_PROVIDER` | `mock` 本地模拟，或 `openai_compatible` |
| `AI_BASE_URL` / `AI_MODEL` / `AI_API_KEY` | AI 接口地址、模型 ID、密钥 |
| `CHAOXING_MOCK` | `true` 模拟学习通数据，`false` 使用真实账号 |
| `SUBMIT_ENABLED` | 是否允许真正提交到学习通 |
| `AUTO_SUBMIT_DEFAULT` | 默认自动提交开关（推荐关闭） |
| `STUDENT_ID` / `STUDENT_NAME` | 报告默认姓名 / 学号，默认留空；推荐在「模拟个人」中按账号填写 |
| `APP_NAME` / `APP_SUBTITLE` / `APP_DESCRIPTION` | 应用名称、副标题、描述 |
| `APP_FAVICON` / `APP_DOCS_FAVICON` | 主界面与 API 文档图标 |

### 品牌配置

品牌配置统一来自 `backend/.env` 的 `APP_*` 环境变量，进程环境变量优先；**不再使用根目录 `branding.json`**。

### AI 服务展示

「系统设置 → AI 服务接入」展示后端实际生效的 AI 配置：

```text
服务商 / 模型名称 / 模型 ID / 接入协议 / 接口地址 / API 密钥是否已配置
```

API 密钥只显示配置状态，明文永远不会返回前端或写入日志。

---

## 🧭 版本管理

版本号唯一来源为根目录 [`VERSION`](VERSION)，格式：

```text
正式版序号.最后修改日期.当天修改次数
001       .261223     .013
```

- `001`：正式版序号（当前为第一个正式版）
- `261223`：最后修改日期 `YYMMDD`（2026-12-23）
- `013`：当天第 13 次修改；同日 +1，跨日归 `001`

```bash
python scripts/bump_version.py                 # 按今天日期递增
python scripts/bump_version.py --date 2026-12-23
python scripts/bump_version.py --main 002      # 发布下一个正式版时使用
python scripts/sync_version.py                 # 只同步 VERSION 到工程清单
```

`bump_version.py` 会同步更新 `VERSION`、`backend/pyproject.toml`、`frontend/package.json`，若本地存在 `frontend/package-lock.json` 也会同步版本字段（锁文件不提交）。

每次版本变更请同步更新：

```text
CHANGELOG.md
backend/app/content/update_log.json
README.md 中的当前版本号 / 徽章
```

---

## 🔐 隐私与数据

- 仓库内的测试姓名、学号、UID、学校、课程标识等均为**虚构占位数据**
- 后端默认学生姓名 / 学号为空，真实资料仅通过「模拟个人」档案或本地环境变量提供
- 禁止提交 `.env`、`backend/data-os/`、Cookie、Token、API Key 等真实运行数据
- 左下角「服务状态」卡片可随时查看《用户协议》《数据存储条款》与《更新日志》
- 《数据存储条款》已明确说明：开发阶段为优化用户体验，服务器可能会对未见过的题目数据结构进行存档，用于后续针对性优化，并说明存档范围、用途、第三方服务、保存期限、删除方式与用户权利
- 协议正文：`frontend/src/content/legal.js`；修改条款时同步递增 `LEGAL_VERSION`
- 安全与隐私规范详见 [`AGENT.md`](AGENT.md)

### 仓库约定

以下内容不提交到 Git：

```text
backend/.env 与所有 .env.*（.env.example 除外）
backend/data-os/、backend/data-cs/、backend/data/
backend/.venv/、.poetry-cache/、.pytest_cache/、.runtime/、.tmp-shots/
backend/poetry.lock
frontend/node_modules/、frontend/dist/、.vite/、package-lock.json / yarn.lock / pnpm-lock.yaml
branding.json、deploy/、saved_exams/、.dsh/、.tmp-work/
```

---

## 🧪 测试

```bash
cd backend
python -m pytest -q
```

前端构建：

```bash
cd frontend
npm run build
```

测试与示例中禁止写入真实个人信息；提交前建议检查：

```bash
git status --short
```

---

## 👥 贡献者

> GitHub 自动统计的 Contributors 仅包含已关联 GitHub 账号的提交作者；DSH 没有独立 GitHub 账号，因此通过本区域展示。

| 贡献者 | 贡献 |
| :--- | :--- |
| **Shadow403** | 项目发起、维护与发布 |
| **DSH（DeepSeek Harness）** | AI 开发协作：功能实现、重构、文档与测试支持 |

DSH 是参与本项目开发的 AI 编程代理，不持有本仓库的 GitHub 账号，不代表 GitHub 自动统计的 Contributors 身份。

---

## 🤝 参与贡献与问题反馈

- 提交前请先搜索已有 Issue
- 使用 `.github/ISSUE_TEMPLATE/` 中的 Issue 表单：
  - 🐛 问题反馈 / Bug 报告
  - ✨ 功能建议
  - ❓ 使用与配置问题
- Issue、日志、截图中请移除 API Key、Cookie、Token、密码、学号等敏感信息
- 开发规则、目录职责、隐私要求与验证流程见 [`AGENT.md`](AGENT.md)
- 更新记录见 [`CHANGELOG.md`](CHANGELOG.md)，应用内左下角「更新日志」可查看版本时间线

---

## 📄 许可

本项目采用双许可：

- **开源基础版**：AGPL-3.0-or-later（GNU Affero General Public License v3.0 or later），完整文本见 [`LICENSE`](LICENSE)
- **闭源完整版**：商业许可（Commercial License），详见闭源完整版
