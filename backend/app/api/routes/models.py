from fastapi import APIRouter

from app.services.model_registry import list_logical_models

router = APIRouter(prefix="/api/models", tags=["models"])


@router.get("")
async def list_models():
    return [
        {
            "id": m.id,
            "display_name": m.display_name,
            "supports_reasoning": m.supports_reasoning,
            "upstream_id": m.upstream_id,
            "available": m.available,
        }
        for m in list_logical_models()
    ]
