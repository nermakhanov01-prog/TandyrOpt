from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.database import check_db_ready

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def health_live() -> dict[str, str]:
    return {"status": "alive", "service": "tandyropt-backend"}


@router.get("/health/ready")
async def health_ready() -> JSONResponse:
    try:
        ok = await check_db_ready()
    except Exception:
        ok = False
    if not ok:
        return JSONResponse(status_code=503, content={"status": "not_ready", "database": "down"})
    return JSONResponse(status_code=200, content={"status": "ready", "database": "up"})
