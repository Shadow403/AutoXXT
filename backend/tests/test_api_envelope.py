"""统一 JSON 外层格式测试：以 backend/tests/default.json 为准。"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

_DEFAULT = json.loads((Path(__file__).parent / "default.json").read_text(encoding="utf-8"))
_DEFAULT_KEYS = set(_DEFAULT.keys())


def test_server_status_uses_default_json_envelope() -> None:
    client = TestClient(app)
    r = client.get("/api/status")
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == _DEFAULT_KEYS
    assert body["code"] == 0
    assert body["messgae"] == "success"
    data = body["data"]
    assert data["status"] == "ok"
    assert data["version"] == app.version
    assert isinstance(data["online_users"], int) and data["online_users"] >= 0
    assert isinstance(data["uptime_seconds"], int) and data["uptime_seconds"] >= 0
    assert isinstance(data["uptime"], str) and data["uptime"]
    assert data["started_at"] and data["server_time"]


def test_health_and_version_endpoints_are_merged_into_status() -> None:
    client = TestClient(app)
    assert client.get("/health").status_code == 404
    assert client.get("/api/version").status_code == 404


def test_openapi_schema_is_not_wrapped() -> None:
    client = TestClient(app)
    r = client.get("/api/openapi")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    schema = r.json()
    # OpenAPI 文档本身不能被包成 code/messgae/data，否则 Swagger UI 无法解析
    assert "openapi" in schema and "paths" in schema
    assert "code" not in schema
    # 旧的 /openapi.json 不再提供
    assert client.get("/openapi.json").status_code == 404


def test_swagger_and_redoc_docs_are_enabled() -> None:
    client = TestClient(app)
    docs = client.get("/api/docs")
    assert docs.status_code == 200
    assert docs.headers["content-type"].startswith("text/html")
    assert 'data-theme="dark"' in docs.text
    assert "swagger-ui" in docs.text.lower()
    assert "/api/openapi" in docs.text
    assert "/api/docs/static/" in docs.text
    redoc = client.get("/api/redoc")
    assert redoc.status_code == 200
    assert redoc.headers["content-type"].startswith("text/html")
    assert 'data-theme="dark"' in redoc.text
    assert "redoc" in redoc.text.lower()
    assert "/api/openapi" in redoc.text
    assert "/api/docs/static/" in redoc.text
    # 旧文档路径不再提供
    for old in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(old).status_code == 404, old


def test_swagger_docs_support_dark_mode_and_theme_toggle() -> None:
    client = TestClient(app)
    docs = client.get("/api/docs")
    assert docs.status_code == 200
    text = docs.text
    # 默认暗色：HTML 与共享主题脚本都默认 dark，另带切换按钮
    assert 'html lang="zh-CN" data-theme="dark"' in text
    assert 'id="theme-toggle"' in text
    assert "/api/docs/static/docs-theme.js" in text
    assert "/api/docs/static/swagger.css" in text
    assert "/api/docs/static/swagger.js" in text
    assert "<style" not in text and "onclick=" not in text
    # 顶栏统一的 Authorize 按钮，ReDoc 切换在当前窗口打开
    assert 'id="docs-authorize"' in text
    assert 'class="auth-btn"' in text
    assert 'href="/api/redoc"' in text and 'href="/api/redoc" target="_blank"' not in text
    # 品牌名称 / favicon 由 /api/app-info 动态解析，默认 favicon 已写入页面
    assert 'data-doc="swagger"' in text
    assert 'id="docs-brand-name"' in text
    assert 'id="docs-favicon"' in text and "/api/docs/static/favicon.svg" in text
    # HTML 不内联样式/脚本，全部来自静态目录
    script_tags = [part for part in text.split("<script")[1:]]
    assert script_tags and all("src=" in part.split("</script>")[0] for part in script_tags)
    # OAuth2 重定向辅助路由保留在新路径
    assert client.get("/api/docs/oauth2-redirect").status_code == 200
    assert client.get("/docs/oauth2-redirect").status_code == 404


def test_docs_static_assets_are_served_and_default_dark() -> None:
    client = TestClient(app)
    theme = client.get("/api/docs/static/docs-theme.js")
    assert theme.status_code == 200 and "javascript" in theme.headers["content-type"]
    assert "xxt_api_docs_theme" in theme.text
    assert "apply(storedTheme() || 'dark')" in theme.text
    assert "prefers-color-scheme" not in theme.text
    assert "/api/app-info" in theme.text
    assert "applyDocsBranding" in theme.text
    assert "docs-brand-name" in theme.text and "docs-favicon" in theme.text

    favicon = client.get("/api/docs/static/favicon.svg")
    assert favicon.status_code == 200
    assert "image/svg+xml" in favicon.headers["content-type"]
    assert "<svg" in favicon.text and "API Docs" in favicon.text

    swagger_css = client.get("/api/docs/static/swagger.css")
    assert swagger_css.status_code == 200 and swagger_css.headers["content-type"].startswith("text/css")
    assert 'html[data-theme="dark"]' in swagger_css.text
    assert "--bg: #0d1017" in swagger_css.text
    # Authorize 已移到顶栏；原生 scheme 面板零高度透明，但不能 display:none（弹窗在容器内）
    assert ".swagger-ui .scheme-container {" in swagger_css.text
    assert "height: 0 !important" in swagger_css.text
    assert "overflow: visible !important" in swagger_css.text
    assert ".swagger-ui .scheme-container .auth-wrapper > .btn.authorize { display: none !important; }" in swagger_css.text
    assert ".swagger-ui .scheme-container { display: none !important; }" not in swagger_css.text
    assert ".auth-btn {" in swagger_css.text

    swagger_js = client.get("/api/docs/static/swagger.js")
    assert swagger_js.status_code == 200
    assert "url: '/api/openapi'" in swagger_js.text
    assert "/api/docs/oauth2-redirect" in swagger_js.text
    assert "docs-authorize" in swagger_js.text
    assert "authorize') === '1'" in swagger_js.text
    assert "preparePersistedAuthorization" in swagger_js.text
    assert "xxt_docs_token" in swagger_js.text
    assert "/openapi.json" not in swagger_js.text

    redoc_css = client.get("/api/docs/static/redoc.css")
    assert redoc_css.status_code == 200 and redoc_css.headers["content-type"].startswith("text/css")
    assert 'html[data-theme="dark"] .redoc-wrap h5' in redoc_css.text
    assert ".react-tabs__tab--selected" in redoc_css.text
    assert "#1e293b" in redoc_css.text
    assert ".auth-btn {" in redoc_css.text
    assert ".redoc-auth-overlay" in redoc_css.text

    redoc_js = client.get("/api/docs/static/redoc.js")
    assert redoc_js.status_code == 200
    assert "Redoc.init('/api/openapi'" in redoc_js.text
    assert "buildTheme" in redoc_js.text
    assert "#fca5a5" in redoc_js.text
    assert "redoc-auth-modal" in redoc_js.text
    assert "writeAuthToken" in redoc_js.text
    assert "xxt_docs_token" in redoc_js.text
    assert "/openapi.json" not in redoc_js.text
    assert "prefers-color-scheme" not in redoc_js.text


def test_redoc_supports_dark_mode_and_theme_toggle() -> None:
    client = TestClient(app)
    r = client.get("/api/redoc")
    assert r.status_code == 200
    text = r.text
    # 页面本身是纯静态壳：外链静态 CSS/JS，默认属性为暗色
    assert 'html lang="zh-CN" data-theme="dark"' in text
    assert "redoc.standalone.js" in text
    assert 'id="theme-toggle"' in text
    assert "/api/docs/static/docs-theme.js" in text
    assert "/api/docs/static/redoc.css" in text
    assert "/api/docs/static/redoc.js" in text
    assert "Redoc.init" not in text  # 初始化逻辑已移入 redoc.js
    assert "<style" not in text and "onclick=" not in text
    assert 'id="docs-authorize"' in text
    assert 'id="redoc-auth-modal"' in text
    assert 'href="/api/docs?authorize=1"' not in text
    assert 'data-doc="redoc"' in text
    assert 'id="docs-brand-name"' in text
    assert 'id="docs-favicon"' in text and "/api/docs/static/favicon.svg" in text
