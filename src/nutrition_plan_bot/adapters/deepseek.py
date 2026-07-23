import json
from collections.abc import Mapping

import httpx

from nutrition_plan_bot.application.ai import (
    AiAuthenticationError,
    AiCompletionError,
    AiResponseFormatError,
    AiTransientError,
    AiTruncatedResponseError,
)
from nutrition_plan_bot.application.urls import require_https_base_url

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-v4-pro"


class DeepSeekJsonClient:
    def __init__(
        self,
        *,
        api_key: str,
        http_client: httpx.AsyncClient,
        base_url: str = DEEPSEEK_BASE_URL,
        model: str = DEEPSEEK_MODEL,
        max_tokens: int = 8192,
    ) -> None:
        if not api_key.strip():
            raise ValueError("api_key cannot be empty")
        if not model.strip():
            raise ValueError("model cannot be empty")
        if max_tokens <= 0:
            raise ValueError("max_tokens must be positive")
        base_url = require_https_base_url(base_url)
        self._api_key = api_key
        self._http_client = http_client
        self._url = f"{base_url}/chat/completions"
        self._model = model
        self._max_tokens = max_tokens

    async def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> Mapping[str, object]:
        try:
            response = await self._http_client.post(
                self._url,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": self._model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "response_format": {"type": "json_object"},
                    "thinking": {"type": "disabled"},
                    "temperature": 0,
                    "max_tokens": self._max_tokens,
                    "stream": False,
                },
            )
        except httpx.RequestError as exc:
            raise AiTransientError("AI provider is temporarily unavailable") from exc
        if response.status_code == 401:
            raise AiAuthenticationError("AI provider authentication failed")
        if response.status_code in {429, 500, 503}:
            raise AiTransientError("AI provider is temporarily unavailable")
        if response.is_error:
            raise AiCompletionError("AI provider rejected the request")
        try:
            completion = response.json()
            choices = completion["choices"]
            if not isinstance(choices, list) or not choices:
                raise TypeError
            choice = choices[0]
            finish_reason = choice["finish_reason"]
            content = choice["message"]["content"]
            if not isinstance(finish_reason, str) or not isinstance(content, str):
                raise TypeError
        except (KeyError, TypeError, ValueError) as exc:
            raise AiResponseFormatError(
                "AI provider returned an invalid completion envelope"
            ) from exc
        if finish_reason == "length":
            raise AiTruncatedResponseError("AI JSON response was truncated")
        if finish_reason == "insufficient_system_resource":
            raise AiTransientError("AI provider is temporarily unavailable")
        if finish_reason != "stop":
            raise AiCompletionError("AI provider response did not complete normally")
        try:
            output = json.loads(content)
        except (json.JSONDecodeError, TypeError) as exc:
            raise AiResponseFormatError("AI provider did not return a valid JSON object") from exc
        if not isinstance(output, dict):
            raise AiResponseFormatError("AI provider did not return a valid JSON object")
        return output
