from research_rig.config import get_settings
from research_rig.providers.base import MarketDataProvider


def get_provider() -> MarketDataProvider:
    if get_settings().data_provider == "schwab":
        from research_rig.providers.schwab import SchwabProvider

        return SchwabProvider()
    from research_rig.providers.mock import MockProvider

    return MockProvider()
