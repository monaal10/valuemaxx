"""OpenRouter list prices, snapshotted from its models API.

GENERATED FILE -- do not hand-edit. Regenerate with:
    python scripts/fetch_openrouter_pricing.py > <this file>

These are LIST prices and therefore ESTIMATES. A cost computed from them is
``estimated`` provenance, never ``measured``. OpenRouter's own ``usage.cost``,
when the caller enables usage accounting, is authoritative and wins instead.

Snapshot taken 2026-09-18 from https://openrouter.ai/api/v1/models; 440 models.
"""

from __future__ import annotations

from decimal import Decimal

from valuemaxx.core.enums import TokenClass

OPENROUTER_RULE_VERSION = "openrouter-list-2026-09-18"
OPENROUTER_SNAPSHOT_DATE = "2026-09-18"

# model id -> {TokenClass: USD per million tokens}
OPENROUTER_RATES: dict[str, dict[TokenClass, Decimal]] = {
    "aion-labs/aion-2.0": {
        TokenClass.INPUT_UNCACHED: Decimal("0.8"),
        TokenClass.OUTPUT: Decimal("1.6"),
        TokenClass.CACHE_READ: Decimal("0.2"),
    },
    "aion-labs/aion-3.0": {
        TokenClass.INPUT_UNCACHED: Decimal("3"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.75"),
    },
    "aion-labs/aion-3.0-mini": {
        TokenClass.INPUT_UNCACHED: Decimal("0.7"),
        TokenClass.OUTPUT: Decimal("1.4"),
        TokenClass.CACHE_READ: Decimal("0.18"),
    },
    "aion-labs/aion-rp-llama-3.1-8b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.8"),
        TokenClass.OUTPUT: Decimal("1.6"),
    },
    "amazon/nova-2-lite-v1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("2.5"),
    },
    "amazon/nova-lite-v1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.06"),
        TokenClass.OUTPUT: Decimal("0.24"),
    },
    "amazon/nova-micro-v1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.035"),
        TokenClass.OUTPUT: Decimal("0.14"),
    },
    "amazon/nova-premier-v1": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("12.5"),
        TokenClass.CACHE_READ: Decimal("0.625"),
    },
    "amazon/nova-pro-v1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.8"),
        TokenClass.OUTPUT: Decimal("3.2"),
    },
    "anthracite-org/magnum-v4-72b": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("5"),
    },
    "anthropic/claude-3-haiku": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("1.25"),
        TokenClass.CACHE_READ: Decimal("0.03"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.3"),
        TokenClass.CACHE_WRITE_1H: Decimal("0.5"),
    },
    "anthropic/claude-fable-5": {
        TokenClass.INPUT_UNCACHED: Decimal("10"),
        TokenClass.OUTPUT: Decimal("50"),
        TokenClass.CACHE_READ: Decimal("1"),
        TokenClass.CACHE_WRITE_5M: Decimal("12.5"),
        TokenClass.CACHE_WRITE_1H: Decimal("20"),
    },
    "anthropic/claude-fable-5.1": {
        TokenClass.INPUT_UNCACHED: Decimal("10"),
        TokenClass.OUTPUT: Decimal("50"),
        TokenClass.CACHE_READ: Decimal("0.25"),
        TokenClass.CACHE_WRITE_5M: Decimal("12.5"),
        TokenClass.CACHE_WRITE_1H: Decimal("20"),
    },
    "anthropic/claude-fable-5.1:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("25"),
        TokenClass.CACHE_READ: Decimal("0.125"),
        TokenClass.CACHE_WRITE_5M: Decimal("6.25"),
        TokenClass.CACHE_WRITE_1H: Decimal("10"),
    },
    "anthropic/claude-fable-5:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("25"),
        TokenClass.CACHE_READ: Decimal("0.5"),
        TokenClass.CACHE_WRITE_5M: Decimal("6.25"),
        TokenClass.CACHE_WRITE_1H: Decimal("10"),
    },
    "anthropic/claude-haiku-4.5": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("5"),
        TokenClass.CACHE_READ: Decimal("0.1"),
        TokenClass.CACHE_WRITE_5M: Decimal("1.25"),
        TokenClass.CACHE_WRITE_1H: Decimal("2"),
    },
    "anthropic/claude-haiku-4.5:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.5"),
        TokenClass.OUTPUT: Decimal("2.5"),
        TokenClass.CACHE_READ: Decimal("0.05"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.625"),
        TokenClass.CACHE_WRITE_1H: Decimal("1"),
    },
    "anthropic/claude-opus-4": {
        TokenClass.INPUT_UNCACHED: Decimal("15"),
        TokenClass.OUTPUT: Decimal("75"),
        TokenClass.CACHE_READ: Decimal("1.5"),
        TokenClass.CACHE_WRITE_5M: Decimal("18.75"),
        TokenClass.CACHE_WRITE_1H: Decimal("30"),
    },
    "anthropic/claude-opus-4.1": {
        TokenClass.INPUT_UNCACHED: Decimal("15"),
        TokenClass.OUTPUT: Decimal("75"),
        TokenClass.CACHE_READ: Decimal("1.5"),
        TokenClass.CACHE_WRITE_5M: Decimal("18.75"),
        TokenClass.CACHE_WRITE_1H: Decimal("30"),
    },
    "anthropic/claude-opus-4.1:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("7.5"),
        TokenClass.OUTPUT: Decimal("37.5"),
        TokenClass.CACHE_READ: Decimal("0.75"),
        TokenClass.CACHE_WRITE_5M: Decimal("9.375"),
        TokenClass.CACHE_WRITE_1H: Decimal("15"),
    },
    "anthropic/claude-opus-4.5": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("25"),
        TokenClass.CACHE_READ: Decimal("0.5"),
        TokenClass.CACHE_WRITE_5M: Decimal("6.25"),
        TokenClass.CACHE_WRITE_1H: Decimal("10"),
    },
    "anthropic/claude-opus-4.5:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("12.5"),
        TokenClass.CACHE_READ: Decimal("0.25"),
        TokenClass.CACHE_WRITE_5M: Decimal("3.125"),
        TokenClass.CACHE_WRITE_1H: Decimal("5"),
    },
    "anthropic/claude-opus-4.6": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("25"),
        TokenClass.CACHE_READ: Decimal("0.5"),
        TokenClass.CACHE_WRITE_5M: Decimal("6.25"),
        TokenClass.CACHE_WRITE_1H: Decimal("10"),
    },
    "anthropic/claude-opus-4.6:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("12.5"),
        TokenClass.CACHE_READ: Decimal("0.25"),
        TokenClass.CACHE_WRITE_5M: Decimal("3.125"),
        TokenClass.CACHE_WRITE_1H: Decimal("5"),
    },
    "anthropic/claude-opus-4.7": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("25"),
        TokenClass.CACHE_READ: Decimal("0.5"),
        TokenClass.CACHE_WRITE_5M: Decimal("6.25"),
        TokenClass.CACHE_WRITE_1H: Decimal("10"),
    },
    "anthropic/claude-opus-4.7:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("12.5"),
        TokenClass.CACHE_READ: Decimal("0.25"),
        TokenClass.CACHE_WRITE_5M: Decimal("3.125"),
        TokenClass.CACHE_WRITE_1H: Decimal("5"),
    },
    "anthropic/claude-opus-4.8": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("25"),
        TokenClass.CACHE_READ: Decimal("0.5"),
        TokenClass.CACHE_WRITE_5M: Decimal("6.25"),
        TokenClass.CACHE_WRITE_1H: Decimal("10"),
    },
    "anthropic/claude-opus-4.8:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("12.5"),
        TokenClass.CACHE_READ: Decimal("0.25"),
        TokenClass.CACHE_WRITE_5M: Decimal("3.125"),
        TokenClass.CACHE_WRITE_1H: Decimal("5"),
    },
    "anthropic/claude-opus-5": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("25"),
        TokenClass.CACHE_READ: Decimal("0.5"),
        TokenClass.CACHE_WRITE_5M: Decimal("6.25"),
        TokenClass.CACHE_WRITE_1H: Decimal("10"),
    },
    "anthropic/claude-opus-5:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("12.5"),
        TokenClass.CACHE_READ: Decimal("0.25"),
        TokenClass.CACHE_WRITE_5M: Decimal("3.125"),
        TokenClass.CACHE_WRITE_1H: Decimal("5"),
    },
    "anthropic/claude-sonnet-4": {
        TokenClass.INPUT_UNCACHED: Decimal("3"),
        TokenClass.OUTPUT: Decimal("15"),
        TokenClass.CACHE_READ: Decimal("0.3"),
        TokenClass.CACHE_WRITE_5M: Decimal("3.75"),
        TokenClass.CACHE_WRITE_1H: Decimal("6"),
    },
    "anthropic/claude-sonnet-4.5": {
        TokenClass.INPUT_UNCACHED: Decimal("3"),
        TokenClass.OUTPUT: Decimal("15"),
        TokenClass.CACHE_READ: Decimal("0.3"),
        TokenClass.CACHE_WRITE_5M: Decimal("3.75"),
        TokenClass.CACHE_WRITE_1H: Decimal("6"),
    },
    "anthropic/claude-sonnet-4.5:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1.5"),
        TokenClass.OUTPUT: Decimal("7.5"),
        TokenClass.CACHE_READ: Decimal("0.15"),
        TokenClass.CACHE_WRITE_5M: Decimal("1.875"),
        TokenClass.CACHE_WRITE_1H: Decimal("3"),
    },
    "anthropic/claude-sonnet-4.6": {
        TokenClass.INPUT_UNCACHED: Decimal("3"),
        TokenClass.OUTPUT: Decimal("15"),
        TokenClass.CACHE_READ: Decimal("0.3"),
        TokenClass.CACHE_WRITE_5M: Decimal("3.75"),
        TokenClass.CACHE_WRITE_1H: Decimal("6"),
    },
    "anthropic/claude-sonnet-4.6:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1.5"),
        TokenClass.OUTPUT: Decimal("7.5"),
        TokenClass.CACHE_READ: Decimal("0.15"),
        TokenClass.CACHE_WRITE_5M: Decimal("1.875"),
        TokenClass.CACHE_WRITE_1H: Decimal("3"),
    },
    "anthropic/claude-sonnet-5": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("2.5"),
        TokenClass.CACHE_WRITE_1H: Decimal("4"),
    },
    "anthropic/claude-sonnet-5:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("5"),
        TokenClass.CACHE_READ: Decimal("0.1"),
        TokenClass.CACHE_WRITE_5M: Decimal("1.25"),
        TokenClass.CACHE_WRITE_1H: Decimal("2"),
    },
    "arcee-ai/trinity-large-thinking": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("0.8"),
        TokenClass.CACHE_READ: Decimal("0.06"),
    },
    "baidu/ernie-4.5-vl-424b-a47b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.42"),
        TokenClass.OUTPUT: Decimal("1.25"),
    },
    "bytedance-seed/seed-1.6": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("2"),
    },
    "bytedance-seed/seed-1.6-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.075"),
        TokenClass.OUTPUT: Decimal("0.3"),
    },
    "bytedance-seed/seed-2-1-turbo": {
        TokenClass.INPUT_UNCACHED: Decimal("0.5"),
        TokenClass.OUTPUT: Decimal("2.5"),
    },
    "bytedance-seed/seed-2.0-code": {
        TokenClass.INPUT_UNCACHED: Decimal("0.5"),
        TokenClass.OUTPUT: Decimal("3"),
    },
    "bytedance-seed/seed-2.0-lite": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("2"),
    },
    "bytedance-seed/seed-2.0-mini": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.4"),
    },
    "bytedance/ui-tars-1.5-7b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.2"),
        TokenClass.CACHE_READ: Decimal("0.1"),
    },
    "cognitivecomputations/dolphin-mistral-24b-venice-edition": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("0.9"),
    },
    "cohere/command-a": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("10"),
    },
    "cohere/command-r-08-2024": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("0.6"),
    },
    "cohere/command-r-plus-08-2024": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("10"),
    },
    "cohere/command-r7b-12-2024": {
        TokenClass.INPUT_UNCACHED: Decimal("0.0375"),
        TokenClass.OUTPUT: Decimal("0.15"),
    },
    "cohere/north-mini-code:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "deepseek/deepseek-chat": {
        TokenClass.INPUT_UNCACHED: Decimal("0.32"),
        TokenClass.OUTPUT: Decimal("0.89"),
    },
    "deepseek/deepseek-chat-v3-0324": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("1"),
    },
    "deepseek/deepseek-chat-v3.1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("0.95"),
        TokenClass.CACHE_READ: Decimal("0.13"),
    },
    "deepseek/deepseek-r1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.7"),
        TokenClass.OUTPUT: Decimal("2.5"),
    },
    "deepseek/deepseek-r1-0528": {
        TokenClass.INPUT_UNCACHED: Decimal("0.5"),
        TokenClass.OUTPUT: Decimal("2.15"),
        TokenClass.CACHE_READ: Decimal("0.35"),
    },
    "deepseek/deepseek-r1-distill-llama-70b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.8"),
        TokenClass.OUTPUT: Decimal("0.8"),
    },
    "deepseek/deepseek-v3.1-terminus": {
        TokenClass.INPUT_UNCACHED: Decimal("0.27"),
        TokenClass.OUTPUT: Decimal("1"),
        TokenClass.CACHE_READ: Decimal("0.135"),
    },
    "deepseek/deepseek-v3.2": {
        TokenClass.INPUT_UNCACHED: Decimal("0.269"),
        TokenClass.OUTPUT: Decimal("0.4"),
        TokenClass.CACHE_READ: Decimal("0.1345"),
    },
    "deepseek/deepseek-v3.2-exp": {
        TokenClass.INPUT_UNCACHED: Decimal("0.27"),
        TokenClass.OUTPUT: Decimal("0.41"),
    },
    "deepseek/deepseek-v4-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.088606"),
        TokenClass.OUTPUT: Decimal("0.177212"),
        TokenClass.CACHE_READ: Decimal("0.0177212"),
    },
    "deepseek/deepseek-v4-flash-0731": {
        TokenClass.INPUT_UNCACHED: Decimal("0.06"),
        TokenClass.OUTPUT: Decimal("0.12"),
        TokenClass.CACHE_READ: Decimal("0.012"),
    },
    "deepseek/deepseek-v4-flash-0731:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.11"),
        TokenClass.OUTPUT: Decimal("0.33"),
        TokenClass.CACHE_READ: Decimal("0.0035"),
    },
    "deepseek/deepseek-v4-flash-0731:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "deepseek/deepseek-v4-flash-vision-exp": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2156"),
        TokenClass.OUTPUT: Decimal("0.6468"),
        TokenClass.CACHE_READ: Decimal("0.00686"),
    },
    "deepseek/deepseek-v4-flash-vision-exp:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.11"),
        TokenClass.OUTPUT: Decimal("0.33"),
        TokenClass.CACHE_READ: Decimal("0.0035"),
    },
    "deepseek/deepseek-v4-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("1.6"),
        TokenClass.OUTPUT: Decimal("3.2"),
        TokenClass.CACHE_READ: Decimal("0.135"),
    },
    "deepseek/deepseek-v4-pro-0813": {
        TokenClass.INPUT_UNCACHED: Decimal("1.32"),
        TokenClass.OUTPUT: Decimal("3.96"),
        TokenClass.CACHE_READ: Decimal("0.044"),
    },
    "deepseek/deepseek-v4-pro-0813:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.66"),
        TokenClass.OUTPUT: Decimal("1.98"),
        TokenClass.CACHE_READ: Decimal("0.022"),
    },
    "deepseek/deepseek-v4.1-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.006"),
    },
    "dots-studio/dots-3-note-preview:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "google/gemini-2.5-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("2.5"),
        TokenClass.CACHE_READ: Decimal("0.03"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0833333333333333"),
        TokenClass.REASONING: Decimal("2.5"),
    },
    "google/gemini-2.5-flash-image": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("2.5"),
        TokenClass.CACHE_READ: Decimal("0.03"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0833333333333333"),
        TokenClass.REASONING: Decimal("2.5"),
    },
    "google/gemini-2.5-flash-lite": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.4"),
        TokenClass.CACHE_READ: Decimal("0.01"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0833333333333333"),
        TokenClass.REASONING: Decimal("0.4"),
    },
    "google/gemini-2.5-flash-lite:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.05"),
        TokenClass.OUTPUT: Decimal("0.2"),
        TokenClass.CACHE_READ: Decimal("0.01"),
        TokenClass.REASONING: Decimal("0.2"),
    },
    "google/gemini-2.5-flash:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("1.25"),
        TokenClass.CACHE_READ: Decimal("0.03"),
        TokenClass.REASONING: Decimal("1.25"),
    },
    "google/gemini-2.5-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("0.125"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.375"),
        TokenClass.REASONING: Decimal("10"),
    },
    "google/gemini-2.5-pro-preview": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("0.125"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.375"),
        TokenClass.REASONING: Decimal("10"),
    },
    "google/gemini-2.5-pro:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.625"),
        TokenClass.OUTPUT: Decimal("5"),
        TokenClass.CACHE_READ: Decimal("0.125"),
        TokenClass.REASONING: Decimal("5"),
    },
    "google/gemini-3-flash-preview": {
        TokenClass.INPUT_UNCACHED: Decimal("0.5"),
        TokenClass.OUTPUT: Decimal("3"),
        TokenClass.CACHE_READ: Decimal("0.05"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0833333333333333"),
        TokenClass.REASONING: Decimal("3"),
    },
    "google/gemini-3-flash-preview:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("1.5"),
        TokenClass.REASONING: Decimal("1.5"),
    },
    "google/gemini-3-pro-image": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("12"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.375"),
        TokenClass.REASONING: Decimal("12"),
    },
    "google/gemini-3-pro-image-preview": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("12"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.375"),
        TokenClass.REASONING: Decimal("12"),
    },
    "google/gemini-3.1-flash-image": {
        TokenClass.INPUT_UNCACHED: Decimal("0.5"),
        TokenClass.OUTPUT: Decimal("3"),
    },
    "google/gemini-3.1-flash-image-preview": {
        TokenClass.INPUT_UNCACHED: Decimal("0.5"),
        TokenClass.OUTPUT: Decimal("3"),
    },
    "google/gemini-3.1-flash-lite": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("1.5"),
        TokenClass.CACHE_READ: Decimal("0.025"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0833333333333333"),
        TokenClass.REASONING: Decimal("1.5"),
    },
    "google/gemini-3.1-flash-lite-image": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("1.5"),
    },
    "google/gemini-3.1-flash-lite-preview": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("1.5"),
        TokenClass.CACHE_READ: Decimal("0.025"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0833333333333333"),
        TokenClass.REASONING: Decimal("1.5"),
    },
    "google/gemini-3.1-flash-lite:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.125"),
        TokenClass.OUTPUT: Decimal("0.75"),
        TokenClass.CACHE_READ: Decimal("0.0125"),
        TokenClass.REASONING: Decimal("0.75"),
    },
    "google/gemini-3.1-pro-preview": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("12"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.375"),
        TokenClass.REASONING: Decimal("12"),
    },
    "google/gemini-3.1-pro-preview-customtools": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("12"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.375"),
        TokenClass.REASONING: Decimal("12"),
    },
    "google/gemini-3.1-pro-preview:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.REASONING: Decimal("6"),
    },
    "google/gemini-3.5-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("1.5"),
        TokenClass.OUTPUT: Decimal("9"),
        TokenClass.CACHE_READ: Decimal("0.15"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0833333333333333"),
        TokenClass.REASONING: Decimal("9"),
    },
    "google/gemini-3.5-flash-lite": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("2.5"),
        TokenClass.CACHE_READ: Decimal("0.03"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0833333333333333"),
        TokenClass.REASONING: Decimal("2.5"),
    },
    "google/gemini-3.5-flash-lite:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("1.25"),
        TokenClass.CACHE_READ: Decimal("0.015"),
        TokenClass.REASONING: Decimal("1.25"),
    },
    "google/gemini-3.5-flash:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.75"),
        TokenClass.OUTPUT: Decimal("4.5"),
        TokenClass.CACHE_READ: Decimal("0.075"),
        TokenClass.REASONING: Decimal("4.5"),
    },
    "google/gemini-3.6-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.75"),
        TokenClass.OUTPUT: Decimal("3.75"),
        TokenClass.CACHE_READ: Decimal("0.075"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0416666666666667"),
        TokenClass.REASONING: Decimal("3.75"),
    },
    "google/gemini-3.6-flash:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.375"),
        TokenClass.OUTPUT: Decimal("1.875"),
        TokenClass.CACHE_READ: Decimal("0.0375"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0416666666666667"),
        TokenClass.REASONING: Decimal("1.875"),
    },
    "google/gemini-3.7-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.75"),
        TokenClass.OUTPUT: Decimal("3.75"),
        TokenClass.CACHE_READ: Decimal("0.075"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0416666666666667"),
        TokenClass.REASONING: Decimal("3.75"),
    },
    "google/gemini-3.7-flash:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.375"),
        TokenClass.OUTPUT: Decimal("1.875"),
        TokenClass.CACHE_READ: Decimal("0.0375"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0416666666666667"),
        TokenClass.REASONING: Decimal("1.875"),
    },
    "google/gemini-3.8-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.75"),
        TokenClass.OUTPUT: Decimal("3.75"),
        TokenClass.CACHE_READ: Decimal("0.075"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0416666666666667"),
        TokenClass.REASONING: Decimal("3.75"),
    },
    "google/gemini-3.8-flash:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.375"),
        TokenClass.OUTPUT: Decimal("1.875"),
        TokenClass.CACHE_READ: Decimal("0.0375"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0416666666666667"),
        TokenClass.REASONING: Decimal("1.875"),
    },
    "google/gemma-2-27b-it": {
        TokenClass.INPUT_UNCACHED: Decimal("0.65"),
        TokenClass.OUTPUT: Decimal("0.65"),
    },
    "google/gemma-3-12b-it": {
        TokenClass.INPUT_UNCACHED: Decimal("0.05"),
        TokenClass.OUTPUT: Decimal("0.15"),
    },
    "google/gemma-3-27b-it": {
        TokenClass.INPUT_UNCACHED: Decimal("0.08"),
        TokenClass.OUTPUT: Decimal("0.45"),
        TokenClass.CACHE_READ: Decimal("0.04"),
    },
    "google/gemma-3-4b-it": {
        TokenClass.INPUT_UNCACHED: Decimal("0.05"),
        TokenClass.OUTPUT: Decimal("0.1"),
    },
    "google/gemma-4-26b-a4b-it": {
        TokenClass.INPUT_UNCACHED: Decimal("0.09"),
        TokenClass.OUTPUT: Decimal("0.3"),
        TokenClass.CACHE_READ: Decimal("0.05"),
    },
    "google/gemma-4-26b-a4b-it:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "google/gemma-4-31b-it": {
        TokenClass.INPUT_UNCACHED: Decimal("0.09"),
        TokenClass.OUTPUT: Decimal("0.34"),
        TokenClass.CACHE_READ: Decimal("0.05"),
    },
    "google/gemma-4-31b-it:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "google/lyria-3-clip-preview": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "google/lyria-3-pro-preview": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "gryphe/mythomax-l2-13b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.08"),
        TokenClass.OUTPUT: Decimal("0.11"),
    },
    "ibm-granite/granite-4.0-h-micro": {
        TokenClass.INPUT_UNCACHED: Decimal("0.017"),
        TokenClass.OUTPUT: Decimal("0.112"),
    },
    "ibm-granite/granite-4.2-8b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.06"),
        TokenClass.OUTPUT: Decimal("0.25"),
        TokenClass.CACHE_READ: Decimal("0.015"),
    },
    "inception/mercury-2": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("0.75"),
        TokenClass.CACHE_READ: Decimal("0.025"),
    },
    "inception/mercury-2.5": {
        TokenClass.INPUT_UNCACHED: Decimal("0.04"),
        TokenClass.OUTPUT: Decimal("0.15"),
        TokenClass.CACHE_READ: Decimal("0.004"),
    },
    "inclusionai/ling-3.0-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.021"),
        TokenClass.OUTPUT: Decimal("0.063"),
        TokenClass.CACHE_READ: Decimal("0.0042"),
    },
    "inclusionai/ling-3.0-flash-fin": {
        TokenClass.INPUT_UNCACHED: Decimal("0.06"),
        TokenClass.OUTPUT: Decimal("0.18"),
        TokenClass.CACHE_READ: Decimal("0.012"),
    },
    "inclusionai/ling-3.0-flash-fin:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "inclusionai/ling-3.0-flash-sante:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "inclusionai/ling-3.0-flash-vl": {
        TokenClass.INPUT_UNCACHED: Decimal("0.06"),
        TokenClass.OUTPUT: Decimal("0.18"),
        TokenClass.CACHE_READ: Decimal("0.012"),
    },
    "inclusionai/ling-3.0-flash-vl:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "inference-net/schematron-v2-small": {
        TokenClass.INPUT_UNCACHED: Decimal("0.05"),
        TokenClass.OUTPUT: Decimal("0.23"),
        TokenClass.CACHE_READ: Decimal("0.05"),
    },
    "inference-net/schematron-v2-turbo": {
        TokenClass.INPUT_UNCACHED: Decimal("0.03"),
        TokenClass.OUTPUT: Decimal("0.15"),
        TokenClass.CACHE_READ: Decimal("0.03"),
    },
    "kwaipilot/kat-coder-pro-v2": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.06"),
    },
    "kwaipilot/kat-coder-pro-v2.5": {
        TokenClass.INPUT_UNCACHED: Decimal("0.74"),
        TokenClass.OUTPUT: Decimal("2.96"),
        TokenClass.CACHE_READ: Decimal("0.15"),
    },
    "liquid/lfm-2.5-2.6b:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "mancer/weaver": {
        TokenClass.INPUT_UNCACHED: Decimal("0.4"),
        TokenClass.OUTPUT: Decimal("0.75"),
    },
    "meituan/longcat-2.0": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.006"),
    },
    "meta-llama/llama-3.1-70b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.4"),
        TokenClass.OUTPUT: Decimal("0.4"),
    },
    "meta-llama/llama-3.1-8b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.05"),
        TokenClass.OUTPUT: Decimal("0.08"),
        TokenClass.CACHE_READ: Decimal("0.025"),
    },
    "meta-llama/llama-3.2-1b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.027"),
        TokenClass.OUTPUT: Decimal("0.201"),
    },
    "meta-llama/llama-3.2-3b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.05"),
        TokenClass.OUTPUT: Decimal("0.33"),
    },
    "meta-llama/llama-3.3-70b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.32"),
    },
    "meta-llama/llama-4-maverick": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1875"),
        TokenClass.OUTPUT: Decimal("0.6525"),
    },
    "meta-llama/llama-4-scout": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.3"),
    },
    "meta-llama/llama-guard-4-12b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.18"),
        TokenClass.OUTPUT: Decimal("0.18"),
    },
    "meta/muse-glimmer-30b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("1.1"),
        TokenClass.CACHE_READ: Decimal("0.04"),
    },
    "meta/muse-glimmer-30b:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.175"),
        TokenClass.OUTPUT: Decimal("0.75"),
        TokenClass.CACHE_READ: Decimal("0.02"),
    },
    "meta/muse-spark-1.1": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("4.25"),
        TokenClass.CACHE_READ: Decimal("0.15"),
    },
    "meta/muse-spark-1.2": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("4.25"),
        TokenClass.CACHE_READ: Decimal("0.15"),
    },
    "meta/muse-spark-1.2-contributor": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.2"),
        TokenClass.CACHE_READ: Decimal("0.002"),
    },
    "meta/muse-spark-1.3": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("4.25"),
        TokenClass.CACHE_READ: Decimal("0.15"),
    },
    "meta/muse-spark-1.3-contributor": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.2"),
        TokenClass.CACHE_READ: Decimal("0.002"),
    },
    "microsoft/phi-4": {
        TokenClass.INPUT_UNCACHED: Decimal("0.07"),
        TokenClass.OUTPUT: Decimal("0.14"),
    },
    "microsoft/wizardlm-2-8x22b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.62"),
        TokenClass.OUTPUT: Decimal("0.62"),
    },
    "minimax/minimax-01": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("1.1"),
    },
    "minimax/minimax-m1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.4"),
        TokenClass.OUTPUT: Decimal("2.2"),
    },
    "minimax/minimax-m2": {
        TokenClass.INPUT_UNCACHED: Decimal("0.255"),
        TokenClass.OUTPUT: Decimal("1.02"),
    },
    "minimax/minimax-m2-her": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.03"),
    },
    "minimax/minimax-m2.1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.03"),
    },
    "minimax/minimax-m2.5": {
        TokenClass.INPUT_UNCACHED: Decimal("0.27"),
        TokenClass.OUTPUT: Decimal("1.08"),
        TokenClass.CACHE_READ: Decimal("0.027"),
    },
    "minimax/minimax-m2.7": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.06"),
    },
    "minimax/minimax-m3": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.06"),
    },
    "minimax/minimax-m3:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.06"),
    },
    "mistralai/codestral-2508": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("0.9"),
        TokenClass.CACHE_READ: Decimal("0.03"),
    },
    "mistralai/codestral-2508:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("0.45"),
        TokenClass.CACHE_READ: Decimal("0.015"),
    },
    "mistralai/devstral-2512": {
        TokenClass.INPUT_UNCACHED: Decimal("0.4"),
        TokenClass.OUTPUT: Decimal("2"),
        TokenClass.CACHE_READ: Decimal("0.04"),
    },
    "mistralai/ministral-14b-2512": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("0.2"),
        TokenClass.CACHE_READ: Decimal("0.02"),
    },
    "mistralai/ministral-3b-2512": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.1"),
        TokenClass.CACHE_READ: Decimal("0.01"),
    },
    "mistralai/ministral-8b-2512": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("0.15"),
        TokenClass.CACHE_READ: Decimal("0.015"),
    },
    "mistralai/ministral-8b-2512:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.075"),
        TokenClass.OUTPUT: Decimal("0.075"),
        TokenClass.CACHE_READ: Decimal("0.0075"),
    },
    "mistralai/mistral-large": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.2"),
    },
    "mistralai/mistral-large-2407": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.2"),
    },
    "mistralai/mistral-large-2512:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("0.75"),
        TokenClass.CACHE_READ: Decimal("0.025"),
    },
    "mistralai/mistral-medium-3": {
        TokenClass.INPUT_UNCACHED: Decimal("0.4"),
        TokenClass.OUTPUT: Decimal("2"),
        TokenClass.CACHE_READ: Decimal("0.04"),
    },
    "mistralai/mistral-medium-3-5": {
        TokenClass.INPUT_UNCACHED: Decimal("1.5"),
        TokenClass.OUTPUT: Decimal("7.5"),
    },
    "mistralai/mistral-medium-3-5:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.75"),
        TokenClass.OUTPUT: Decimal("3.75"),
    },
    "mistralai/mistral-medium-3.1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.4"),
        TokenClass.OUTPUT: Decimal("2"),
        TokenClass.CACHE_READ: Decimal("0.04"),
    },
    "mistralai/mistral-medium-3.1:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("1"),
        TokenClass.CACHE_READ: Decimal("0.02"),
    },
    "mistralai/mistral-nemo": {
        TokenClass.INPUT_UNCACHED: Decimal("0.019"),
        TokenClass.OUTPUT: Decimal("0.03"),
    },
    "mistralai/mistral-saba": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("0.6"),
        TokenClass.CACHE_READ: Decimal("0.02"),
    },
    "mistralai/mistral-small-24b-instruct-2501": {
        TokenClass.INPUT_UNCACHED: Decimal("0.05"),
        TokenClass.OUTPUT: Decimal("0.08"),
    },
    "mistralai/mistral-small-2603": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("0.6"),
        TokenClass.CACHE_READ: Decimal("0.015"),
    },
    "mistralai/mistral-small-2603:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.075"),
        TokenClass.OUTPUT: Decimal("0.3"),
        TokenClass.CACHE_READ: Decimal("0.0075"),
    },
    "mistralai/mistral-small-3.1-24b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.351"),
        TokenClass.OUTPUT: Decimal("0.555"),
    },
    "mistralai/mistral-small-3.2-24b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.09375"),
        TokenClass.OUTPUT: Decimal("0.25"),
    },
    "mistralai/mixtral-8x22b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.2"),
    },
    "mistralai/voxtral-small-24b-2507": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.3"),
        TokenClass.CACHE_READ: Decimal("0.01"),
    },
    "moonshotai/kimi-k2": {
        TokenClass.INPUT_UNCACHED: Decimal("0.57"),
        TokenClass.OUTPUT: Decimal("2.3"),
    },
    "moonshotai/kimi-k2-0905": {
        TokenClass.INPUT_UNCACHED: Decimal("0.6"),
        TokenClass.OUTPUT: Decimal("2.5"),
    },
    "moonshotai/kimi-k2-thinking": {
        TokenClass.INPUT_UNCACHED: Decimal("0.6"),
        TokenClass.OUTPUT: Decimal("2.5"),
        TokenClass.CACHE_READ: Decimal("0.15"),
    },
    "moonshotai/kimi-k2.5": {
        TokenClass.INPUT_UNCACHED: Decimal("0.45"),
        TokenClass.OUTPUT: Decimal("2.25"),
        TokenClass.CACHE_READ: Decimal("0.07"),
    },
    "moonshotai/kimi-k2.6": {
        TokenClass.INPUT_UNCACHED: Decimal("0.95"),
        TokenClass.OUTPUT: Decimal("4"),
        TokenClass.CACHE_READ: Decimal("0.16"),
    },
    "moonshotai/kimi-k2.7-code": {
        TokenClass.INPUT_UNCACHED: Decimal("0.7062"),
        TokenClass.OUTPUT: Decimal("3.21"),
        TokenClass.CACHE_READ: Decimal("0.18"),
    },
    "moonshotai/kimi-k3": {
        TokenClass.INPUT_UNCACHED: Decimal("2.1"),
        TokenClass.OUTPUT: Decimal("10.95"),
        TokenClass.CACHE_READ: Decimal("0.23"),
    },
    "moonshotai/kimi-k3:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("3"),
        TokenClass.OUTPUT: Decimal("15"),
        TokenClass.CACHE_READ: Decimal("0.3"),
    },
    "morph/morph-v3-fast": {
        TokenClass.INPUT_UNCACHED: Decimal("0.8"),
        TokenClass.OUTPUT: Decimal("1.2"),
    },
    "morph/morph-v3-large": {
        TokenClass.INPUT_UNCACHED: Decimal("0.9"),
        TokenClass.OUTPUT: Decimal("1.9"),
    },
    "nex-agi/nex-n2.5-mini:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "nex-agi/nex-n2.5-pro:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "nousresearch/hermes-3-llama-3.1-405b": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("1"),
    },
    "nousresearch/hermes-3-llama-3.1-70b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.7"),
        TokenClass.OUTPUT: Decimal("0.7"),
    },
    "nousresearch/hermes-4-405b": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("3"),
    },
    "nvidia/nemotron-3-nano-30b-a3b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.06"),
        TokenClass.OUTPUT: Decimal("0.24"),
    },
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "nvidia/nemotron-3-super-120b-a12b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.08"),
        TokenClass.OUTPUT: Decimal("0.45"),
    },
    "nvidia/nemotron-3-super-120b-a12b:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "nvidia/nemotron-3-ultra-550b-a55b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.625"),
        TokenClass.OUTPUT: Decimal("3.125"),
        TokenClass.CACHE_READ: Decimal("0.1875"),
    },
    "nvidia/nemotron-3-ultra-550b-a55b:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "nvidia/nemotron-3.5-content-safety": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("0.2"),
    },
    "nvidia/nemotron-3.5-content-safety:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "nvidia/nemotron-3.5-lightning": {
        TokenClass.INPUT_UNCACHED: Decimal("0.08"),
        TokenClass.OUTPUT: Decimal("0.2"),
        TokenClass.CACHE_READ: Decimal("0.04"),
    },
    "nvidia/nemotron-3.5-lightning:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "openai/gpt-3.5-turbo": {
        TokenClass.INPUT_UNCACHED: Decimal("0.5"),
        TokenClass.OUTPUT: Decimal("1.5"),
    },
    "openai/gpt-3.5-turbo-0613": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("2"),
    },
    "openai/gpt-3.5-turbo-16k": {
        TokenClass.INPUT_UNCACHED: Decimal("3"),
        TokenClass.OUTPUT: Decimal("4"),
    },
    "openai/gpt-3.5-turbo-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("1.5"),
        TokenClass.OUTPUT: Decimal("2"),
    },
    "openai/gpt-3.5-turbo:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("0.75"),
    },
    "openai/gpt-4": {
        TokenClass.INPUT_UNCACHED: Decimal("30"),
        TokenClass.OUTPUT: Decimal("60"),
    },
    "openai/gpt-4-turbo": {
        TokenClass.INPUT_UNCACHED: Decimal("10"),
        TokenClass.OUTPUT: Decimal("30"),
    },
    "openai/gpt-4-turbo:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("15"),
    },
    "openai/gpt-4.1": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("8"),
        TokenClass.CACHE_READ: Decimal("0.5"),
    },
    "openai/gpt-4.1-mini": {
        TokenClass.INPUT_UNCACHED: Decimal("0.4"),
        TokenClass.OUTPUT: Decimal("1.6"),
        TokenClass.CACHE_READ: Decimal("0.1"),
    },
    "openai/gpt-4.1-mini:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("0.8"),
        TokenClass.CACHE_READ: Decimal("0.05"),
    },
    "openai/gpt-4.1-nano": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.4"),
        TokenClass.CACHE_READ: Decimal("0.025"),
    },
    "openai/gpt-4.1-nano:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.05"),
        TokenClass.OUTPUT: Decimal("0.2"),
        TokenClass.CACHE_READ: Decimal("0.0125"),
    },
    "openai/gpt-4.1:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("4"),
        TokenClass.CACHE_READ: Decimal("0.25"),
    },
    "openai/gpt-4o": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("1.25"),
    },
    "openai/gpt-4o-2024-05-13": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("15"),
    },
    "openai/gpt-4o-2024-08-06": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("1.25"),
    },
    "openai/gpt-4o-2024-11-20": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("1.25"),
    },
    "openai/gpt-4o-mini": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("0.6"),
        TokenClass.CACHE_READ: Decimal("0.075"),
    },
    "openai/gpt-4o-mini-2024-07-18": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("0.6"),
        TokenClass.CACHE_READ: Decimal("0.075"),
    },
    "openai/gpt-4o-mini:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.075"),
        TokenClass.OUTPUT: Decimal("0.3"),
        TokenClass.CACHE_READ: Decimal("0.0375"),
    },
    "openai/gpt-4o:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("5"),
        TokenClass.CACHE_READ: Decimal("0.625"),
    },
    "openai/gpt-5": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("0.125"),
    },
    "openai/gpt-5-image": {
        TokenClass.INPUT_UNCACHED: Decimal("10"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("1.25"),
    },
    "openai/gpt-5-image-mini": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("2"),
        TokenClass.CACHE_READ: Decimal("0.25"),
    },
    "openai/gpt-5-mini": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("2"),
        TokenClass.CACHE_READ: Decimal("0.025"),
    },
    "openai/gpt-5-mini:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.125"),
        TokenClass.OUTPUT: Decimal("1"),
        TokenClass.CACHE_READ: Decimal("0.0125"),
    },
    "openai/gpt-5-nano": {
        TokenClass.INPUT_UNCACHED: Decimal("0.05"),
        TokenClass.OUTPUT: Decimal("0.4"),
        TokenClass.CACHE_READ: Decimal("0.005"),
    },
    "openai/gpt-5-nano:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.025"),
        TokenClass.OUTPUT: Decimal("0.2"),
        TokenClass.CACHE_READ: Decimal("0.0025"),
    },
    "openai/gpt-5-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("15"),
        TokenClass.OUTPUT: Decimal("120"),
    },
    "openai/gpt-5-pro:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("7.5"),
        TokenClass.OUTPUT: Decimal("60"),
    },
    "openai/gpt-5.1": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("0.125"),
    },
    "openai/gpt-5.1-codex": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("0.13"),
    },
    "openai/gpt-5.1-codex-max": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("0.125"),
    },
    "openai/gpt-5.1-codex-mini": {
        TokenClass.INPUT_UNCACHED: Decimal("0.25"),
        TokenClass.OUTPUT: Decimal("2"),
        TokenClass.CACHE_READ: Decimal("0.03"),
    },
    "openai/gpt-5.1:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.625"),
        TokenClass.OUTPUT: Decimal("5"),
        TokenClass.CACHE_READ: Decimal("0.0625"),
    },
    "openai/gpt-5.2": {
        TokenClass.INPUT_UNCACHED: Decimal("1.75"),
        TokenClass.OUTPUT: Decimal("14"),
        TokenClass.CACHE_READ: Decimal("0.175"),
    },
    "openai/gpt-5.2-chat": {
        TokenClass.INPUT_UNCACHED: Decimal("1.75"),
        TokenClass.OUTPUT: Decimal("14"),
        TokenClass.CACHE_READ: Decimal("0.175"),
    },
    "openai/gpt-5.2-codex": {
        TokenClass.INPUT_UNCACHED: Decimal("1.75"),
        TokenClass.OUTPUT: Decimal("14"),
        TokenClass.CACHE_READ: Decimal("0.175"),
    },
    "openai/gpt-5.2-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("21"),
        TokenClass.OUTPUT: Decimal("168"),
    },
    "openai/gpt-5.2-pro:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("10.5"),
        TokenClass.OUTPUT: Decimal("84"),
    },
    "openai/gpt-5.2:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.875"),
        TokenClass.OUTPUT: Decimal("7"),
        TokenClass.CACHE_READ: Decimal("0.0875"),
    },
    "openai/gpt-5.3-codex": {
        TokenClass.INPUT_UNCACHED: Decimal("1.75"),
        TokenClass.OUTPUT: Decimal("14"),
        TokenClass.CACHE_READ: Decimal("0.175"),
    },
    "openai/gpt-5.4": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("15"),
        TokenClass.CACHE_READ: Decimal("0.25"),
    },
    "openai/gpt-5.4-image-2": {
        TokenClass.INPUT_UNCACHED: Decimal("8"),
        TokenClass.OUTPUT: Decimal("15"),
        TokenClass.CACHE_READ: Decimal("2"),
    },
    "openai/gpt-5.4-mini": {
        TokenClass.INPUT_UNCACHED: Decimal("0.75"),
        TokenClass.OUTPUT: Decimal("4.5"),
        TokenClass.CACHE_READ: Decimal("0.075"),
    },
    "openai/gpt-5.4-mini:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.375"),
        TokenClass.OUTPUT: Decimal("2.25"),
        TokenClass.CACHE_READ: Decimal("0.0375"),
    },
    "openai/gpt-5.4-nano": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("1.25"),
        TokenClass.CACHE_READ: Decimal("0.02"),
    },
    "openai/gpt-5.4-nano:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.625"),
        TokenClass.CACHE_READ: Decimal("0.01"),
    },
    "openai/gpt-5.4-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("30"),
        TokenClass.OUTPUT: Decimal("180"),
    },
    "openai/gpt-5.4-pro:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("15"),
        TokenClass.OUTPUT: Decimal("90"),
    },
    "openai/gpt-5.4:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("7.5"),
        TokenClass.CACHE_READ: Decimal("0.125"),
    },
    "openai/gpt-5.5": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("30"),
        TokenClass.CACHE_READ: Decimal("0.5"),
    },
    "openai/gpt-5.5-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("30"),
        TokenClass.OUTPUT: Decimal("180"),
    },
    "openai/gpt-5.5-pro:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("15"),
        TokenClass.OUTPUT: Decimal("90"),
    },
    "openai/gpt-5.5:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("15"),
        TokenClass.CACHE_READ: Decimal("0.25"),
    },
    "openai/gpt-5.6-luna": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.02"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.25"),
    },
    "openai/gpt-5.6-luna-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.02"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.25"),
    },
    "openai/gpt-5.6-luna-pro:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.6"),
        TokenClass.CACHE_READ: Decimal("0.01"),
    },
    "openai/gpt-5.6-luna:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.6"),
        TokenClass.CACHE_READ: Decimal("0.01"),
    },
    "openai/gpt-5.6-sol": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("2.5"),
    },
    "openai/gpt-5.6-sol-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("2.5"),
    },
    "openai/gpt-5.6-sol-pro:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("5"),
        TokenClass.CACHE_READ: Decimal("0.1"),
        TokenClass.CACHE_WRITE_5M: Decimal("1.25"),
    },
    "openai/gpt-5.6-sol:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("5"),
        TokenClass.CACHE_READ: Decimal("0.1"),
        TokenClass.CACHE_WRITE_5M: Decimal("1.25"),
    },
    "openai/gpt-5.6-terra": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("12"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("2.5"),
    },
    "openai/gpt-5.6-terra-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("12"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("2.5"),
    },
    "openai/gpt-5.6-terra-pro:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.1"),
    },
    "openai/gpt-5.6-terra:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.1"),
    },
    "openai/gpt-5:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.625"),
        TokenClass.OUTPUT: Decimal("5"),
        TokenClass.CACHE_READ: Decimal("0.0625"),
    },
    "openai/gpt-6-astra": {
        TokenClass.INPUT_UNCACHED: Decimal("10"),
        TokenClass.OUTPUT: Decimal("50"),
        TokenClass.CACHE_READ: Decimal("1"),
        TokenClass.CACHE_WRITE_5M: Decimal("12.5"),
    },
    "openai/gpt-6-astra-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("10"),
        TokenClass.OUTPUT: Decimal("50"),
        TokenClass.CACHE_READ: Decimal("1"),
        TokenClass.CACHE_WRITE_5M: Decimal("12.5"),
    },
    "openai/gpt-6-astra-pro:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("25"),
        TokenClass.CACHE_READ: Decimal("0.5"),
        TokenClass.CACHE_WRITE_5M: Decimal("6.25"),
    },
    "openai/gpt-6-astra:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("25"),
        TokenClass.CACHE_READ: Decimal("0.5"),
        TokenClass.CACHE_WRITE_5M: Decimal("6.25"),
    },
    "openai/gpt-audio": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("10"),
    },
    "openai/gpt-audio-mini": {
        TokenClass.INPUT_UNCACHED: Decimal("0.6"),
        TokenClass.OUTPUT: Decimal("2.4"),
    },
    "openai/gpt-chat-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("30"),
        TokenClass.CACHE_READ: Decimal("0.5"),
    },
    "openai/gpt-oss-120b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("0.6"),
        TokenClass.CACHE_READ: Decimal("0.075"),
    },
    "openai/gpt-oss-120b:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("0.6"),
    },
    "openai/gpt-oss-20b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.03"),
        TokenClass.OUTPUT: Decimal("0.13"),
        TokenClass.CACHE_READ: Decimal("0.03"),
    },
    "openai/gpt-oss-safeguard-20b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.075"),
        TokenClass.OUTPUT: Decimal("0.3"),
        TokenClass.CACHE_READ: Decimal("0.0375"),
    },
    "openai/o1": {
        TokenClass.INPUT_UNCACHED: Decimal("15"),
        TokenClass.OUTPUT: Decimal("60"),
        TokenClass.CACHE_READ: Decimal("7.5"),
    },
    "openai/o1-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("150"),
        TokenClass.OUTPUT: Decimal("600"),
    },
    "openai/o3": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("8"),
        TokenClass.CACHE_READ: Decimal("0.5"),
    },
    "openai/o3-mini": {
        TokenClass.INPUT_UNCACHED: Decimal("1.1"),
        TokenClass.OUTPUT: Decimal("4.4"),
        TokenClass.CACHE_READ: Decimal("0.55"),
    },
    "openai/o3-mini-high": {
        TokenClass.INPUT_UNCACHED: Decimal("1.1"),
        TokenClass.OUTPUT: Decimal("4.4"),
        TokenClass.CACHE_READ: Decimal("0.55"),
    },
    "openai/o3-mini:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.55"),
        TokenClass.OUTPUT: Decimal("2.2"),
        TokenClass.CACHE_READ: Decimal("0.275"),
    },
    "openai/o3-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("20"),
        TokenClass.OUTPUT: Decimal("80"),
    },
    "openai/o3:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("4"),
        TokenClass.CACHE_READ: Decimal("0.25"),
    },
    "openai/o4-mini": {
        TokenClass.INPUT_UNCACHED: Decimal("1.1"),
        TokenClass.OUTPUT: Decimal("4.4"),
        TokenClass.CACHE_READ: Decimal("0.275"),
    },
    "openai/o4-mini-high": {
        TokenClass.INPUT_UNCACHED: Decimal("1.1"),
        TokenClass.OUTPUT: Decimal("4.4"),
        TokenClass.CACHE_READ: Decimal("0.275"),
    },
    "openai/o4-mini:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.55"),
        TokenClass.OUTPUT: Decimal("2.2"),
        TokenClass.CACHE_READ: Decimal("0.1375"),
    },
    "openrouter/free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "perceptron/perceptron-mk1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("1.5"),
    },
    "perplexity/sonar": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("1"),
    },
    "perplexity/sonar-deep-research": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("8"),
        TokenClass.REASONING: Decimal("3"),
    },
    "perplexity/sonar-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("3"),
        TokenClass.OUTPUT: Decimal("15"),
    },
    "perplexity/sonar-pro-search": {
        TokenClass.INPUT_UNCACHED: Decimal("3"),
        TokenClass.OUTPUT: Decimal("15"),
    },
    "perplexity/sonar-reasoning-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("8"),
    },
    "poolside/laguna-s-2.1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.09"),
        TokenClass.OUTPUT: Decimal("0.18"),
        TokenClass.CACHE_READ: Decimal("0.009"),
    },
    "poolside/laguna-s-2.1:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "poolside/laguna-xs-2.1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.06"),
        TokenClass.OUTPUT: Decimal("0.12"),
        TokenClass.CACHE_READ: Decimal("0.03"),
    },
    "poolside/laguna-xs-2.1:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "qwen/qwen-2.5-72b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.36"),
        TokenClass.OUTPUT: Decimal("0.4"),
    },
    "qwen/qwen-2.5-7b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.2"),
    },
    "qwen/qwen-2.5-coder-32b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.66"),
        TokenClass.OUTPUT: Decimal("1"),
    },
    "qwen/qwen-plus": {
        TokenClass.INPUT_UNCACHED: Decimal("0.26"),
        TokenClass.OUTPUT: Decimal("0.78"),
        TokenClass.CACHE_READ: Decimal("0.052"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.325"),
    },
    "qwen/qwen-plus-2025-07-28": {
        TokenClass.INPUT_UNCACHED: Decimal("0.26"),
        TokenClass.OUTPUT: Decimal("0.78"),
    },
    "qwen/qwen2.5-vl-72b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.8"),
        TokenClass.OUTPUT: Decimal("1"),
        TokenClass.CACHE_READ: Decimal("0.4"),
    },
    "qwen/qwen3-14b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.12"),
        TokenClass.OUTPUT: Decimal("0.24"),
    },
    "qwen/qwen3-235b-a22b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.455"),
        TokenClass.OUTPUT: Decimal("1.82"),
    },
    "qwen/qwen3-235b-a22b-2507": {
        TokenClass.INPUT_UNCACHED: Decimal("0.0875"),
        TokenClass.OUTPUT: Decimal("0.35"),
        TokenClass.CACHE_READ: Decimal("0.0175"),
    },
    "qwen/qwen3-235b-a22b-thinking-2507": {
        TokenClass.INPUT_UNCACHED: Decimal("0.23"),
        TokenClass.OUTPUT: Decimal("2.3"),
    },
    "qwen/qwen3-30b-a3b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.12"),
        TokenClass.OUTPUT: Decimal("0.5"),
    },
    "qwen/qwen3-30b-a3b-instruct-2507": {
        TokenClass.INPUT_UNCACHED: Decimal("0.04815"),
        TokenClass.OUTPUT: Decimal("0.19305"),
    },
    "qwen/qwen3-30b-a3b-thinking-2507": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("2.4"),
    },
    "qwen/qwen3-32b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.08"),
        TokenClass.OUTPUT: Decimal("0.28"),
    },
    "qwen/qwen3-8b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.117"),
        TokenClass.OUTPUT: Decimal("0.455"),
    },
    "qwen/qwen3-coder": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("1"),
        TokenClass.CACHE_READ: Decimal("0.1"),
    },
    "qwen/qwen3-coder-30b-a3b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.07"),
        TokenClass.OUTPUT: Decimal("0.28"),
    },
    "qwen/qwen3-coder-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.195"),
        TokenClass.OUTPUT: Decimal("0.975"),
        TokenClass.CACHE_READ: Decimal("0.039"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.24375"),
    },
    "qwen/qwen3-coder-next": {
        TokenClass.INPUT_UNCACHED: Decimal("0.12"),
        TokenClass.OUTPUT: Decimal("0.8"),
        TokenClass.CACHE_READ: Decimal("0.07"),
    },
    "qwen/qwen3-coder-plus": {
        TokenClass.INPUT_UNCACHED: Decimal("0.65"),
        TokenClass.OUTPUT: Decimal("3.25"),
        TokenClass.CACHE_READ: Decimal("0.13"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.8125"),
    },
    "qwen/qwen3-max": {
        TokenClass.INPUT_UNCACHED: Decimal("0.78"),
        TokenClass.OUTPUT: Decimal("3.9"),
        TokenClass.CACHE_READ: Decimal("0.156"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.975"),
    },
    "qwen/qwen3-max-thinking": {
        TokenClass.INPUT_UNCACHED: Decimal("0.78"),
        TokenClass.OUTPUT: Decimal("3.9"),
    },
    "qwen/qwen3-next-80b-a3b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.09"),
        TokenClass.OUTPUT: Decimal("1.1"),
    },
    "qwen/qwen3-next-80b-a3b-thinking": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("1.2"),
    },
    "qwen/qwen3-vl-235b-a22b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.21"),
        TokenClass.OUTPUT: Decimal("1.9"),
        TokenClass.CACHE_READ: Decimal("0.1"),
    },
    "qwen/qwen3-vl-235b-a22b-thinking": {
        TokenClass.INPUT_UNCACHED: Decimal("0.4"),
        TokenClass.OUTPUT: Decimal("4"),
    },
    "qwen/qwen3-vl-30b-a3b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.13"),
        TokenClass.OUTPUT: Decimal("0.52"),
    },
    "qwen/qwen3-vl-30b-a3b-thinking": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("2.4"),
    },
    "qwen/qwen3-vl-32b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.104"),
        TokenClass.OUTPUT: Decimal("0.416"),
    },
    "qwen/qwen3-vl-8b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.117"),
        TokenClass.OUTPUT: Decimal("0.455"),
    },
    "qwen/qwen3-vl-8b-thinking": {
        TokenClass.INPUT_UNCACHED: Decimal("0.18"),
        TokenClass.OUTPUT: Decimal("2.1"),
    },
    "qwen/qwen3.5-122b-a10b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.26"),
        TokenClass.OUTPUT: Decimal("2.08"),
    },
    "qwen/qwen3.5-27b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.195"),
        TokenClass.OUTPUT: Decimal("1.56"),
    },
    "qwen/qwen3.5-35b-a3b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1625"),
        TokenClass.OUTPUT: Decimal("1.3"),
    },
    "qwen/qwen3.5-397b-a17b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.55"),
        TokenClass.OUTPUT: Decimal("3.5"),
        TokenClass.CACHE_READ: Decimal("0.225"),
    },
    "qwen/qwen3.5-9b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.15"),
    },
    "qwen/qwen3.5-9b:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.17"),
        TokenClass.OUTPUT: Decimal("0.25"),
    },
    "qwen/qwen3.5-flash-02-23": {
        TokenClass.INPUT_UNCACHED: Decimal("0.065"),
        TokenClass.OUTPUT: Decimal("0.26"),
    },
    "qwen/qwen3.5-plus-02-15": {
        TokenClass.INPUT_UNCACHED: Decimal("0.26"),
        TokenClass.OUTPUT: Decimal("1.56"),
    },
    "qwen/qwen3.5-plus-20260420": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("1.8"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.375"),
    },
    "qwen/qwen3.6-27b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("2"),
        TokenClass.CACHE_READ: Decimal("0.03"),
    },
    "qwen/qwen3.6-35b-a3b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.9"),
        TokenClass.CACHE_READ: Decimal("0.05"),
    },
    "qwen/qwen3.6-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1875"),
        TokenClass.OUTPUT: Decimal("1.125"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.234375"),
    },
    "qwen/qwen3.6-max-preview": {
        TokenClass.INPUT_UNCACHED: Decimal("1.027"),
        TokenClass.OUTPUT: Decimal("6.162"),
        TokenClass.CACHE_WRITE_5M: Decimal("1.28375"),
    },
    "qwen/qwen3.6-plus": {
        TokenClass.INPUT_UNCACHED: Decimal("0.325"),
        TokenClass.OUTPUT: Decimal("1.95"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.40625"),
    },
    "qwen/qwen3.7-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.03"),
        TokenClass.OUTPUT: Decimal("0.13"),
        TokenClass.CACHE_READ: Decimal("0.006"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.038"),
    },
    "qwen/qwen3.7-max": {
        TokenClass.INPUT_UNCACHED: Decimal("1.475"),
        TokenClass.OUTPUT: Decimal("4.425"),
        TokenClass.CACHE_READ: Decimal("0.295"),
        TokenClass.CACHE_WRITE_5M: Decimal("1.84375"),
    },
    "qwen/qwen3.7-plus": {
        TokenClass.INPUT_UNCACHED: Decimal("0.32"),
        TokenClass.OUTPUT: Decimal("1.28"),
        TokenClass.CACHE_READ: Decimal("0.064"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.4"),
    },
    "qwen/qwen3.8-2.4t-a95b": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.25"),
    },
    "qwen/qwen3.8-2.4t-a95b:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.25"),
    },
    "qwen/qwen3.8-27b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.214"),
        TokenClass.OUTPUT: Decimal("2.55"),
        TokenClass.CACHE_READ: Decimal("0.15"),
    },
    "qwen/qwen3.8-27b:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "qwen/qwen3.8-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("0.47"),
        TokenClass.CACHE_READ: Decimal("0.016"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.2"),
    },
    "qwen/qwen3.8-max-0902": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.25"),
        TokenClass.CACHE_WRITE_5M: Decimal("2.5"),
    },
    "rekaai/reka-edge": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.1"),
    },
    "rekaai/reka-flash-3": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.2"),
    },
    "relace/relace-apply-3": {
        TokenClass.INPUT_UNCACHED: Decimal("0.85"),
        TokenClass.OUTPUT: Decimal("1.25"),
    },
    "relace/relace-search": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("3"),
    },
    "sakana/fugu-max": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.25"),
    },
    "sakana/fugu-ultra": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("30"),
        TokenClass.CACHE_READ: Decimal("0.5"),
    },
    "sakana/fugu-ultra-v2": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("30"),
        TokenClass.CACHE_READ: Decimal("0.5"),
    },
    "sakana/sakana-namazu": {
        TokenClass.INPUT_UNCACHED: Decimal("0.95"),
        TokenClass.OUTPUT: Decimal("4"),
        TokenClass.CACHE_READ: Decimal("0.15"),
    },
    "sao10k/l3-lunaris-8b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.04"),
        TokenClass.OUTPUT: Decimal("0.05"),
    },
    "sao10k/l3.1-euryale-70b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.85"),
        TokenClass.OUTPUT: Decimal("0.85"),
    },
    "sao10k/l3.3-euryale-70b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.65"),
        TokenClass.OUTPUT: Decimal("0.75"),
    },
    "stepfun/step-3.5-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1"),
        TokenClass.OUTPUT: Decimal("0.3"),
    },
    "stepfun/step-3.7-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("1.15"),
        TokenClass.CACHE_READ: Decimal("0.04"),
    },
    "tencent/hunyuan-a13b-instruct": {
        TokenClass.INPUT_UNCACHED: Decimal("0.14"),
        TokenClass.OUTPUT: Decimal("0.57"),
    },
    "tencent/hy-mt2-1.8b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.044"),
        TokenClass.OUTPUT: Decimal("0.177"),
    },
    "tencent/hy-mt2-30b-a3b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.074"),
        TokenClass.OUTPUT: Decimal("0.295"),
    },
    "tencent/hy-mt2-7b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.074"),
        TokenClass.OUTPUT: Decimal("0.295"),
    },
    "tencent/hy3": {
        TokenClass.INPUT_UNCACHED: Decimal("0.132"),
        TokenClass.OUTPUT: Decimal("0.528"),
        TokenClass.CACHE_READ: Decimal("0.033"),
    },
    "tencent/hy3-preview": {
        TokenClass.INPUT_UNCACHED: Decimal("0.18"),
        TokenClass.OUTPUT: Decimal("0.6"),
        TokenClass.CACHE_READ: Decimal("0.06"),
    },
    "tencent/hy4-preview": {
        TokenClass.INPUT_UNCACHED: Decimal("0.834"),
        TokenClass.OUTPUT: Decimal("2.501"),
        TokenClass.CACHE_READ: Decimal("0.042"),
    },
    "thedrummer/cydonia-24b-v4.1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("0.5"),
        TokenClass.CACHE_READ: Decimal("0.15"),
    },
    "thedrummer/skyfall-36b-v2": {
        TokenClass.INPUT_UNCACHED: Decimal("0.55"),
        TokenClass.OUTPUT: Decimal("0.8"),
        TokenClass.CACHE_READ: Decimal("0.25"),
    },
    "thedrummer/unslopnemo-12b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.4"),
        TokenClass.OUTPUT: Decimal("0.4"),
    },
    "thinkingmachines/inkling": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("4.05"),
        TokenClass.CACHE_READ: Decimal("0.17"),
    },
    "thinkingmachines/inkling-small": {
        TokenClass.INPUT_UNCACHED: Decimal("0.45"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.1"),
    },
    "thinkingmachines/inkling-small:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "thinkingmachines/inkling:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("4.05"),
        TokenClass.CACHE_READ: Decimal("0.17"),
    },
    "thinkingmachines/inkling:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "unbiased/pareto": {
        TokenClass.INPUT_UNCACHED: Decimal("2.5"),
        TokenClass.OUTPUT: Decimal("7.5"),
        TokenClass.CACHE_READ: Decimal("0.25"),
    },
    "undi95/remm-slerp-l2-13b": {
        TokenClass.INPUT_UNCACHED: Decimal("0.35"),
        TokenClass.OUTPUT: Decimal("0.65"),
    },
    "upstage/solar-pro-3": {
        TokenClass.INPUT_UNCACHED: Decimal("0.15"),
        TokenClass.OUTPUT: Decimal("0.6"),
        TokenClass.CACHE_READ: Decimal("0.015"),
    },
    "upstage/solar-pro4": {
        TokenClass.INPUT_UNCACHED: Decimal("0.09"),
        TokenClass.OUTPUT: Decimal("0.36"),
        TokenClass.CACHE_READ: Decimal("0.018"),
    },
    "writer/palmyra-x5": {
        TokenClass.INPUT_UNCACHED: Decimal("0.6"),
        TokenClass.OUTPUT: Decimal("6"),
    },
    "x-ai/grok-4.20": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("2.5"),
        TokenClass.CACHE_READ: Decimal("0.2"),
    },
    "x-ai/grok-4.20-multi-agent": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("2.5"),
        TokenClass.CACHE_READ: Decimal("0.2"),
    },
    "x-ai/grok-4.3": {
        TokenClass.INPUT_UNCACHED: Decimal("1.25"),
        TokenClass.OUTPUT: Decimal("2.5"),
        TokenClass.CACHE_READ: Decimal("0.2"),
    },
    "x-ai/grok-4.3:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("2"),
        TokenClass.CACHE_READ: Decimal("0.16"),
    },
    "x-ai/grok-4.5": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.3"),
    },
    "x-ai/grok-4.6": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.5"),
    },
    "x-ai/grok-build-0.1": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("2"),
        TokenClass.CACHE_READ: Decimal("0.2"),
    },
    "xiaomi/mimo-v2.5": {
        TokenClass.INPUT_UNCACHED: Decimal("0.14"),
        TokenClass.OUTPUT: Decimal("0.28"),
        TokenClass.CACHE_READ: Decimal("0.0028"),
    },
    "xiaomi/mimo-v2.5-pro": {
        TokenClass.INPUT_UNCACHED: Decimal("0.435"),
        TokenClass.OUTPUT: Decimal("0.87"),
        TokenClass.CACHE_READ: Decimal("0.0036"),
    },
    "z-ai/glm-4.5": {
        TokenClass.INPUT_UNCACHED: Decimal("0.6"),
        TokenClass.OUTPUT: Decimal("2.2"),
        TokenClass.CACHE_READ: Decimal("0.11"),
    },
    "z-ai/glm-4.5-air": {
        TokenClass.INPUT_UNCACHED: Decimal("0.13"),
        TokenClass.OUTPUT: Decimal("0.85"),
        TokenClass.CACHE_READ: Decimal("0.025"),
    },
    "z-ai/glm-4.5v": {
        TokenClass.INPUT_UNCACHED: Decimal("0.6"),
        TokenClass.OUTPUT: Decimal("1.8"),
        TokenClass.CACHE_READ: Decimal("0.11"),
    },
    "z-ai/glm-4.6": {
        TokenClass.INPUT_UNCACHED: Decimal("0.43"),
        TokenClass.OUTPUT: Decimal("1.75"),
        TokenClass.CACHE_READ: Decimal("0.08"),
    },
    "z-ai/glm-4.6v": {
        TokenClass.INPUT_UNCACHED: Decimal("0.3"),
        TokenClass.OUTPUT: Decimal("0.9"),
        TokenClass.CACHE_READ: Decimal("0.055"),
    },
    "z-ai/glm-4.7": {
        TokenClass.INPUT_UNCACHED: Decimal("0.4"),
        TokenClass.OUTPUT: Decimal("1.75"),
        TokenClass.CACHE_READ: Decimal("0.08"),
    },
    "z-ai/glm-4.7-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.0605"),
        TokenClass.OUTPUT: Decimal("0.4"),
    },
    "z-ai/glm-5": {
        TokenClass.INPUT_UNCACHED: Decimal("0.6"),
        TokenClass.OUTPUT: Decimal("1.92"),
        TokenClass.CACHE_READ: Decimal("0.12"),
    },
    "z-ai/glm-5-turbo": {
        TokenClass.INPUT_UNCACHED: Decimal("1.2"),
        TokenClass.OUTPUT: Decimal("4"),
        TokenClass.CACHE_READ: Decimal("0.24"),
    },
    "z-ai/glm-5.1": {
        TokenClass.INPUT_UNCACHED: Decimal("0.966"),
        TokenClass.OUTPUT: Decimal("3.036"),
        TokenClass.CACHE_READ: Decimal("0.1794"),
    },
    "z-ai/glm-5.2": {
        TokenClass.INPUT_UNCACHED: Decimal("0.5625"),
        TokenClass.OUTPUT: Decimal("1.8"),
        TokenClass.CACHE_READ: Decimal("0.105"),
    },
    "z-ai/glm-5.2:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.7"),
        TokenClass.OUTPUT: Decimal("2.2"),
        TokenClass.CACHE_READ: Decimal("0.07"),
    },
    "z-ai/glm-5.2:free": {
        TokenClass.INPUT_UNCACHED: Decimal("0"),
        TokenClass.OUTPUT: Decimal("0"),
    },
    "z-ai/glm-5.3": {
        TokenClass.INPUT_UNCACHED: Decimal("1.4"),
        TokenClass.OUTPUT: Decimal("4.4"),
        TokenClass.CACHE_READ: Decimal("0.26"),
    },
    "z-ai/glm-5.3-flash": {
        TokenClass.INPUT_UNCACHED: Decimal("0.09"),
        TokenClass.OUTPUT: Decimal("0.3"),
        TokenClass.CACHE_READ: Decimal("0.018"),
    },
    "z-ai/glm-5.3-flash:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.075"),
        TokenClass.OUTPUT: Decimal("0.25"),
        TokenClass.CACHE_READ: Decimal("0.015"),
    },
    "z-ai/glm-5.3:batch": {
        TokenClass.INPUT_UNCACHED: Decimal("0.7"),
        TokenClass.OUTPUT: Decimal("2.2"),
        TokenClass.CACHE_READ: Decimal("0.13"),
    },
    "z-ai/glm-5v-turbo": {
        TokenClass.INPUT_UNCACHED: Decimal("1.2"),
        TokenClass.OUTPUT: Decimal("4"),
        TokenClass.CACHE_READ: Decimal("0.24"),
    },
    "~anthropic/claude-fable-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("10"),
        TokenClass.OUTPUT: Decimal("50"),
        TokenClass.CACHE_READ: Decimal("0.25"),
        TokenClass.CACHE_WRITE_5M: Decimal("12.5"),
        TokenClass.CACHE_WRITE_1H: Decimal("20"),
    },
    "~anthropic/claude-haiku-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("1"),
        TokenClass.OUTPUT: Decimal("5"),
        TokenClass.CACHE_READ: Decimal("0.1"),
        TokenClass.CACHE_WRITE_5M: Decimal("1.25"),
        TokenClass.CACHE_WRITE_1H: Decimal("2"),
    },
    "~anthropic/claude-opus-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("5"),
        TokenClass.OUTPUT: Decimal("25"),
        TokenClass.CACHE_READ: Decimal("0.5"),
        TokenClass.CACHE_WRITE_5M: Decimal("6.25"),
        TokenClass.CACHE_WRITE_1H: Decimal("10"),
    },
    "~anthropic/claude-sonnet-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("2.5"),
        TokenClass.CACHE_WRITE_1H: Decimal("4"),
    },
    "~deepseek/deepseek-flash-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("0.1485"),
        TokenClass.OUTPUT: Decimal("0.594"),
        TokenClass.CACHE_READ: Decimal("0.004455"),
    },
    "~deepseek/deepseek-pro-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("0.7"),
        TokenClass.OUTPUT: Decimal("2.96"),
        TokenClass.CACHE_READ: Decimal("0.033"),
    },
    "~deepseek/deepseek-v4-flash-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("0.0558"),
        TokenClass.OUTPUT: Decimal("0.1767"),
        TokenClass.CACHE_READ: Decimal("0.0088"),
    },
    "~google/gemini-flash-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("0.75"),
        TokenClass.OUTPUT: Decimal("3.75"),
        TokenClass.CACHE_READ: Decimal("0.075"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.0416666666666667"),
        TokenClass.REASONING: Decimal("3.75"),
    },
    "~google/gemini-pro-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("12"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.375"),
        TokenClass.REASONING: Decimal("12"),
    },
    "~moonshotai/kimi-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("2.1"),
        TokenClass.OUTPUT: Decimal("10.95"),
        TokenClass.CACHE_READ: Decimal("0.23"),
    },
    "~openai/gpt-astra-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("10"),
        TokenClass.OUTPUT: Decimal("50"),
        TokenClass.CACHE_READ: Decimal("1"),
        TokenClass.CACHE_WRITE_5M: Decimal("12.5"),
    },
    "~openai/gpt-luna-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("0.2"),
        TokenClass.OUTPUT: Decimal("1.2"),
        TokenClass.CACHE_READ: Decimal("0.02"),
        TokenClass.CACHE_WRITE_5M: Decimal("0.25"),
    },
    "~openai/gpt-mini-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("0.75"),
        TokenClass.OUTPUT: Decimal("4.5"),
        TokenClass.CACHE_READ: Decimal("0.075"),
    },
    "~openai/gpt-sol-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("10"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("2.5"),
    },
    "~openai/gpt-terra-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("12"),
        TokenClass.CACHE_READ: Decimal("0.2"),
        TokenClass.CACHE_WRITE_5M: Decimal("2.5"),
    },
    "~x-ai/grok-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("2"),
        TokenClass.OUTPUT: Decimal("6"),
        TokenClass.CACHE_READ: Decimal("0.5"),
    },
    "~z-ai/glm-flash-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("0.075"),
        TokenClass.OUTPUT: Decimal("0.25"),
        TokenClass.CACHE_READ: Decimal("0.015"),
    },
    "~z-ai/glm-latest": {
        TokenClass.INPUT_UNCACHED: Decimal("0.8775"),
        TokenClass.OUTPUT: Decimal("2.97"),
        TokenClass.CACHE_READ: Decimal("0.1755"),
    },
}

__all__ = ["OPENROUTER_RATES", "OPENROUTER_RULE_VERSION", "OPENROUTER_SNAPSHOT_DATE"]
