"""A plugin provider prices its own route through ``ProviderProfile.get_pricing_entry``."""
from decimal import Decimal

import pytest

from agent.usage_pricing import CanonicalUsage, PricingEntry, estimate_usage_cost, get_pricing_entry, has_known_pricing


class _Profile:
    def __init__(self, entry=None, boom=False):
        self.entry, self.boom = entry, boom

    def get_pricing_entry(self, model):
        if self.boom:
            raise RuntimeError("plugin bug")
        return self.entry if model == "upstream-model" else None

    def get_usage_cost(self, model, usage):
        return None


_ENTRY = PricingEntry(
    input_cost_per_million=Decimal(5), output_cost_per_million=Decimal(25),
    cache_read_cost_per_million=Decimal("0.5"), cache_write_cost_per_million=Decimal("6.25"),
    source="official_docs_snapshot",
)


@pytest.fixture
def profiles(monkeypatch):
    table = {}
    monkeypatch.setattr("providers.get_provider_profile", lambda name: table.get(name))
    monkeypatch.setattr("agent.usage_pricing.fetch_endpoint_model_metadata", lambda *_a, **_k: {})
    return table


def test_plugin_route_is_priced_by_its_profile(profiles):
    profiles["my-router"] = _Profile(_ENTRY)
    assert get_pricing_entry("upstream-model", provider="my-router", base_url="https://router.invalid/v1") is _ENTRY
    assert has_known_pricing("upstream-model", "my-router", "https://router.invalid/v1")
    cost = estimate_usage_cost("upstream-model", CanonicalUsage(input_tokens=1_000_000, cache_read_tokens=1_000_000),
                               provider="my-router", base_url="https://router.invalid/v1")
    assert cost.amount_usd == Decimal("5.5")


def test_unpriced_model_and_unknown_route_fall_back_to_builtin_lookup(profiles):
    profiles["my-router"] = _Profile(_ENTRY)
    assert get_pricing_entry("other-model", provider="my-router", base_url="https://router.invalid/v1") is None
    assert get_pricing_entry("other-model", provider="nobody", base_url="https://router.invalid/v1") is None


def test_broken_hook_falls_back_instead_of_raising(profiles):
    profiles["my-router"] = _Profile(boom=True)
    assert get_pricing_entry("upstream-model", provider="my-router", base_url="https://router.invalid/v1") is None


def test_non_entry_return_is_ignored(profiles):
    profiles["my-router"] = _Profile({"input_cost_per_million": 1})
    assert get_pricing_entry("upstream-model", provider="my-router", base_url="https://router.invalid/v1") is None
