import asyncio

import httpx


def test_searxng_client_queries_internal_instance_and_returns_https_results() -> None:
    from nutrition_plan_bot.adapters.searxng import SearxngWebSearchClient

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.scheme == "http"
        assert request.url.host == "searxng"
        assert request.url.port == 8080
        assert request.url.path == "/search"
        assert dict(request.url.params) == {
            "q": "restaurant nutrition",
            "format": "json",
            "categories": "general",
            "language": "pt-BR",
            "safesearch": "2",
        }
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "Official menu",
                        "url": "https://restaurant.example/nutrition",
                        "content": "Official nutrition table",
                    },
                    {
                        "title": "Ignored insecure source",
                        "url": "http://restaurant.example/nutrition",
                        "content": "Not shown to the user",
                    },
                ]
            },
        )

    async def execute():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            service = SearxngWebSearchClient(
                base_url="http://searxng:8080",
                http_client=client,
                request_timeout_seconds=12,
            )
            return await service.search("restaurant nutrition", max_results=3)

    results = asyncio.run(execute())

    assert [result.url for result in results] == ["https://restaurant.example/nutrition"]
