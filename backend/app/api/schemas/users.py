"""用户管理请求 / 响应模型（admin 路由用）。"""

from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.api.schemas.auth import UserRead, UserStatusValue


class PasswordFields(BaseModel):
    @field_validator("password", check_fields=False)
    @classmethod
    def byte_limit(cls, password):
        if password is not None and len(password.encode()) > 72:
            raise ValueError("密码不能超过 72 个 UTF-8 字节")
        return password


class UserCreate(PasswordFields):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=12, max_length=72)
    display_name: str = Field(min_length=1, max_length=128)
    role_ids: list[UUID] = Field(default_factory=list)
    # 初始密码由管理员转告，默认要求首次登录后更换
    must_change_password: bool = True


class UserUpdate(PasswordFields):
    """PATCH 请求体；字段均可选。

    password 字段如果传非空字符串则重置密码；传 None 不动密码。
    """

    display_name: str | None = Field(default=None, max_length=128)
    status: UserStatusValue | None = None
    password: str | None = Field(default=None, min_length=12, max_length=72)


class AssignRolesRequest(BaseModel):
    role_ids: list[UUID] = Field(default_factory=list)


class UserPage(BaseModel):
    items: list[UserRead]
    total: int
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
