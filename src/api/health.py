"""Liveness endpoint used by container health checks."""

from fastapi import APIRouter
from pydantic import BaseModel

from src.api.shared.auth import Public

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str


@router.get("/health", response_model=HealthResponse)
async def health(_public: Public) -> HealthResponse:
    return HealthResponse(status="ok")
