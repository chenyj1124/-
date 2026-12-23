"""真实模型配置接线测试：密钥为空时明确不可用，配置后构建真实 HTTP 客户端。"""

from types import SimpleNamespace

from app.services import model_client as model_client_module
from app.services.model_client import HttpModelClient, build_model_client


def test_build_model_client_returns_none_without_api_key(monkeypatch):
    monkeypatch.setattr(
        model_client_module,
        "get_settings",
        lambda: SimpleNamespace(
            deepseek_api_key="",
            deepseek_base_url="https://api.deepseek.com",
            model_timeout_seconds=60,
        ),
    )
    assert build_model_client() is None


def test_build_model_client_uses_configured_key_and_base_url(monkeypatch):
    monkeypatch.setattr(
        model_client_module,
        "get_settings",
        lambda: SimpleNamespace(
            deepseek_api_key="sk-real-config",
            deepseek_base_url="https://api.deepseek.com",
            model_timeout_seconds=45,
        ),
    )
    client = build_model_client()
    assert isinstance(client, HttpModelClient)
    assert client._provider.api_key == "sk-real-config"
    assert client._provider.base_url == "https://api.deepseek.com"
    assert client._timeout == 45
