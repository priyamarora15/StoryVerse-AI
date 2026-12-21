from dataclasses import dataclass

from app.config import Settings


@dataclass(frozen=True, slots=True)
class ModelPricing:
    """USD cost per 1,000,000 tokens."""

    input_per_1m: float
    cached_input_per_1m: float
    output_per_1m: float


# Official published rates (USD per 1M tokens)
DEFAULT_MODEL_PRICING: dict[str, ModelPricing] = {
    "openai/gpt-oss-120b": ModelPricing(
        input_per_1m=0.33,
        cached_input_per_1m=0.17,
        output_per_1m=0.71,
    ),
    "openai/gpt-oss-20b": ModelPricing(
        input_per_1m=0.17,
        cached_input_per_1m=0.09,
        output_per_1m=0.36,
    ),
    "gpt-4o-mini": ModelPricing(
        input_per_1m=0.15,
        cached_input_per_1m=0.075,
        output_per_1m=0.60,
    ),
    "llama-3.3-70b-versatile": ModelPricing(
        input_per_1m=0.59,
        cached_input_per_1m=0.59,
        output_per_1m=0.79,
    ),
    "llama-3.1-8b-instant": ModelPricing(
        input_per_1m=0.05,
        cached_input_per_1m=0.05,
        output_per_1m=0.08,
    ),
}


def resolve_model_pricing(
    model: str,
    settings: Settings,
    *,
    is_summary: bool = False,
) -> ModelPricing | None:
    """Return model-specific pricing if known, falling back to configured env rates."""
    normalized = model.strip().lower()
    if normalized in DEFAULT_MODEL_PRICING:
        return DEFAULT_MODEL_PRICING[normalized]

    if is_summary:
        if settings.summary_input_cost_per_1m > 0 or settings.summary_output_cost_per_1m > 0:
            return ModelPricing(
                input_per_1m=settings.summary_input_cost_per_1m,
                cached_input_per_1m=settings.summary_input_cost_per_1m,
                output_per_1m=settings.summary_output_cost_per_1m,
            )
    elif settings.input_cost_per_1m > 0 or settings.output_cost_per_1m > 0:
        return ModelPricing(
            input_per_1m=settings.input_cost_per_1m,
            cached_input_per_1m=settings.input_cost_per_1m,
            output_per_1m=settings.output_cost_per_1m,
        )
    return None


def calculate_token_cost(
    *,
    model: str,
    input_tokens: int,
    cached_input_tokens: int,
    output_tokens: int,
    settings: Settings,
    is_summary: bool = False,
) -> float | None:
    """
    Compute USD cost accounting for cached input tokens at the cached rate
    and non-cached input tokens at the standard input rate.
    """
    pricing = resolve_model_pricing(model, settings, is_summary=is_summary)
    if pricing is None:
        return None

    safe_cached = max(0, min(cached_input_tokens, input_tokens))
    non_cached_input = max(0, input_tokens - safe_cached)

    cost = (
        non_cached_input * pricing.input_per_1m
        + safe_cached * pricing.cached_input_per_1m
        + max(0, output_tokens) * pricing.output_per_1m
    ) / 1_000_000.0
    return round(cost, 8)
