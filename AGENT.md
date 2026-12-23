# AGENT.md — AUTOXXT 开源版开发代理规范

本文件面向在 AUTOXXT 仓库中工作的开发代理、贡献者与自动化工具。开始修改前请先阅读本文件；更完整的功能与配置说明见 `README.md`，版本历史见 `CHANGELOG.md`。

## 1. 项目定位

- 当前公开维护分支：`opensource`（开源基础版，AGPL-3.0-or-later）
- `main` / `closed-source` 为私有完整版分支，不属于开源仓库内容
- 开源版只保留基础能力：登录、作业 / 通知同步、模板与附件、AI 逐题作答、报告与提交文件、人工审核 / 提交、Token 用量、多账号、用户协议、更新日志
- 禁止把闭源版的风险审查、风险审计、管理后台、Cloudflare Worker、`deploy/` 部署目录、生产 `.env.production` 等内容带入 `opensource` 分支

## 2. 目录与职责

```text
backend/app/api/          FastAPI 路由（认证、作业、通知、报告、设置、用量、更新日志等）
backend/app/core/         配置、数据库、存储、品牌、版本、响应与 OpenAPI
backend/app/models/       Pydantic schemas 与 SQLAlchemy 模型
backend/app/services/     学习通客户端、AI 作答、报告、模板、提交文件、缓存、更新日志服务
backend/app/content/      update_log.json 更新日志数据
backend/tests/            后端测试（必须使用虚构占位数据）
backend/static/docs/      Swagger / ReDoc 静态资源与主题脚本
frontend/src/api/         Axios 接口封装
frontend/src/components/  协议弹窗、更新日志弹窗、文件预览等组件
frontend/src/content/     legal.js 协议条款正文
frontend/src/views/       页面（Login、Dashboard、Reports、Settings 等）
.github/ISSUE_TEMPLATE/   GitHub Issue 表单
scripts/                  版本递增、同步脚本与终端 LOGO
```

## 3. 必须遵守的隐私规则

1. 禁止在项目代码、测试、文档、示例、Issue 模板中写入真实姓名、学号、UID、学校、班级、手机号、邮箱、Cookie、Token、密码、API Key 或个人档案。
2. 测试统一使用虚构占位数据，例如：

   ```text
   姓名：测试学生 / 测试用户乙
   学号：202600000001
   UID：900000001 / 900000002
   学校：示例大学
   ```

3. `backend/app/core/settings.py` 的 `student_id` / `student_name` 默认值必须保持为空，不内置真实个人信息。
4. 真实个人资料仅允许存在被 Git 忽略的本地环境：
   - `backend/.env` 的 `STUDENT_ID` / `STUDENT_NAME`
   - `backend/data-os/` 运行时数据库与「模拟个人」档案
5. `.env`、`.env.*`（`.env.example` 除外）、`data-os/`、`data-cs/`、`.dsh/` 均被忽略，禁止强制加入 Git。
6. `.dsh/backups/opensource_before_privacy_history_rewrite.bundle` 是重写前历史备份，包含旧的未脱敏历史；不要把它恢复到任何分支，也不要提交到仓库。
7. 更新日志、协议文本与 README 中不要复述真实个人信息或真实密钥；示例只写占位值。

## 4. 配置与品牌

- 配置模板：`backend/.env.example`；本地真实配置：`backend/.env`（不提交）
- 品牌配置已经从 `branding.json` 迁移到 `backend/.env` 的 `APP_*`，**禁止重新创建或使用根目录 `branding.json`**
- 品牌读取逻辑：`backend/app/core/branding.py`，通过 `dotenv_values(backend/.env)` + 进程环境变量覆盖；进程环境变量优先
- 品牌配置项：

  ```env
  APP_NAME="AUTOXXT"
  APP_SUBTITLE="AI 作业工作台"
  APP_DESCRIPTION="学习通作业 AI 自动代做与报告系统"
  APP_FAVICON="/api/docs/static/app-favicon.svg"
  APP_DOCS_FAVICON="/api/docs/static/favicon.svg"
  ```

