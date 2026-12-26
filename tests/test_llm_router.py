"""Exercise the Ollama routing contract without a local model or network."""
import sys
from types import SimpleNamespace

import pytest

from brain.llm_router import LLMRouter
from brain.planner import PLANNER_SYSTEM_PROMPT
from config.settings import Secrets, get_config


@pytest.fixture
def router(monkeypatch):
    calls = []

    class Client:
        def __init__(self, host):
            assert host == "http://localhost:11434"

        async def chat(self, **kwargs):
            calls.append(kwargs)
            if kwargs.get("stream"):
                async def chunks():
                    yield {"message": {"content": "Hello"}}
                    yield {"message": {"content": ""}}
                    yield {"message": {"content": " there"}}

                return chunks()
            return {"message": {"content": "synthetic response"}}

    monkeypatch.setitem(sys.modules, "ollama", SimpleNamespace(AsyncClient=Client))
    config = get_config().model_copy(deep=True)
    config.llm.default_provider = "ollama"
    config.llm.providers["ollama"].model = "qwen3:test"
    config.llm.providers["ollama"].base_url = "http://localhost:11434"
    config.llm.providers["ollama"].max_tokens = 64
    return LLMRouter(config, Secrets.model_construct()), calls


@pytest.mark.asyncio
async def test_configured_and_explicit_token_limits(router):
    llm, calls = router
    messages = [{"role": "user", "content": "hello"}]
    response = await llm.complete(messages)
    assert response.text == "synthetic response"
    assert calls[-1]["options"] == {"num_predict": 64}
    await llm.complete(messages, max_tokens=12, system=PLANNER_SYSTEM_PROMPT)
    assert calls[-1]["options"] == {"num_predict": 12}
    assert calls[-1]["format"] == "json"
    assert calls[-1]["think"] is False
    assert calls[-1]["keep_alive"] == "15m"
    assert calls[-1]["messages"][0]["role"] == "system"
    assert messages == [{"role": "user", "content": "hello"}]


@pytest.mark.asyncio
async def test_stream_obeys_configured_token_limit(router):
    llm, calls = router
    history = [{"role": "user", "content": "Earlier"}]
    pieces = [part async for part in llm.get().stream_reply("hello", history)]
    assert pieces == ["Hello", " there"]
    assert calls[-1]["options"] == {"num_predict": 64}
    assert calls[-1]["stream"] is True
    assert calls[-1]["think"] is False
    assert calls[-1]["messages"][-1] == {"role": "user", "content": "hello"}


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [0, -1])
async def test_invalid_token_override_rejected_without_model_call(router, limit):
    llm, calls = router
    with pytest.raises(ValueError, match="max_tokens must be positive"):
        await llm.complete([{"role": "user", "content": "hello"}], max_tokens=limit)
    assert calls == []
