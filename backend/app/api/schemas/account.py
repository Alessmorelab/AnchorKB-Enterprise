"""个人账号相关的请求与响应。"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    # 长度规则由 check_password 统一检查，返回中文提示
    new_password: str = Field(max_length=200)


class SessionToken(BaseModel):
    access_token: str


class QuotaRead(BaseModel):
    """daily_limit 为 0 表示不限次数。"""

    daily_limit: int
    used: int


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    # 不填表示长期有效
    expires_in_days: int | None = Field(default=90, ge=1, le=730)


class ApiKeyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    prefix: str
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None


class ApiKeyCreated(ApiKeyRead):
    token: str
