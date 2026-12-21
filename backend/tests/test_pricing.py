from app.config import Settings
from app.llm.pricing import calculate_token_cost


def test_gpt_oss_120b_pricing_with_cached_tokens() -> None:
    settings = Settings(llm_provider="groq")
    # Input: $0.33/1M, Cached: $0.17/1M, Output: $0.71/1M
    # 1,000,000 total input (400,000 cached + 600,000 non-cached) + 500,000 output
    cost = calculate_token_cost(
        model="openai/gpt-oss-120b",
        input_tokens=1_000_000,
        cached_input_tokens=400_000,
        output_tokens=500_000,
        settings=settings,
    )
    expected = round(0.6 * 0.33 + 0.4 * 0.17 + 0.5 * 0.71, 8)
    assert cost == expected


def test_gpt_oss_20b_summary_pricing_with_cached_tokens() -> None:
    settings = Settings(llm_provider="groq")
    # Input: $0.17/1M, Cached: $0.09/1M, Output: $0.36/1M
    cost = calculate_token_cost(
        model="openai/gpt-oss-20b",
        input_tokens=200_000,
        cached_input_tokens=100_000,
        output_tokens=50_000,
        settings=settings,
        is_summary=True,
    )
    expected = round(0.1 * 0.17 + 0.1 * 0.09 + 0.05 * 0.36, 8)
    assert cost == expected


def test_unknown_model_falls_back_to_env_rates() -> None:
    settings = Settings(
        llm_provider="openai",
        input_cost_per_1m=1.0,
        output_cost_per_1m=2.0,
    )
    cost = calculate_token_cost(
        model="custom-model-x",
        input_tokens=500_000,
        cached_input_tokens=0,
        output_tokens=250_000,
        settings=settings,
    )
    assert cost == 1.0


def test_unconfigured_unknown_model_returns_none() -> None:
    settings = Settings(llm_provider="mock")
    cost = calculate_token_cost(
        model="storyverse-mock-v1",
        input_tokens=1000,
        cached_input_tokens=0,
        output_tokens=500,
        settings=settings,
    )
    assert cost is None
