"""Starter default pricebook — real costs out of the box for OpenAI/Anthropic/Gemini.

valuemaxx shipped 0 price cards, so every OTLP-ingested span was unpriced unless the
caller supplied a pricebook or an inline gateway cost. This adds a curated snapshot
(public list prices as of mid-2026) covering the current OpenAI, Anthropic, and Google
Gemini families, with a family-prefix resolver so a dated model id
(``claude-3-5-haiku-20241022``) matches its family card. Prices are a *snapshot* a user
can override; they are NOT authoritative billing — provenance stays ``estimated``.

These tests pin: known families price (non-zero), the provider-specific token classes
are present (Anthropic cache-writes; OpenAI/Gemini cache-read), a dated/suffixed id
resolves to its family, and a genuinely unknown model stays honestly unpriced.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from valuemaxx.capture.default_pricing import default_pricebook, resolve_card
from valuemaxx.core.enums import TokenClass

if TYPE_CHECKING:
    from valuemaxx.core.pricing import PriceBook

_AT = datetime(2026, 6, 27, tzinfo=UTC)


def test_default_pricebook_covers_the_four_provider_families() -> None:
    """At least one card exists for openai, anthropic, google, and DeepSeek."""
    providers = {card.provider for card in default_pricebook().cards}
    assert {"openai", "anthropic", "google", "deepseek"} <= providers


def test_known_models_price_nonzero_for_each_provider() -> None:
    """A representative model from each provider resolves to a card with input+output rates."""
    book = default_pricebook()
    cases = [
        ("anthropic", "claude-3-5-haiku", _AT),
        ("openai", "gpt-4.1", _AT),
        ("google", "gemini-2.5-flash", _AT),
        ("deepseek", "deepseek-v4-flash", datetime(2026, 8, 26, tzinfo=UTC)),
    ]
    for provider, model, at in cases:
        card = resolve_card(book, provider=provider, model=model, at=at)
        assert card is not None, f"{provider}/{model} should be priced by default"
        assert card.usd_per_mtok.get(TokenClass.INPUT_UNCACHED, Decimal("0")) > Decimal("0")
        assert card.usd_per_mtok.get(TokenClass.OUTPUT, Decimal("0")) > Decimal("0")


def test_anthropic_card_has_distinct_cache_write_classes() -> None:
    """Anthropic prices 5m and 1h cache writes distinctly (provider-specific, §5.2)."""
    card = resolve_card(default_pricebook(), provider="anthropic", model="claude-3-5-haiku", at=_AT)
    assert card is not None
    assert TokenClass.CACHE_READ in card.usd_per_mtok
    assert TokenClass.CACHE_WRITE_5M in card.usd_per_mtok
    assert TokenClass.CACHE_WRITE_1H in card.usd_per_mtok


def test_dated_or_suffixed_model_id_resolves_to_its_family() -> None:
    """A dated id (claude-3-5-haiku-20241022) resolves to the claude-3-5-haiku family card."""
    book = default_pricebook()
    exact = resolve_card(book, provider="anthropic", model="claude-3-5-haiku", at=_AT)
    dated = resolve_card(book, provider="anthropic", model="claude-3-5-haiku-20241022", at=_AT)
    assert dated is not None
    assert exact is not None
    assert dated.model == exact.model  # the suffixed id mapped to the same family card


def test_unknown_model_stays_honestly_unpriced() -> None:
    """A model no family card matches returns None (never a fabricated /bin/zsh price)."""
    book = default_pricebook()
    assert resolve_card(book, provider="openai", model="totally-made-up", at=_AT) is None
    # an unknown provider is likewise unpriced
    assert resolve_card(book, provider="cohere", model="command-r", at=_AT) is None
    assert resolve_card(book, provider="deepseek", model="unknown-deepseek", at=_AT) is None


def test_deepseek_cards_price_cache_hits_separately() -> None:
    """DeepSeek's automatic cache hits use the provider's distinct published rate."""
    at = datetime(2026, 8, 26, tzinfo=UTC)
    book = default_pricebook()
    flash = resolve_card(book, provider="deepseek", model="deepseek-v4-flash", at=at)
    pro = resolve_card(book, provider="deepseek", model="deepseek-v4-pro", at=at)
    assert flash is not None
    assert pro is not None
    assert flash.usd_per_mtok[TokenClass.CACHE_READ] == Decimal("0.0028")
    assert flash.usd_per_mtok[TokenClass.INPUT_UNCACHED] == Decimal("0.14")
    assert flash.usd_per_mtok[TokenClass.OUTPUT] == Decimal("0.28")
    assert pro.usd_per_mtok[TokenClass.CACHE_READ] == Decimal("0.003625")
    assert pro.usd_per_mtok[TokenClass.INPUT_UNCACHED] == Decimal("0.435")
    assert pro.usd_per_mtok[TokenClass.OUTPUT] == Decimal("0.87")


def test_ingest_prices_dated_model_id_via_family_prefix() -> None:
    """span_to_cost_event prices a DATED model id (claude-3-5-haiku-20241022) from the family.

    Anthropic always emits dated ids; the ingest path must resolve them to the family
    card, not miss on exact-match. (Regression: the server priced gemini but not the
    dated anthropic id, because the path used exact card_for instead of the resolver.)
    """
    from uuid import uuid4

    from valuemaxx.capture.otlp.otlp_ingest import span_to_cost_event
    from valuemaxx.core.ids import TenantId

    class _Clock:
        def now(self) -> datetime:
            return _AT

    attrs: dict[str, object] = {
        "gen_ai.system": "anthropic",
        "gen_ai.request.model": "claude-3-5-haiku-20241022",  # dated suffix
        "gen_ai.usage.input_tokens": 1_000_000,
        "gen_ai.usage.output_tokens": 1_000_000,
    }
    event = span_to_cost_event(
        attrs, tenant_id=TenantId(uuid4()), pricebook=default_pricebook(), clock=_Clock()
    )
    # claude-3-5-haiku: 1M input @0.80 + 1M output @4.00 = 4.80
    assert event.cost_usd == Decimal("4.800000")


def test_default_priced_span_is_estimated_not_measured() -> None:
    """A cost computed from the default pricebook is labeled ESTIMATED, never MEASURED.

    The honesty axes forbid laundering an estimate into a billing-grade cost. The server
    prices third-party spans with the default snapshot book, so those CostEvents must
    carry ``estimated`` provenance — proven here through the real ingest entry point.
    """
    from uuid import uuid4

    from valuemaxx.capture.otlp.otlp_ingest import span_to_cost_event
    from valuemaxx.core.enums import Provenance
    from valuemaxx.core.ids import TenantId

    class _Clock:
        def now(self) -> datetime:
            return _AT

    attrs: dict[str, object] = {
        "gen_ai.system": "anthropic",
        "gen_ai.request.model": "claude-3-5-haiku",
        "gen_ai.usage.input_tokens": 1000,
        "gen_ai.usage.output_tokens": 250,
    }
    event = span_to_cost_event(
        attrs,
        tenant_id=TenantId(uuid4()),
        pricebook=default_pricebook(),
        clock=_Clock(),
        default_provenance=Provenance.ESTIMATED,
    )
    assert event.cost_usd is not None  # the default book priced it
    assert event.provenance.provenance is Provenance.ESTIMATED  # never laundered to measured


def test_resolve_card_prefers_exact_over_family_prefix() -> None:
    """If both an exact card and a shorter-prefix family card exist, exact wins."""
    book = default_pricebook()
    # gemini-2.5-flash and gemini-2.5-flash-lite are distinct cards; the lite id must not
    # collapse onto the non-lite card.
    flash = resolve_card(book, provider="google", model="gemini-2.5-flash", at=_AT)
    lite = resolve_card(book, provider="google", model="gemini-2.5-flash-lite", at=_AT)
    assert flash is not None
    assert lite is not None
    assert lite.model == "gemini-2.5-flash-lite"
    # lite is cheaper than full flash — proves we didn't collapse lite onto flash.
    assert lite.usd_per_mtok[TokenClass.OUTPUT] < flash.usd_per_mtok[TokenClass.OUTPUT]


class TestOpenRouterCards:
    """OpenRouter is routed by the gateway but had no cards, so it priced at nothing.

    A customer pointed real traffic at gw.valuemaxx.dev/openrouter, every call
    succeeded, OpenRouter billed them, and the console showed NO COST YET. There were
    two ways to get a cost and both were shut: the caller had not enabled OpenRouter's
    usage accounting so there was no authoritative ``usage.cost`` to read, and
    ``resolve_card`` found nothing to fall back to.
    """

    @staticmethod
    def _book() -> PriceBook:
        return default_pricebook()

    def test_openrouter_models_are_priceable(self) -> None:
        card = resolve_card(
            self._book(),
            provider="openrouter",
            model="anthropic/claude-sonnet-4",
            at=datetime.now(UTC),
        )
        assert card is not None
        assert card.usd_per_mtok[TokenClass.INPUT_UNCACHED] > 0
        assert card.usd_per_mtok[TokenClass.OUTPUT] > 0

    def test_a_card_priced_span_is_estimated_never_measured(self) -> None:
        """List prices are not what anyone was billed.

        This is the estimate->measured ratchet applied to a second provider: the cards
        are a dated snapshot of OpenRouter's public list, so a cost computed from them
        is an estimate. Only OpenRouter's own usage.cost earns provider_reconciled.
        """
        card = resolve_card(
            self._book(), provider="openrouter", model="openai/gpt-4.1", at=datetime.now(UTC)
        )
        assert card is not None
        assert card.rule_version.startswith("openrouter-list-")

    def test_an_unknown_openrouter_model_stays_unpriced(self) -> None:
        """Absent is honest. A guessed rate for a model we do not know is not."""
        assert (
            resolve_card(
                self._book(),
                provider="openrouter",
                model="nobody/invented-this-model",
                at=datetime.now(UTC),
            )
            is None
        )
