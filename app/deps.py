"""FastAPI 依赖：多租户等。"""

from fastapi import Header

from app.config import settings


def resolve_tenant_id(x_tenant_id: str | None = Header(None, alias="X-Tenant-Id")) -> str:
    """
    从请求头解析租户。关闭多租户时固定 default，与旧数据兼容。
    """
    if not settings.multi_tenant_enabled:
        return settings.default_tenant_id
    raw = (x_tenant_id or "").strip()
    return (raw or settings.default_tenant_id)[:64]
