"""/api/v1/meta: build and API version information (used by the web app's status page)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(tags=["meta"])


class Meta(BaseModel):
    service: str
    version: str
    api_version: str
    environment: str
    git_sha: str


@router.get("/meta", response_model=Meta, summary="Service and API version")
async def meta(request: Request) -> Meta:
    s = request.app.state.settings
    return Meta(service=s.service_name, version=s.version, api_version="v1", environment=s.env, git_sha=s.git_sha)