- 默认数据目录：`backend/data-os/`；默认 SQLite：`backend/data-os/autoxxt.db`
- `.env.example` 中不要写任何真实密钥；AI 默认示例使用 `AI_PROVIDER=openai_compatible`、`AI_BASE_URL=https://api.deepseek.com`、`AI_MODEL=deepseek-chat`

## 5. 版本规则

- 版本唯一来源：根目录 `VERSION`
- 格式：`正式版序号.最后修改日期.当天修改次数`，例如 `001.261223.009`
  - `001`：正式版序号，当前表示第一个正式版
  - `261223`：最后修改日期 `YYMMDD`
  - `009`：当天修改次数；同日再次修改末段 +1，跨日归 `001`
- 每次修改后运行：

  ```bash
  python scripts/bump_version.py
  ```

  脚本会同步 `VERSION`、`backend/pyproject.toml`、`frontend/package.json`，如果本地存在 `frontend/package-lock.json` 也会同步版本字段（锁文件不提交）。
- 只调整日期或正式版序号时：

  ```bash
  python scripts/bump_version.py --date 2026-12-23 --main 001
  ```

- 修改版本后同步更新：
  - `CHANGELOG.md`
  - `backend/app/content/update_log.json` 最新版本与条目
  - `README.md` 中的当前版本号
- 运行 `python -m pytest tests/test_version.py -q` 验证版本格式与规则

## 6. 更新日志与用户协议

### 更新日志

- 接口：`GET /api/updates`（需要登录，开源版只返回公开条目）
- 数据文件：`backend/app/content/update_log.json`
- 服务：`backend/app/services/update_log_service.py`
- 前端组件：`frontend/src/components/UpdateLogDialog.vue`
- 入口：左下角服务状态卡片内「更新日志」
- 新增用户可见改动时，在最新版本对应条目中追加 `items`，字段包含 `type`、`type_label`、`icon`、`scope`、`text`（均为公开条目）
- 弹窗按 `type` 分组：`feat` 新功能、`fix` 修复、`style` 样式与体验、`perf` 性能、`refactor` 重构、`docs` 文档、`chore` 配置与维护；其他类型归入「其他更新」

### 用户协议与数据存储条款

- 正文：`frontend/src/content/legal.js`
- 弹窗：`frontend/src/components/LegalDialog.vue`
- 登录页：`frontend/src/views/Login.vue`（协议链接、同意复选框、未同意拦截登录）
- 登录后入口：`frontend/src/App.vue`（左下角服务状态卡片）、`frontend/src/views/Settings.vue`（关于应用卡片）
- 同意记录：浏览器 `localStorage` 的 `xxt_legal_acceptance`，包含版本与确认时间
- 修改条款正文必须同步递增 `LEGAL_VERSION` / `LEGAL_EFFECTIVE_DATE`，让旧的确认记录失效
- 数据存储条款必须保留开发阶段题目数据结构存档说明：为优化用户体验，服务器可能会对未见过的题目数据结构进行存档，用于后续针对性优化；并说明存档范围、用途、第三方服务、期限、删除与权利
- 协议文案必须符合开源版实际功能，不要提到风险审查、风险审计、管理后台等闭源能力

## 7. AI 展示与密钥安全

- AI 接入信息来自实际生效的环境配置，展示入口在 `frontend/src/views/Settings.vue`
- 后端 `backend/app/api/submit.py` 的 `_ai_display_metadata` 生成：服务商名称、模型展示名、协议名称、公开接口地址、密钥是否已配置
- 当前 DeepSeek 配置映射：`deepseek-flash` / `deepseek-v4-flash` 显示为 `DeepSeek V4 Flash`；接口地址仅保留协议、主机和路径，去掉账号信息与查询参数
- **禁止在接口或页面返回 API Key 明文**；只允许返回 `ai_api_key_configured: true/false`
- 不要在日志、报错、测试快照中输出真实密钥或 Cookie
- 修改设置响应字段时同步更新 `backend/app/models/schemas.py`（开源分支仍为单文件）与测试

## 8. 仓库 / 依赖 / 缓存约定

禁止提交：

