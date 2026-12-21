import asyncio
import json
import time
from collections.abc import AsyncIterator

import httpx

from app.config import Settings
from app.core.exceptions import ProviderError, ProviderTimeoutError, ValidationError
from app.llm.base import LLMProvider, LLMStreamChunk, LLMUsage, estimate_tokens
from app.llm.mock_provider import MockLLMProvider

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class OpenAICompatibleProvider(LLMProvider):
    """
    Asynchronous streaming provider for OpenAI-compatible Chat Completions APIs
    (works with OpenAI, Groq, Together, OpenRouter, or Gemini OpenAI-compat endpoint).
    """

    is_mock = False

    def __init__(self, settings: Settings) -> None:
        self.provider_name = settings.llm_provider
        self.model_name = settings.llm_model
        self._api_key = settings.llm_api_key
        self._base_url = settings.llm_base_url.rstrip("/")
        self._timeout = settings.request_timeout_seconds

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        max_tokens: int,
        model_override: str | None = None,
    ) -> AsyncIterator[LLMStreamChunk]:
        model = model_override or self.model_name
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.75,
            "stream": True,
            "stream_options": {"include_usage": True},
        }

        started = time.perf_counter()
        ttft_ms: int | None = None
        collected_output: list[str] = []
        reported_usage: LLMUsage | None = None
        max_attempts = 3

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            for attempt in range(max_attempts):
                delivered_any_token = False
                try:
                    async with client.stream("POST", url, headers=headers, json=payload) as resp:
                        if (
                            resp.status_code in _RETRYABLE_STATUS_CODES
                            and attempt < max_attempts - 1
                        ):
                            await asyncio.sleep(0.5 * (2**attempt))
                            continue
                        if resp.status_code >= 400:
                            body = await resp.aread()
                            msg_preview = body.decode("utf-8", "ignore")[:200]
                            raise ProviderError(
                                f"Provider returned HTTP {resp.status_code}: {msg_preview}"
                            )

                        async for line in resp.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            data_str = line[5:].strip()
                            if data_str == "[DONE]":
                                break
                            try:
                                event = json.loads(data_str)
                            except json.JSONDecodeError:
                                continue

                            usage_obj = event.get("usage") or (
                                (event.get("x_groq") or {}).get("usage")
                                if isinstance(event.get("x_groq"), dict)
                                else None
                            )
                            if isinstance(usage_obj, dict):
                                reported_usage = self._parse_usage_dict(usage_obj)

                            choices = event.get("choices") or []
                            if choices:
                                delta = choices[0].get("delta") or {}
                                content = delta.get("content")
                                if content:
                                    delivered_any_token = True
                                    if ttft_ms is None:
                                        elapsed = (time.perf_counter() - started) * 1000
                                        ttft_ms = max(1, int(elapsed))
                                    collected_output.append(content)
                                    yield LLMStreamChunk(text=content)
                    break
                except httpx.TimeoutException as exc:
                    if not delivered_any_token and attempt < max_attempts - 1:
                        await asyncio.sleep(0.5 * (2**attempt))
                        continue
                    raise ProviderTimeoutError("AI provider request timed out") from exc
                except httpx.HTTPError as exc:
                    if not delivered_any_token and attempt < max_attempts - 1:
                        await asyncio.sleep(0.5 * (2**attempt))
                        continue
                    raise ProviderError(f"AI provider network error: {exc}") from exc

        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        if reported_usage is not None:
            reported_usage.ttft_ms = ttft_ms or latency_ms
            reported_usage.latency_ms = latency_ms
            final_usage = reported_usage
        else:
            in_tok = sum(estimate_tokens(m.get("content", "")) for m in messages)
            out_tok = estimate_tokens("".join(collected_output))
            final_usage = LLMUsage(
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=in_tok + out_tok,
                is_estimated=True,
                ttft_ms=ttft_ms or latency_ms,
                latency_ms=latency_ms,
            )

        yield LLMStreamChunk(text="", usage=final_usage)

    async def complete_chat(
        self,
        messages: list[dict[str, str]],
        max_tokens: int,
        model_override: str | None = None,
    ) -> tuple[str, LLMUsage]:
        model = model_override or self.model_name
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.3,
            "stream": False,
        }
        started = time.perf_counter()
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            try:
                resp = await client.post(url, headers=headers, json=payload)
            except httpx.TimeoutException as exc:
                raise ProviderTimeoutError("Summary request timed out") from exc
            except httpx.HTTPError as exc:
                raise ProviderError(f"Summary request failed: {exc}") from exc

        if resp.status_code >= 400:
            raise ProviderError(f"Provider returned HTTP {resp.status_code}")

        data = resp.json()
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        content = data["choices"][0]["message"]["content"]
        usage_obj = data.get("usage")
        if isinstance(usage_obj, dict):
            usage = self._parse_usage_dict(usage_obj)
            usage.ttft_ms = latency_ms
            usage.latency_ms = latency_ms
        else:
            in_tok = sum(estimate_tokens(m.get("content", "")) for m in messages)
            out_tok = estimate_tokens(content)
            usage = LLMUsage(
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=in_tok + out_tok,
                is_estimated=True,
                ttft_ms=latency_ms,
                latency_ms=latency_ms,
            )
        return content, usage

    @staticmethod
    def _parse_usage_dict(usage_obj: dict) -> LLMUsage:
        in_tok = int(usage_obj.get("prompt_tokens", 0))
        out_tok = int(usage_obj.get("completion_tokens", 0))
        details = usage_obj.get("prompt_tokens_details") or {}
        cached_tok = (
            int(details.get("cached_tokens", 0))
            if isinstance(details, dict)
            else 0
        )
        return LLMUsage(
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=int(usage_obj.get("total_tokens", in_tok + out_tok)),
            cached_input_tokens=cached_tok,
            is_estimated=False,
        )


def get_llm_provider(settings: Settings) -> LLMProvider:
    """Factory returning the configured LLM provider without silent mock fallback."""
    provider = settings.llm_provider.strip().lower()
    if provider == "mock":
        return MockLLMProvider()
    if not settings.llm_api_key.strip():
        raise ValidationError(
            f"LLM_PROVIDER is set to '{provider}' but LLM_API_KEY is empty. "
            "Provide an API key or set LLM_PROVIDER=mock."
        )
    return OpenAICompatibleProvider(settings)
