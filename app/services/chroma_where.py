"""Chroma metadata 过滤合并（租户 + 业务条件）。"""

from __future__ import annotations

from app.config import settings


def merge_where(tenant_id: str, extra: dict | None) -> dict | None:
    if not settings.multi_tenant_enabled:
        return extra
    t = (tenant_id or settings.default_tenant_id or "default").strip() or "default"
    base = {"tenant_id": t}
    if not extra:
        return base
    return {"$and": [base, extra]}