```text
.env / .env.*（.env.example 除外）
deploy/ 与 .env.production
saved_exams/
branding.json
backend/poetry.lock
frontend/package-lock.json / yarn.lock / pnpm-lock.yaml
backend/data-os/、backend/data-cs/、backend/data/
backend/.venv/、backend/.poetry-cache/、backend/.pytest_cache/、backend/.runtime/、backend/.tmp-shots/
frontend/node_modules/、frontend/dist/、frontend/.vite/
.dsh/、.tmp-work/
```

- 依赖锁文件保留在本地用于安装，但不得加入 Git
- 如果发现闭源版残留（`deploy/`、`saved_exams/`、`branding.json` 等），应清理并在 `.gitignore` 中保留规则
- 缓存目录、构建产物、虚拟环境、依赖目录一律不提交
- 新配置项必须补充到 `backend/.env.example`，不要只写在代码或本地 `.env`

## 9. 测试与验证

### 后端测试

```bash
cd backend
python -m pytest -q
```

- 当前开源分支本地全量基线：`166 passed, 4 failed`
- 4 个已知既有失败与敏感信息脱敏无关：
  - `tests/test_submission_agent.py::test_ai_tool_call_creates_named_markdown_file`
  - `tests/test_submission_agent.py::test_extra_intermediate_format_is_removed_and_deleted`
  - `tests/test_submission_agent.py::test_ai_generated_script_executes_and_registers_custom_html`
  - `tests/test_token_usage.py::test_provider_chat_records_usage_from_response`

  原因：测试中的 `FakeResponse` 缺少 `status_code` 属性，当前环境会出现 `AttributeError`。修改 AI 请求逻辑或相关测试时请留意，不要把既有失败误判为本次改动引入。
- 脱敏相关受影响测试最近一次运行结果：`64 passed`

### 前端验证

```bash
cd frontend
npm run build
```

- 前端开发：`npm run dev -- --host 127.0.0.1`，默认 `http://127.0.0.1:5173/`
- 后端开发：`uvicorn app.main:app --host 127.0.0.1 --port 8000`（在 `backend/` 目录下）
- 若本地 `.env` 指向不可用的 MySQL / Redis，可在启动进程中临时覆盖为本地 SQLite（不修改或提交 `.env`）：

  ```powershell
  $env:DATABASE_URL='sqlite:///./data-os/autoxxt.db'
  $env:REDIS_URL=' '
  $env:DATA_DIR='data-os'
  ```

- UI 修改后检查：登录页协议链接、侧边栏入口、关于应用卡片、更新日志弹窗、桌面与移动端无横向溢出、页面无运行时错误

## 10. Git 与提交规范

- 当前分支为 `opensource`；不要在未明确要求时改动 `main` / `closed-source`
- 在 `main` / `closed-source` 上提交时遵循之前的双分支规则：`git branch -f closed-source main` 保持两分支同步；在 `opensource` 上不要同步其他分支
- 每个逻辑改动单独提交，建议格式：

  ```text
  <emoji> <type>(<scope>): 中文摘要，版本号
  ```

  例如 `✨ feat(opensource): ...`、`📝 docs(...): ...`、`🔐 security(privacy): ...`
- 提交前确认：

  ```bash
  git status --short
  git diff --stat
  ```

- 不提交 `.env`、密钥、个人资料、缓存、依赖锁文件、闭源部署文件
- 提交前扫描是否引入真实个人信息：

  ```bash
  git grep -n -I -E '真实姓名|真实学号|真实UID|真实学校' -- .
  ```

  （使用实际敏感词检查，不要将敏感词写进提交日志或文档）
- 提交后按需更新 `CHANGELOG.md`、`update_log.json` 和 README 当前版本号
- `opensource` 分支历史已经重写以清除个人信息；若远端存在旧历史，推送时必须使用强制推送并确认团队协调，严禁把旧备份提交/恢复到公共分支

## 11. 许可证

- 开源基础版以 GNU Affero General Public License v3.0 or later（AGPL-3.0-or-later）授权，完整文本见 `LICENSE`
- 不得移除或修改许可证文件与关于应用中的开源许可说明
