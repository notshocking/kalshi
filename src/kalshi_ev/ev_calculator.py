"""Expected Value (EV) calculation engine for Kalshi markets."""

from dataclasses import dataclass
from typing import Optional

import numpy as np

from .models import EVOpportunity, Market, Orderbook, OrderSide


@dataclass
class FairValueEstimate:
    """Estimate of fair value for a market."""

    value: float  # 0-1 probability
    confidence: float  # 0-1 confidence in the estimate
    method: str  # Method used to estimate
    reasoning: Optional[str] = None


class EVCalculator:
    """Calculator for expected value of Kalshi bets."""

    def __init__(
        self,
        min_edge: float = 0.05,
        min_ev: float = 0.02,
        min_confidence: float = 0.3,
        use_orderbook_imbalance: bool = True,
        use_volume_weighting: bool = True,
    ):
        """Initialize the EV calculator.

        Args:
            min_edge: Minimum edge over market price to consider +EV
            min_ev: Minimum expected value to consider an opportunity
            min_confidence: Minimum confidence to consider an opportunity
            use_orderbook_imbalance: Use orderbook imbalance in fair value estimation
            use_volume_weighting: Weight estimates by volume
        """
        self.min_edge = min_edge
        self.min_ev = min_ev
        self.min_confidence = min_confidence
        self.use_orderbook_imbalance = use_orderbook_imbalance
        self.use_volume_weighting = use_volume_weighting

    def estimate_fair_value_from_market(
        self,
        market: Market,
        orderbook: Optional[Orderbook] = None,
    ) -> FairValueEstimate:
        """Estimate fair value from market data.

        This uses multiple signals to estimate fair value:
        1. Mid-price from bid/ask
        2. Last trade price
        3. Orderbook imbalance (if available)

        Args:
            market: Market data
            orderbook: Optional orderbook data

        Returns:
            Fair value estimate
        """
        estimates = []
        weights = []

        # 1. Mid-price estimate
        if market.yes_bid is not None and market.yes_ask is not None:
            mid = (market.yes_bid + market.yes_ask) / 200  # Convert to 0-1
            spread = market.yes_ask - market.yes_bid
            # Tighter spread = higher confidence
            spread_confidence = max(0.1, 1 - spread / 50)
            estimates.append(mid)
            weights.append(spread_confidence)

        # 2. Last trade price
        if market.last_price is not None:
            last = market.last_price / 100
            # Last price is less reliable for illiquid markets
            volume_factor = min(1.0, (market.volume_24h or 0) / 1000)
            estimates.append(last)
            weights.append(0.3 * volume_factor)

        # 3. Orderbook imbalance
        if orderbook and self.use_orderbook_imbalance:
            imbalance = self._calculate_orderbook_imbalance(orderbook)
            if imbalance is not None:
                # Imbalance suggests directional pressure
                # Positive imbalance = more yes buying interest
                estimates.append(0.5 + imbalance * 0.3)
                weights.append(0.2)

        if not estimates:
            return FairValueEstimate(
                value=0.5,
                confidence=0.0,
                method="default",
                reasoning="No market data available",
            )

        # Weighted average
        weights = np.array(weights)
        estimates = np.array(estimates)
        weights = weights / weights.sum()
        fair_value = float(np.clip(np.average(estimates, weights=weights), 0.01, 0.99))

        # Confidence based on data quality
        confidence = min(0.9, sum(weights) / 2)
        if market.spread and market.spread > 20:
            confidence *= 0.7  # Wide spread reduces confidence
        if (market.volume_24h or 0) < 100:
            confidence *= 0.5  # Low volume reduces confidence

        return FairValueEstimate(
            value=fair_value,
            confidence=float(confidence),
            method="market_data",
            reasoning=f"Mid: {estimates[0]:.2f}" if len(estimates) > 0 else None,
        )

    def _calculate_orderbook_imbalance(self, orderbook: Orderbook) -> Optional[float]:
        """Calculate orderbook imbalance.

        Returns a value between -1 and 1:
        - Positive = more yes bid pressure (bullish)
        - Negative = more no bid pressure (bearish)
        """
        yes_bid_value = sum(level.price * level.quantity for level in orderbook.yes_bids)
        no_bid_value = sum(level.price * level.quantity for level in orderbook.no_bids)

        total = yes_bid_value + no_bid_value
        if total == 0:
            return None

        return (yes_bid_value - no_bid_value) / total

    def calculate_ev(
        self,
        price: int,
        fair_value: float,
        side: OrderSide,
    ) -> float:
        """Calculate expected value of a bet.

        Args:
            price: Entry price in cents (1-99)
            fair_value: Estimated fair probability (0-1)
            side: YES or NO

        Returns:
            Expected value per dollar wagered
        """
        price_decimal = price / 100

        if side == OrderSide.YES:
            # Buying YES at price
            # Win: get $1, paid price
            # Lose: lose price
            win_payout = 1 - price_decimal  # Net win
            lose_amount = price_decimal  # Net loss
            ev = fair_value * win_payout - (1 - fair_value) * lose_amount
        else:
            # Buying NO at price (which is 100 - yes_price)
            # Win: get $1, paid price
            # Lose: lose price
            win_payout = 1 - price_decimal
            lose_amount = price_decimal
            ev = (1 - fair_value) * win_payout - fair_value * lose_amount

        return ev

    def find_opportunities(
        self,
        market: Market,
        fair_value: FairValueEstimate,
        orderbook: Optional[Orderbook] = None,
    ) -> list[EVOpportunity]:
        """Find +EV opportunities in a market.

        Args:
            market: Market data
            fair_value: Fair value estimate
            orderbook: Optional orderbook data

        Returns:
            List of +EV opportunities
        """
        opportunities = []

        if fair_value.confidence < self.min_confidence:
            return opportunities

        # Check YES side
        if market.yes_ask is not None:
            yes_price = market.yes_ask
            ev = self.calculate_ev(yes_price, fair_value.value, OrderSide.YES)
            edge = fair_value.value - (yes_price / 100)

            if ev >= self.min_ev and edge >= self.min_edge:
                opportunities.append(
                    EVOpportunity(
                        ticker=market.ticker,
                        title=market.title,
                        side=OrderSide.YES,
                        price=yes_price,
                        fair_value=fair_value.value,
                        ev=ev,
                        ev_percent=ev * 100,
                        confidence=fair_value.confidence,
                        edge=edge,
                        volume_24h=market.volume_24h,
                        spread=market.spread,
                        close_time=market.close_time,
                        reasoning=fair_value.reasoning,
                    )
                )

        # Check NO side
        if market.no_ask is not None:
            no_price = market.no_ask
            no_fair_value = 1 - fair_value.value
            ev = self.calculate_ev(no_price, fair_value.value, OrderSide.NO)
            edge = no_fair_value - (no_price / 100)

            if ev >= self.min_ev and edge >= self.min_edge:
                opportunities.append(
                    EVOpportunity(
                        ticker=market.ticker,
                        title=market.title,
                        side=OrderSide.NO,
                        price=no_price,
                        fair_value=fair_value.value,
                        ev=ev,
                        ev_percent=ev * 100,
                        confidence=fair_value.confidence,
                        edge=edge,
                        volume_24h=market.volume_24h,
                        spread=market.spread,
                        close_time=market.close_time,
                        reasoning=fair_value.reasoning,
                    )
                )

        return opportunities

    def analyze_arbitrage(
        self,
        markets: list[Market],
    ) -> list[dict]:
        """Find arbitrage opportunities across related markets.

        Looks for cases where you can bet on all outcomes for guaranteed profit.

        Args:
            markets: List of markets (should be related, e.g., same event)

        Returns:
            List of arbitrage opportunities
        """
        arbitrage_opps = []

        # Group markets by event
        event_groups: dict[str, list[Market]] = {}
        for market in markets:
            if market.event_ticker:
                if market.event_ticker not in event_groups:
                    event_groups[market.event_ticker] = []
                event_groups[market.event_ticker].append(market)

        for event_ticker, event_markets in event_groups.items():
            if len(event_markets) < 2:
                continue

            # Calculate total implied probability
            total_yes_ask = 0
            total_no_ask = 0
            valid = True

            for m in event_markets:
                if m.yes_ask is None or m.no_ask is None:
                    valid = False
                    break
                total_yes_ask += m.yes_ask
                total_no_ask += m.no_ask

            if not valid:
                continue

            # Arbitrage exists if total implied probability < 100%
            # For mutually exclusive outcomes
            if len(event_markets) == 2:
                # Binary event
                m1, m2 = event_markets
                if m1.yes_ask and m2.yes_ask:
                    combined = m1.yes_ask + m2.yes_ask
                    if combined < 100:
                        arbitrage_opps.append(
                            {
                                "event": event_ticker,
                                "type": "binary_underpriced",
                                "markets": [m1.ticker, m2.ticker],
                                "profit_percent": (100 - combined) / combined * 100,
                            }
                        )

        return arbitrage_opps


