"""业务异常基类与常用异常。

约定：所有业务异常继承 AppException，由 api/error_handlers.py 统一转 HTTP 响应。
"""

from http import HTTPStatus


class AppException(Exception):
    """业务异常基类。"""

    code: str = "internal_error"
    message: str = "服务内部错误"
    http_status: int = HTTPStatus.INTERNAL_SERVER_ERROR

    def __init__(self, message: str | None = None, *, code: str | None = None) -> None:
        if message is not None:
            self.message = message
        if code is not None:
            self.code = code
        super().__init__(self.message)


class NotFoundError(AppException):
    code = "not_found"
    message = "资源不存在"
    http_status = HTTPStatus.NOT_FOUND


class UnauthorizedError(AppException):
    """未认证 / 凭证无效；前端拦截 401 会清登录态并跳转 /login。"""

    code = "unauthorized"
    message = "请先登录"
    http_status = HTTPStatus.UNAUTHORIZED


class PermissionDeniedError(AppException):
    code = "permission_denied"
    message = "无权访问该资源"
    http_status = HTTPStatus.FORBIDDEN


class PasswordChangeRequiredError(AppException):
    """初始密码或重置后的密码只能用来设置新密码。"""

    code = "password_change_required"
    message = "请先设置新密码"
    http_status = HTTPStatus.FORBIDDEN


class ConfigurationError(AppException):
    code = "configuration_error"
    message = "服务配置缺失"
    http_status = HTTPStatus.SERVICE_UNAVAILABLE


class ValidationError(AppException):
    code = "validation_error"
    message = "参数校验失败"
    http_status = HTTPStatus.BAD_REQUEST


class ConflictError(AppException):
    code = "conflict"
    message = "资源冲突"
    http_status = HTTPStatus.CONFLICT


class RetrievalUnavailableError(AppException):
    """检索没有跑成。必须与“检索完成但没有相关内容”区分。"""

    code = "retrieval_unavailable"
    message = "检索服务暂时不可用，请稍后重试"
    http_status = HTTPStatus.SERVICE_UNAVAILABLE


class GenerationUnavailableError(AppException):
    """模型始终没有返回可用的回答。不能当作“没有依据”拒答。"""

    code = "generation_unavailable"
    message = "回答生成失败，请稍后重试"
    http_status = HTTPStatus.SERVICE_UNAVAILABLE


class VerificationUnavailableError(AppException):
    """核验没有跑成。回答不能发布，也不能说成“没有找到依据”。"""

    code = "verification_unavailable"
    message = "答案核验服务暂时不可用，本次回答未发布，请稍后重试"
    http_status = HTTPStatus.SERVICE_UNAVAILABLE


class RateLimitedError(AppException):
    """滑动窗口限流命中。"""

    code = "rate_limited"
    message = "请求过于频繁，请稍后再试"
    http_status = HTTPStatus.TOO_MANY_REQUESTS


class QuotaExceededError(AppException):
    code = "quota_exceeded"
    message = "今天的提问次数已用完"
    http_status = HTTPStatus.TOO_MANY_REQUESTS
