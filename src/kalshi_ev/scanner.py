"""Market scanner for finding +EV opportunities on Kalshi."""

import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from .client import KalshiClient
from .ev_calculator import EVCalculator, ExternalFairValueProvider, FairValueEstimate
from .models import EVOpportunity, Market


@dataclass
class ScanConfig:
    """Configuration for market scanning."""

    min_volume: int = 0  # Minimum 24h volume
    min_open_interest: int = 0  # Minimum open interest
    max_spread: int = 50  # Maximum bid-ask spread in cents
    min_ev_percent: float = 2.0  # Minimum EV percentage
    min_edge: float = 0.03  # Minimum edge
    min_confidence: float = 0.3  # Minimum confidence
    include_categories: list[str] = field(default_factory=list)  # Categories to include
    exclude_categories: list[str] = field(default_factory=list)  # Categories to exclude
    fetch_orderbook: bool = True  # Whether to fetch orderbook data
    max_markets: int = 500  # Maximum markets to scan


@dataclass
class ScanResult:
    """Result of a market scan."""

    opportunities: list[EVOpportunity]
    markets_scanned: int
    markets_with_opportunities: int
    scan_time: float
    timestamp: datetime


class MarketScanner:
    """Scanner for finding +EV betting opportunities."""

    def __init__(
        self,
        client: KalshiClient,
        config: Optional[ScanConfig] = None,
        fair_value_provider: Optional[ExternalFairValueProvider] = None,
    ):
        """Initialize the scanner.

        Args:
            client: Kalshi API client
            config: Scan configuration
            fair_value_provider: Optional external fair value provider
        """
        self.client = client
        self.config = config or ScanConfig()
        self.fair_value_provider = fair_value_provider
        self.ev_calculator = EVCalculator(
            min_edge=self.config.min_edge,
            min_ev=self.config.min_ev_percent / 100,
            min_confidence=self.config.min_confidence,
        )
        self._on_progress: Optional[Callable[[int, int], None]] = None

    def set_progress_callback(self, callback: Callable[[int, int], None]):
        """Set a callback for progress updates.

        Args:
            callback: Function that takes (current, total) arguments
        """
        self._on_progress = callback

    def _filter_market(self, market: Market) -> bool:
        """Check if a market passes the filters.

        Args:
            market: Market to check

        Returns:
            True if market passes filters
        """
        # Volume filter
        if (market.volume_24h or 0) < self.config.min_volume:
            return False

        # Open interest filter
        if (market.open_interest or 0) < self.config.min_open_interest:
            return False

        # Spread filter
        if market.spread is not None and market.spread > self.config.max_spread:
            return False

        # Category filters
        if self.config.include_categories:
            if market.category not in self.config.include_categories:
                return False

        if self.config.exclude_categories:
            if market.category in self.config.exclude_categories:
                return False

        # Must have valid pricing
        if market.yes_ask is None and market.no_ask is None:
            return False

        return True

    def _get_fair_value(self, market: Market) -> FairValueEstimate:
        """Get fair value estimate for a market.

        Checks external provider first, falls back to market-based estimate.

        Args:
            market: Market to estimate

        Returns:
            Fair value estimate
        """
        # Check external provider first
        if self.fair_value_provider:
            external = self.fair_value_provider.get_fair_value(market.ticker)
            if external:
                return external

        # Fall back to market-based estimate
        orderbook = None
        if self.config.fetch_orderbook:
            orderbook = self.client.get_orderbook(market.ticker)

        return self.ev_calculator.estimate_fair_value_from_market(market, orderbook)

    def scan(self) -> ScanResult:
        """Scan all markets for +EV opportunities.

        Returns:
            Scan result with opportunities found
        """
        start_time = time.time()
        all_opportunities: list[EVOpportunity] = []
        markets_with_opps = set()

        # Fetch all open markets
        markets = self.client.get_all_open_markets(max_markets=self.config.max_markets)
        total_markets = len(markets)

        for i, market in enumerate(markets):
            if self._on_progress:
                self._on_progress(i + 1, total_markets)

            # Apply filters
            if not self._filter_market(market):
                continue

            # Get fair value estimate
            fair_value = self._get_fair_value(market)

            # Get orderbook for better analysis
            orderbook = None
            if self.config.fetch_orderbook:
                orderbook = self.client.get_orderbook(market.ticker)

            # Find opportunities
            opps = self.ev_calculator.find_opportunities(market, fair_value, orderbook)

            if opps:
                all_opportunities.extend(opps)
                markets_with_opps.add(market.ticker)

        # Sort by EV
        all_opportunities.sort(key=lambda x: x.ev_percent, reverse=True)

        scan_time = time.time() - start_time

        return ScanResult(
            opportunities=all_opportunities,
            markets_scanned=total_markets,
            markets_with_opportunities=len(markets_with_opps),
            scan_time=scan_time,
            timestamp=datetime.now(),
        )

    def scan_market(self, ticker: str) -> list[EVOpportunity]:
        """Scan a specific market for opportunities.

        Args:
            ticker: Market ticker

        Returns:
            List of opportunities
        """
        market = self.client.get_market(ticker)
        if not market:
            return []

        fair_value = self._get_fair_value(market)
        orderbook = self.client.get_orderbook(ticker) if self.config.fetch_orderbook else None

        return self.ev_calculator.find_opportunities(market, fair_value, orderbook)

    def find_arbitrage(self) -> list[dict]:
        """Find arbitrage opportunities across markets.

        Returns:
            List of arbitrage opportunities
        """
        markets = self.client.get_all_open_markets(max_markets=self.config.max_markets)
        return self.ev_calculator.analyze_arbitrage(markets)


class ContinuousScanner:
    """Continuous market scanner that runs periodically."""

    def __init__(
        self,
        scanner: MarketScanner,
        interval_seconds: int = 60,
        on_opportunity: Optional[Callable[[EVOpportunity], None]] = None,
    ):
        """Initialize continuous scanner.

        Args:
            scanner: Market scanner
            interval_seconds: Seconds between scans
            on_opportunity: Callback for new opportunities
        """
        self.scanner = scanner
        self.interval_seconds = interval_seconds
        self.on_opportunity = on_opportunity
        self._running = False
        self._seen_opportunities: set[str] = set()

    def _opportunity_key(self, opp: EVOpportunity) -> str:
        """Generate unique key for an opportunity."""
        return f"{opp.ticker}:{opp.side}:{opp.price}"

    def run(self, max_iterations: Optional[int] = None):
        """Run continuous scanning.

        Args:
            max_iterations: Maximum number of scan iterations (None for infinite)
        """
        self._running = True
        iteration = 0

        while self._running:
            if max_iterations and iteration >= max_iterations:
                break

            result = self.scanner.scan()

            # Report new opportunities
            for opp in result.opportunities:
                key = self._opportunity_key(opp)
                if key not in self._seen_opportunities:
                    self._seen_opportunities.add(key)
                    if self.on_opportunity:
                        self.on_opportunity(opp)

            iteration += 1

            if self._running and (not max_iterations or iteration < max_iterations):
                time.sleep(self.interval_seconds)

    def stop(self):
        """Stop continuous scanning."""
        self._running = False