class ExternalFairValueProvider:
    """Provider for external fair value estimates.

    This can be extended to integrate with:
    - Polling aggregators (538, RCP, etc.)
    - Other prediction markets (Polymarket, PredictIt)
    - Custom models
    """

    def __init__(self):
        self._cache: dict[str, FairValueEstimate] = {}

    def get_fair_value(self, ticker: str) -> Optional[FairValueEstimate]:
        """Get external fair value estimate for a market.

        Args:
            ticker: Market ticker

        Returns:
            Fair value estimate or None
        """
        return self._cache.get(ticker)

    def set_fair_value(
        self,
        ticker: str,
        value: float,
        confidence: float,
        source: str,
        reasoning: Optional[str] = None,
    ):
        """Set an external fair value estimate.

        Args:
            ticker: Market ticker
            value: Fair value (0-1)
            confidence: Confidence (0-1)
            source: Source of the estimate
            reasoning: Optional reasoning
        """
        self._cache[ticker] = FairValueEstimate(
            value=value,
            confidence=confidence,
            method=source,
            reasoning=reasoning,
        )

    def load_from_polls(self, poll_data: dict[str, float]):
        """Load fair values from polling data.

        Args:
            poll_data: Dict of ticker -> probability from polls
        """
        for ticker, prob in poll_data.items():
            self.set_fair_value(
                ticker=ticker,
                value=prob,
                confidence=0.6,  # Polls have moderate confidence
                source="polls",
                reasoning="Based on polling average",
            )
