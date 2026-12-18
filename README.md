# AUTOXXT

学习通（超星）作业 AI 自动代做与报告系统。

> 项目地址：https://github.com/Shadow403/AutoXXT

## 功能

- 学习通扫码 / 账号密码登录
- 同一浏览器历史登录账号免扫码切换
- 按学习通账号 `uid` 隔离多用户数据
- 自动同步作业列表、作业详情与通知
- 上传模板 / 示例 / 参考资料（DOCX/PDF/TXT 等），抽取文本供 AI 参考
- AI 做题：
  - 在线题逐题作答（思考过程、答案、解答原因）
  - 模板 / 实验报告型作业生成 DOCX/PDF
  - 按题目提交格式生成提交文件
- 生成独立的作答报告与提交文件下载 / 预览
- 人工审核：
  - 通过并提交
  - 驳回并重做
- 可选自动提交开关（默认关闭）
- 数据总览与当前账号 AI Token 用量统计
- SQLite 默认存储，可切换 MySQL / PostgreSQL；可选 Redis 缓存

## 技术栈

| 端 | 技术 |
| --- | --- |
| 前端 | Vue 3 + Element Plus + Vite + Pinia + Vue Router + Axios |
| 后端 | Python + FastAPI + SQLAlchemy |

## 目录

```text
backend/
  app/
    api/          # 认证 / 作业 / 模板 / 通知 / 报告 / 提交 / 设置 / 用量
    core/         # 配置 / 数据库 / 存储 / 缓存 / 响应
    models/       # Pydantic schemas + SQLAlchemy 模型
    services/     # 学习通客户端 / AI 做题 / 报告 / 模板 / 提交文件 / Token 统计
  tests/
frontend/
  src/            # views / components / store / api
docs/             # 说明文档
```

## 快速开始

### 后端

```bash
cd backend
poetry install
```

复制 `backend/.env.example` 为 `backend/.env`，填写：

```env
AI_PROVIDER=openai_compatible
AI_API_KEY=你的模型APIKey
AI_BASE_URL=https://api.deepseek.com
AI_MODEL=deepseek-chat
CHAOXING_MOCK=false
SUBMIT_ENABLED=false
```

启动：

```bash
poetry run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 前端

```bash
cd frontend
npm install
npm run dev
```

访问 `http://127.0.0.1:5173`。

### 测试

```bash
cd backend
python -m pytest -q
```

## 配置说明

完整配置见 `backend/.env.example`。主要项：

- `DATABASE_URL`：留空使用 SQLite（`backend/data/autoxxt.db`）；支持 MySQL / PostgreSQL
- `AI_PROVIDER`：`mock`（无 Key 本地联调）或 `openai_compatible`
- `AI_BASE_URL` / `AI_MODEL` / `AI_API_KEY`
- `CHAOXING_MOCK`：`true` 使用内置模拟数据，`false` 使用真实学习通账号
- `SUBMIT_ENABLED`：是否允许真正提交到学习通（验证阶段建议保持 `false`）
- `AUTO_SUBMIT_DEFAULT`：默认自动提交（默认关闭，建议保持关闭并由人工审核）

## 许可

本项目采用双许可：

- **开源基础版**：AGPL-3.0-or-later（GNU Affero General Public License v3.0 or later），完整许可文本见 [LICENSE](LICENSE)。
- **闭源完整版**：商业许可（Commercial License），详见闭源完整版的 `LICENSE` 文件。
