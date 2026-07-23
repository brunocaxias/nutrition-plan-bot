from collections.abc import Mapping

import httpx

from nutrition_plan_bot.application.ai import AiCompletionError, AiTransientError
from nutrition_plan_bot.application.urls import require_http_or_https_base_url
from nutrition_plan_bot.domain.chat_context import WebSearchResult

SEARCH_TEMPORARILY_UNAVAILABLE = (
    "A pesquisa online local está temporariamente indisponível. Tente novamente mais tarde."
)


class SearxngWebSearchClient:
    """Queries a private SearXNG instance and exposes only safe source links."""

    def __init__(
        self,
        *,
        base_url: str,
        http_client: httpx.AsyncClient,
        request_timeout_seconds: float,
    ) -> None:
        if request_timeout_seconds <= 0:
            raise ValueError("request_timeout_seconds must be positive")
        self._base_url = require_http_or_https_base_url(base_url)
        self._http_client = http_client
        self._request_timeout_seconds = request_timeout_seconds

    async def search(self, query: str, *, max_results: int) -> tuple[WebSearchResult, ...]:
        if not query.strip():
            raise ValueError("search query cannot be empty")
        if max_results <= 0:
            raise ValueError("max_results must be positive")
        try:
            response = await self._http_client.get(
                f"{self._base_url}/search",
                params={
                    "q": query,
                    "format": "json",
                    "categories": "general",
                    "language": "pt-BR",
                    "safesearch": 2,
                },
                timeout=self._request_timeout_seconds,
            )
        except httpx.RequestError as exc:
            raise AiTransientError(SEARCH_TEMPORARILY_UNAVAILABLE) from exc
        if response.status_code in {429, 500, 502, 503, 504}:
            raise AiTransientError(SEARCH_TEMPORARILY_UNAVAILABLE)
        if response.is_error:
            raise AiCompletionError("web search rejected the request")
        try:
            payload = response.json()
            results = payload["results"]
            if not isinstance(results, list):
                raise TypeError
            parsed = tuple(_result_from_payload(item) for item in results[:max_results])
        except (KeyError, TypeError, ValueError) as exc:
            raise AiCompletionError("web search returned an invalid response") from exc
        return tuple(result for result in parsed if result is not None)


def _result_from_payload(value: object) -> WebSearchResult | None:
    if not isinstance(value, Mapping):
        return None
    title = value.get("title")
    url = value.get("url")
    content = value.get("content")
    if not all(isinstance(item, str) and item.strip() for item in (title, url, content)):
        return None
    if not url.startswith("https://"):
        return None
    return WebSearchResult(title.strip(), url.strip(), content.strip())
