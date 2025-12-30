"""Pydantic models for Kalshi API data structures."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class MarketStatus(str, Enum):
    """Market status enum."""

    OPEN = "open"
    CLOSED = "closed"
    SETTLED = "settled"


class OrderSide(str, Enum):
    """Order side enum."""

    YES = "yes"
    NO = "no"


class Market(BaseModel):
    """Kalshi market model."""

    ticker: str
    title: str
    subtitle: Optional[str] = None
    status: MarketStatus
    yes_bid: Optional[int] = Field(None, description="Best yes bid in cents")
    yes_ask: Optional[int] = Field(None, description="Best yes ask in cents")
    no_bid: Optional[int] = Field(None, description="Best no bid in cents")
    no_ask: Optional[int] = Field(None, description="Best no ask in cents")
    last_price: Optional[int] = Field(None, description="Last trade price in cents")
    volume: Optional[int] = Field(None, description="24h volume")
    volume_24h: Optional[int] = Field(None, description="24h volume")
    open_interest: Optional[int] = Field(None, description="Open interest")
    close_time: Optional[datetime] = None
    expiration_time: Optional[datetime] = None
    category: Optional[str] = None
    event_ticker: Optional[str] = None

    @property
    def yes_mid(self) -> Optional[float]:
        """Calculate yes mid price."""
        if self.yes_bid is not None and self.yes_ask is not None:
            return (self.yes_bid + self.yes_ask) / 2
        return None

    @property
    def spread(self) -> Optional[int]:
        """Calculate bid-ask spread."""
        if self.yes_bid is not None and self.yes_ask is not None:
            return self.yes_ask - self.yes_bid
        return None


class OrderbookLevel(BaseModel):
    """Single level in the orderbook."""

    price: int = Field(..., description="Price in cents (1-99)")
    quantity: int = Field(..., description="Number of contracts")


class Orderbook(BaseModel):
    """Orderbook for a market."""

    ticker: str
    yes_bids: list[OrderbookLevel] = Field(default_factory=list)
    yes_asks: list[OrderbookLevel] = Field(default_factory=list)
    no_bids: list[OrderbookLevel] = Field(default_factory=list)
    no_asks: list[OrderbookLevel] = Field(default_factory=list)

    @property
    def best_yes_bid(self) -> Optional[int]:
        """Get best yes bid price."""
        if self.yes_bids:
            return max(level.price for level in self.yes_bids)
        return None

    @property
    def best_yes_ask(self) -> Optional[int]:
        """Get best yes ask price."""
        if self.yes_asks:
            return min(level.price for level in self.yes_asks)
        return None

    @property
    def best_no_bid(self) -> Optional[int]:
        """Get best no bid price."""
        if self.no_bids:
            return max(level.price for level in self.no_bids)
        return None

    @property
    def best_no_ask(self) -> Optional[int]:
        """Get best no ask price."""
        if self.no_asks:
            return min(level.price for level in self.no_asks)
        return None


class EVOpportunity(BaseModel):
    """Represents a positive EV betting opportunity."""

    ticker: str
    title: str
    side: OrderSide
    price: int = Field(..., description="Entry price in cents")
    fair_value: float = Field(..., description="Estimated fair value (0-1)")
    ev: float = Field(..., description="Expected value per dollar")
    ev_percent: float = Field(..., description="EV as percentage")
    confidence: float = Field(..., description="Confidence in the estimate (0-1)")
    edge: float = Field(..., description="Edge over the market")
    volume_24h: Optional[int] = None
    spread: Optional[int] = None
    close_time: Optional[datetime] = None
    reasoning: Optional[str] = None

    @property
    def kelly_fraction(self) -> float:
        """Calculate Kelly criterion fraction for optimal bet sizing."""
        if self.fair_value <= 0 or self.fair_value >= 1:
            return 0.0
        p = self.fair_value
        price_decimal = self.price / 100
        # Kelly = (p * b - q) / b where b is odds, q is 1-p
        if self.side == OrderSide.YES:
            b = (100 - self.price) / self.price  # Payout odds
        else:
            b = self.price / (100 - self.price)
        q = 1 - p
        kelly = (p * b - q) / b if b > 0 else 0
        return max(0, kelly)
