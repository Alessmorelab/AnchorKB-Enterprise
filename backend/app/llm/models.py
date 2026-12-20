"""Chat 模型客户端：DashScope qwen 系列走 OpenAI 兼容协议。"""

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_openai import ChatOpenAI

from app.core.metrics import Usage
from app.core.config import settings
from app.core.exceptions import ConfigurationError

_chat_model: BaseChatModel | None = None


def get_chat_model() -> BaseChatModel:
    """返回流式 ChatOpenAI 实例。

    单例缓存：模型客户端持有 httpx 连接池，反复创建会浪费资源。
    """
    global _chat_model
    if _chat_model is not None:
        return _chat_model

    if not settings.chat_api_key:
        raise ConfigurationError("Chat API key 未配置，请在 .env 设置 CHAT_API_KEY")

    _chat_model = ChatOpenAI(
        model=settings.chat_model,
        api_key=settings.chat_api_key,
        base_url=settings.chat_base_url,
        # 知识库问答 + 严格的引用编号约束属于指令遵循任务，温度设 0
        # 避免 [N] 编号在不同 chunk 间漂移
        temperature=0,
        streaming=True,
        stream_usage=True,
        callbacks=[Usage()],
        max_retries=1,
        timeout=45,
        extra_body={"enable_thinking": False}
        if "dashscope.aliyuncs.com" in settings.chat_base_url
        else {},
    )
    return _chat_model


def get_judge():
    if not settings.eval_judge_model:
        return get_chat_model()
    return ChatOpenAI(
        model=settings.eval_judge_model,
        temperature=0,
        api_key=settings.eval_judge_api_key or settings.chat_api_key,
        base_url=settings.eval_judge_base_url or settings.chat_base_url,
        extra_body={"enable_thinking": False}
        if "dashscope.aliyuncs.com"
        in (settings.eval_judge_base_url or settings.chat_base_url)
        else {},
        timeout=40,
        max_retries=1,
    )
