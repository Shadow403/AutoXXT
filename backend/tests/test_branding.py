"""品牌配置：名称 / 版本 / favicon 由后端 /api/app-info 解析到前端与文档。"""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi.testclient import TestClient

from app.core import branding as branding_module
from app.core.branding import get_branding
from app.main import app

ROOT = Path(__file__).resolve().parents[2]


def test_branding_config_matches_api_and_openapi() -> None:
    configured = json.loads((ROOT / "branding.json").read_text(encoding="utf-8"))
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    expected = {**branding_module.DEFAULT_BRANDING, **configured, "version": version}
    current = get_branding()
    for key, value in expected.items():
        assert current[key] == value
    # 主界面（AI 代做）与 API 文档必须是两个不同的图标地址
    assert expected["favicon"] != expected["docs_favicon"]

    client = TestClient(app)
    r = client.get("/api/app-info")
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == {"code", "messgae", "data"}
    assert body["code"] == 0 and body["messgae"] == "success"
    assert body["data"] == {key: expected[key] for key in (
        "name", "subtitle", "description", "version", "favicon", "docs_favicon"
    )}

    spec = client.get("/api/openapi").json()
    assert spec["info"]["title"] == expected["name"]
    assert spec["info"]["version"] == expected["version"]
    assert spec["info"]["description"] == expected["description"]
    op = spec["paths"]["/api/app-info"]["get"]
    assert not op.get("security")  # 品牌信息是公开接口
    assert "AppInfo" in spec["components"]["schemas"]
    example = op["responses"]["200"]["content"]["application/json"]["example"]["data"]
    assert example["name"] == expected["name"]
    assert example["favicon"] == expected["favicon"]

    # 前端与 API 文档 favicon 都来自同一个可配置地址，且真实可访问
    for favicon_url in {expected["favicon"], expected["docs_favicon"]}:
        if favicon_url.startswith("/api/docs/static/"):
            fr = client.get(favicon_url)
            assert fr.status_code == 200
            assert "image/svg+xml" in fr.headers["content-type"]
            assert "<svg" in fr.text
    main_icon = client.get(expected["favicon"]).text
    docs_icon = client.get(expected["docs_favicon"]).text
    assert main_icon != docs_icon
    assert "AI 代做" in main_icon and "API Docs" in docs_icon


def test_branding_file_and_env_override_are_reflected_live(tmp_path: Path) -> None:
    client = TestClient(app)
    original_file = branding_module.BRANDING_FILE
    env_keys = ["APP_NAME", "APP_SUBTITLE", "APP_DESCRIPTION", "APP_FAVICON", "APP_DOCS_FAVICON"]
    old_env = {key: os.environ.get(key) for key in env_keys}
    custom = {
        "name": "CUSTOM API",
        "subtitle": "Custom Subtitle",
        "description": "Custom Description",
        "favicon": "/custom/favicon.svg",
        "docs_favicon": "/custom/docs-favicon.svg",
    }
    try:
        temp_file = tmp_path / "branding.json"
        temp_file.write_text(json.dumps(custom), encoding="utf-8")
        branding_module.BRANDING_FILE = temp_file
        for key in env_keys:
            os.environ.pop(key, None)
        data = get_branding()
        assert data["name"] == custom["name"]
        assert data["subtitle"] == custom["subtitle"]
        assert data["version"] == (ROOT / "VERSION").read_text(encoding="utf-8").strip()

        api_data = client.get("/api/app-info").json()["data"]
        assert api_data["name"] == "CUSTOM API"
        assert api_data["docs_favicon"] == "/custom/docs-favicon.svg"
        spec = client.get("/api/openapi").json()
        assert spec["info"]["title"] == "CUSTOM API"
        assert spec["info"]["description"] == "Custom Description"

        # 环境变量优先级高于文件，便于部署时临时覆盖
        os.environ["APP_NAME"] = "ENV BRAND"
        os.environ["APP_FAVICON"] = "/env/favicon.svg"
        env_data = get_branding()
        assert env_data["name"] == "ENV BRAND"
        assert env_data["favicon"] == "/env/favicon.svg"
        assert client.get("/api/app-info").json()["data"]["name"] == "ENV BRAND"
    finally:
        branding_module.BRANDING_FILE = original_file
        for key, value in old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        # 还原 app.title / openapi info，避免影响后续测试
        client.get("/api/openapi")


def test_frontend_and_docs_consume_branding_api_and_shared_favicon() -> None:
    # 前端通过 branding store 读取 /api/app-info，不再把名称/版本/favicon 写死在组件里
    store = (ROOT / "frontend" / "src" / "store" / "modules" / "branding.js").read_text(encoding="utf-8")
    assert "getAppInfo" in store and "document.title" in store and "favicon" in store
    app_vue = (ROOT / "frontend" / "src" / "App.vue").read_text(encoding="utf-8")
    login_vue = (ROOT / "frontend" / "src" / "views" / "Login.vue").read_text(encoding="utf-8")
    settings_vue = (ROOT / "frontend" / "src" / "views" / "Settings.vue").read_text(encoding="utf-8")
    assert "brandingStore.info.name" in app_vue and "brandingStore.info.favicon" in app_vue
    assert "brandingStore.info.name" in login_vue and "brandingStore.info.version" in login_vue
    assert "brandingStore.info.version" in settings_vue
    # API 文档通过 /api/app-info 动态更新标题/品牌名/favicon
    theme_js = (ROOT / "backend" / "static" / "docs" / "docs-theme.js").read_text(encoding="utf-8")
    assert "/api/app-info" in theme_js
    assert "docs-brand-name" in theme_js and "docs-favicon" in theme_js
    # 主界面（AI 代做）与 API 文档各自使用不同的图标；前端 public 与后端静态文件保持一致
    docs_icon = (ROOT / "backend" / "static" / "docs" / "favicon.svg").read_text(encoding="utf-8")
    main_icon = (ROOT / "backend" / "static" / "docs" / "app-favicon.svg").read_text(encoding="utf-8")
    front_icon = (ROOT / "frontend" / "public" / "favicon.svg").read_text(encoding="utf-8")
    assert front_icon == main_icon
    assert main_icon != docs_icon
    assert "<svg" in docs_icon and "<svg" in main_icon
    assert "API Docs" in docs_icon and "AI 代做" in main_icon
