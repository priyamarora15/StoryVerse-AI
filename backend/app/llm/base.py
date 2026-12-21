from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass


@dataclass(slots=True)
class LLMUsage:
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cached_input_tokens: int = 0
    is_estimated: bool = False
    ttft_ms: int | None = None
    latency_ms: int = 0


@dataclass(slots=True)
class LLMStreamChunk:
    text: str = ""
    usage: LLMUsage | None = None


def estimate_tokens(text: str) -> int:
    """Rough conservative token estimate (~4 chars per token) when usage is unavailable."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


class LLMProvider(ABC):
    """Abstract interface for asynchronous streaming and non-streaming LLM providers."""

    provider_name: str
    model_name: str
    is_mock: bool

    @abstractmethod
    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        max_tokens: int,
        model_override: str | None = None,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Yield streamed text chunks and a final usage record."""
        yield LLMStreamChunk()  # pragma: no cover

    @abstractmethod
    async def complete_chat(
        self,
        messages: list[dict[str, str]],
        max_tokens: int,
        model_override: str | None = None,
    ) -> tuple[str, LLMUsage]:
        """Execute a non-streaming completion (used for background summarization)."""
