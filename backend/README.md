# 学习通 AI 自动代做程序 —— 后端服务

基于 FastAPI + Poetry 的模块化后端，提供登录、课程/作业列表、AI 代做、报告生成与提交等接口。

## 目录说明

```
backend/
├── pyproject.toml          # Poetry 工程（版本由根 VERSION 同步）
├── .env.example            # 配置模板
└── app/
    ├── main.py             # FastAPI 应用入口
    ├── api/                # 路由层
    │   ├── auth.py         #   登录（二维码 / 密码）
    │   ├── courses.py      #   课程列表
    │   ├── assignments.py  #   作业列表 + AI 代做 + 审核
    │   ├── reports.py      #   报告查询 / 导出
    │   └── submit.py       #   提交 / 自动提交开关
    ├── services/           # 业务层
    │   ├── chaoxing.py     #   学习通客户端（真实接口 + Mock）
    │   ├── ai_worker.py    #   AI 代做引擎（可插拔 Provider）
    │   └── report_gen.py   #   报告生成
    ├── models/             # Pydantic 数据模型
    ├── core/               # 配置 / 版本 / 存储
    └── utils/              # 日志等
```

## 启动

```bash
cd backend
poetry install
cp .env.example .env
poetry run uvicorn app.main:app --reload --port 8000
```

接口文档：http://127.0.0.1:8000/docs
