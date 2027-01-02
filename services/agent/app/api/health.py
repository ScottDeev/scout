"""Liveness (TECH_SPEC §10). Never touches the database: the frontend pings this to wake the free server, and
a database query here would also wake Neon for nothing."""
from fastapi import APIRouter, Request

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
async def health(request: Request):
    return {"status": "ok", "running": len(request.app.state.runner.running)}
