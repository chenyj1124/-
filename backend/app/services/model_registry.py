"""逻辑模型目录与真实上游模型映射。

前端只读取本目录的稳定逻辑 ID，不自行硬编码上游模型名。
实际上游模型名通过环境变量注入，未配置的模型标记为 available=False。
"""

from dataclasses import dataclass

from app.core.config import get_settings


@dataclass(frozen=True)
class LogicalModel:
    id: str
    display_name: str
    supports_reasoning: bool
    upstream_id: str
    available: bool


# 逻辑模型静态声明；reasoning 能力由配置声明（Flash / V4 Pro 由配置决定）。
_LOGICAL_MODELS = [
    {
        "id": "flash",
        "display_name": "Flash",
        "supports_reasoning": False,
        "upstream_env": "MODEL_FLASH_UPSTREAM",
    },
    {
        "id": "v4-pro",
        "display_name": "V4 Pro",
        "supports_reasoning": True,
        "upstream_env": "MODEL_V4_PRO_UPSTREAM",
    },
    {
        "id": "deepseek-chat",
        "display_name": "DeepSeek Chat",
        "supports_reasoning": False,
        "upstream_env": "MODEL_DEEPSEEK_CHAT_UPSTREAM",
        "upstream_default": "deepseek-chat",
    },
    {
        "id": "deepseek-reasoner",
        "display_name": "DeepSeek Reasoner",
        "supports_reasoning": True,
        "upstream_env": "MODEL_DEEPSEEK_REASONER_UPSTREAM",
        "upstream_default": "deepseek-reasoner",
    },
]


def _upstream_for(entry: dict) -> tuple[str, bool]:
    settings = get_settings()
    env_value = getattr(settings, entry["upstream_env"].lower(), "") or ""
    default = entry.get("upstream_default", "")
    upstream = env_value or default
    # 有真实上游 ID 且配置了模型密钥，才视为可用
    available = bool(upstream) and bool(settings.deepseek_api_key)
    return upstream or "", available


def list_logical_models() -> list[LogicalModel]:
    models: list[LogicalModel] = []
    for entry in _LOGICAL_MODELS:
        upstream, available = _upstream_for(entry)
        models.append(
            LogicalModel(
                id=entry["id"],
                display_name=entry["display_name"],
                supports_reasoning=entry["supports_reasoning"],
                upstream_id=upstream,
                available=available,
            )
        )
    return models


def get_logical_model(model_id: str) -> LogicalModel | None:
    for m in list_logical_models():
        if m.id == model_id:
            return m
    return None


def get_upstream_id(model_id: str) -> str | None:
    m = get_logical_model(model_id)
    if m is None:
        return None
    return m.upstream_id or None
