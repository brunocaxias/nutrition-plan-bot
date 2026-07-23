import asyncio
import json

import httpx
import pytest


def _completion_response(content: str, *, finish_reason: str = "stop") -> dict[str, object]:
    return {
        "id": "completion-1",
        "choices": [
            {
                "finish_reason": finish_reason,
                "index": 0,
                "message": {
                    "content": content,
                    "reasoning_content": None,
                    "role": "assistant",
                    "tool_calls": [],
                },
                "logprobs": None,
            }
        ],
        "created": 1,
        "model": "deepseek-v4-pro",
        "system_fingerprint": "fp_test",
        "object": "chat.completion",
        "usage": {
            "completion_tokens": 10,
            "prompt_tokens": 20,
            "prompt_cache_hit_tokens": 0,
            "prompt_cache_miss_tokens": 20,
            "total_tokens": 30,
            "completion_tokens_details": {"reasoning_tokens": 0},
        },
    }


def test_deepseek_client_sends_json_mode_request_and_returns_object() -> None:
    from nutrition_plan_bot.adapters.deepseek import DeepSeekJsonClient

    captured: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers["authorization"]
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json=_completion_response('{"schema_version":"1"}'),
        )

    async def execute() -> dict[str, object]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            client = DeepSeekJsonClient(api_key="secret", http_client=http_client)
            return dict(
                await client.complete_json(
                    system_prompt="Return JSON.",
                    user_prompt="Parse this plan.",
                )
            )

    result = asyncio.run(execute())

    assert result == {"schema_version": "1"}
    assert captured["url"] == "https://api.deepseek.com/chat/completions"
    assert captured["authorization"] == "Bearer secret"
    assert captured["body"] == {
        "model": "deepseek-v4-pro",
        "messages": [
            {"role": "system", "content": "Return JSON."},
            {"role": "user", "content": "Parse this plan."},
        ],
        "response_format": {"type": "json_object"},
        "thinking": {"type": "disabled"},
        "temperature": 0,
        "max_tokens": 8192,
        "stream": False,
    }


def test_deepseek_client_implements_provider_neutral_application_port() -> None:
    from nutrition_plan_bot.adapters.deepseek import DeepSeekJsonClient
    from nutrition_plan_bot.application.ports import JsonCompletionClient

    async def execute() -> None:
        transport = httpx.MockTransport(lambda _request: None)
        async with httpx.AsyncClient(transport=transport) as client:
            assert isinstance(
                DeepSeekJsonClient(api_key="secret", http_client=client),
                JsonCompletionClient,
            )

    asyncio.run(execute())


def test_deepseek_client_rejects_truncated_json_completion() -> None:
    from nutrition_plan_bot.adapters.deepseek import DeepSeekJsonClient
    from nutrition_plan_bot.application.ai import AiTruncatedResponseError

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_completion_response('{"meals":[', finish_reason="length"),
        )

    async def execute() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            await DeepSeekJsonClient(
                api_key="secret",
                http_client=http_client,
            ).complete_json(system_prompt="Return JSON.", user_prompt="Parse.")

    with pytest.raises(AiTruncatedResponseError, match="truncated"):
        asyncio.run(execute())


@pytest.mark.parametrize(
    ("status_code", "error_name"),
    [(401, "AiAuthenticationError"), (429, "AiTransientError"), (503, "AiTransientError")],
)
def test_deepseek_client_maps_http_failures_without_leaking_response_body(
    status_code: int,
    error_name: str,
) -> None:
    from nutrition_plan_bot.adapters.deepseek import DeepSeekJsonClient
    from nutrition_plan_bot.application import ai

    expected_error = getattr(ai, error_name)

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json={"error": "private PDF text"})

    async def execute() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            await DeepSeekJsonClient(
                api_key="secret",
                http_client=http_client,
            ).complete_json(system_prompt="Return JSON.", user_prompt="Parse.")

    with pytest.raises(expected_error) as captured:
        asyncio.run(execute())

    assert "private PDF text" not in str(captured.value)


@pytest.mark.parametrize("content", ["", "not-json", "[]"])
def test_deepseek_client_rejects_malformed_json_content(content: str) -> None:
    from nutrition_plan_bot.adapters.deepseek import DeepSeekJsonClient
    from nutrition_plan_bot.application.ai import AiResponseFormatError

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_completion_response(content))

    async def execute() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            await DeepSeekJsonClient(
                api_key="secret",
                http_client=http_client,
            ).complete_json(system_prompt="Return JSON.", user_prompt="Parse.")

    with pytest.raises(AiResponseFormatError, match="valid JSON object"):
        asyncio.run(execute())


def test_deepseek_client_maps_network_failures_to_transient_error() -> None:
    from nutrition_plan_bot.adapters.deepseek import DeepSeekJsonClient
    from nutrition_plan_bot.application.ai import AiTransientError

    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("private network details", request=request)

    async def execute() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            await DeepSeekJsonClient(
                api_key="secret",
                http_client=http_client,
            ).complete_json(system_prompt="Return JSON.", user_prompt="Parse.")

    with pytest.raises(AiTransientError, match="temporarily unavailable") as captured:
        asyncio.run(execute())

    assert "private network details" not in str(captured.value)


def test_deepseek_client_rejects_malformed_completion_envelope() -> None:
    from nutrition_plan_bot.adapters.deepseek import DeepSeekJsonClient
    from nutrition_plan_bot.application.ai import AiResponseFormatError

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    async def execute() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            await DeepSeekJsonClient(
                api_key="secret",
                http_client=http_client,
            ).complete_json(system_prompt="Return JSON.", user_prompt="Parse.")

    with pytest.raises(AiResponseFormatError, match="completion envelope"):
        asyncio.run(execute())


@pytest.mark.parametrize(
    ("finish_reason", "error_name"),
    [
        ("content_filter", "AiCompletionError"),
        ("tool_calls", "AiCompletionError"),
        ("insufficient_system_resource", "AiTransientError"),
    ],
)
def test_deepseek_client_rejects_nonfinal_finish_reasons(
    finish_reason: str,
    error_name: str,
) -> None:
    from nutrition_plan_bot.adapters.deepseek import DeepSeekJsonClient
    from nutrition_plan_bot.application import ai

    expected_error = getattr(ai, error_name)

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_completion_response("{}", finish_reason=finish_reason),
        )

    async def execute() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            await DeepSeekJsonClient(
                api_key="secret",
                http_client=http_client,
            ).complete_json(system_prompt="Return JSON.", user_prompt="Parse.")

    with pytest.raises(expected_error, match="did not complete|temporarily unavailable"):
        asyncio.run(execute())


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"api_key": " "}, "api_key cannot be empty"),
        ({"model": " "}, "model cannot be empty"),
        ({"max_tokens": 0}, "max_tokens must be positive"),
        ({"base_url": "http://api.deepseek.com"}, "HTTPS URL"),
    ],
)
def test_deepseek_client_rejects_invalid_configuration(
    kwargs: dict[str, object],
    message: str,
) -> None:
    from nutrition_plan_bot.adapters.deepseek import DeepSeekJsonClient

    async def execute() -> None:
        transport = httpx.MockTransport(lambda _request: None)
        async with httpx.AsyncClient(transport=transport) as client:
            values = {"api_key": "secret", "http_client": client, **kwargs}
            with pytest.raises(ValueError, match=message):
                DeepSeekJsonClient(**values)

    asyncio.run(execute())
