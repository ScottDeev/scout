"""My quota, and Scout's remaining free capacity (TECH_SPEC §10, §11.2)."""
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api import schemas
from app.core.auth import current_user
from app.repositories import usage

router = APIRouter(prefix="/api", tags=["usage"])


@router.get("/me/usage", response_model=schemas.Usage)
async def my_usage(request: Request, user: Annotated[str, Depends(current_user)]):
    per_day = request.app.state.settings.free_runs_per_user_per_day
    async with request.app.state.sessions() as s:
        used = await usage.runs_today(s, user)
    return schemas.Usage(runs_today=used, runs_per_day=per_day, remaining=max(per_day - used, 0),
                         resets_at=usage.resets_at(usage.today()))


@router.get("/capacity", response_model=schemas.Capacity)
async def capacity(request: Request):
    """Public: shown on the landing page before sign-in ("3 free runs left today")."""
    settings = request.app.state.settings
    async with request.app.state.sessions() as s:
        used = await usage.runs_today(s, None)
        credits = await usage.search_credits_left(s, settings)
    return schemas.Capacity(free_runs_left_today=max(settings.free_runs_global_per_day - used, 0),
                            search_credits_left=max(credits, 0))
