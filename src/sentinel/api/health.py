from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, HTTPException


def health_router(probe: Callable[[], bool]) -> APIRouter:
    router = APIRouter()

    @router.get("/health")
    def health() -> dict[str, Literal["ok"]]:
        if not probe():
            raise HTTPException(status_code=503)
        return {"status": "ok"}

    return router
