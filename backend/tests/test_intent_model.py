"""独立测试可选意图分类器，不访问模型服务。"""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from langsmith.run_helpers import get_tracing_context

from app.agent import intent_model
from app.core.metrics import Usage

pytestmark = pytest.mark.asyncio


@pytest.fixture
def classifier(monkeypatch):
    config = SimpleNamespace(
        local_mode=False,
        intent_model="small-model",
        intent_timeout_seconds=1.5,
        chat_api_key="unit-test-only",
        chat_base_url="https://provider.invalid/v1",
    )
    monkeypatch.setattr(intent_model, "settings", config)
    factory = Mock()
    factory.return_value.ainvoke = AsyncMock()
    monkeypatch.setattr(intent_model, "ChatOpenAI", factory)
    return config, factory


@pytest.mark.parametrize(
    "option,value",
    [
        ("intent_model", "  "),
        ("chat_api_key", ""),
        ("chat_base_url", ""),
        ("local_mode", True),
        ("intent_timeout_seconds", 0),
    ],
)
async def test_disabled_never_constructs_client(classifier, option, value):
    config, factory = classifier
    setattr(config, option, value)
    assert await intent_model.classify_ambiguous("能帮我吗？") is None
    factory.assert_not_called()


@pytest.mark.parametrize(
    "label", ["greeting", "capability", "catalog", "clarify", "off_topic"]
)
async def test_only_question_is_sent_and_usage_is_enabled(classifier, label):
    config, factory = classifier
    question = "这是当前问题"

    async def invoke(*args, **kwargs):
        assert get_tracing_context()["enabled"] is False
        return SimpleNamespace(
            content=json.dumps({"intent": label, "confidence": 0.95})
        )

    client = factory.return_value
    client.ainvoke.side_effect = invoke
    assert await intent_model.classify_ambiguous(question) == label
    options = factory.call_args.kwargs
    assert options["model"] == config.intent_model
    assert options["api_key"] == config.chat_api_key
    assert options["base_url"] == config.chat_base_url
    assert options["max_retries"] == 0 and options["streaming"] is False
    assert isinstance(options["callbacks"][0], Usage)
    (messages,), kwargs = client.ainvoke.await_args
    assert messages == [("system", intent_model._SYSTEM), ("human", question)]
    assert config.chat_api_key not in str(messages)
    assert "tools" not in options and "tools" not in kwargs
    assert kwargs["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize(
    "content",
    [
        '{"intent":"business","confidence":1}',
        '{"intent":"catalog","confidence":0.89}',
        '{"intent":"greeting","confidence":1.1}',
        '{"intent":"greeting","confidence":"1"}',
        '{"intent":"greeting","confidence":true}',
        '{"intent":"other","confidence":1}',
        '{"intent":"clarify","confidence":1,"answer":"任意回答"}',
        '{"intent":"capability"}',
        "格式错误",
    ],
)
async def test_uncertain_business_or_invalid_output_falls_back(classifier, content):
    _, factory = classifier
    factory.return_value.ainvoke.return_value = SimpleNamespace(content=content)
    assert await intent_model.classify_ambiguous("请帮我") is None
    factory.return_value.ainvoke.assert_awaited_once()


async def test_timeout_cancels_call_without_retry(classifier):
    config, factory = classifier
    config.intent_timeout_seconds = 0.02
    stopped = asyncio.Event()

    async def slow(*args, **kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    factory.return_value.ainvoke.side_effect = slow
    async with asyncio.timeout(1):
        assert await intent_model.classify_ambiguous("请帮我") is None
    assert stopped.is_set()
    factory.return_value.ainvoke.assert_awaited_once()


async def test_service_failure_falls_back_but_request_cancellation_propagates(
    classifier,
):
    _, factory = classifier
    factory.return_value.ainvoke.side_effect = ConnectionError()
    assert await intent_model.classify_ambiguous("请帮我") is None
    factory.return_value.ainvoke.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await intent_model.classify_ambiguous("请帮我")
