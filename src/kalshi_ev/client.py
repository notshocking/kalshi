"""Kalshi API client for fetching market data."""

import hashlib
import hmac
import time
from datetime import datetime
from typing import Optional

import httpx

from .models import Market, MarketStatus, Orderbook, OrderbookLevel


class KalshiClient:
    """Client for interacting with the Kalshi API."""

    BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"
    DEMO_URL = "https://demo-api.kalshi.co/trade-api/v2"

    def __init__(
        self,
        email: Optional[str] = None,
        password: Optional[str] = None,
        api_key: Optional[str] = None,
        private_key: Optional[str] = None,
        use_demo: bool = False,
    ):
        """Initialize the Kalshi client.

        Args:
            email: Kalshi account email (for password auth)
            password: Kalshi account password (for password auth)
            api_key: API key ID (for API key auth - recommended)
            private_key: Private key for API key auth (RSA private key)
            use_demo: Use demo environment instead of production
        """
        self.base_url = self.DEMO_URL if use_demo else self.BASE_URL
        self.email = email
        self.password = password
        self.api_key = api_key
        self.private_key = private_key
        self._token: Optional[str] = None
        self._token_expiry: Optional[datetime] = None
        self._client = httpx.Client(timeout=30.0)

    def _get_headers(self, method: str = "GET", path: str = "") -> dict:
        """Get headers for API requests."""
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        # Use API key authentication if available
        if self.api_key and self.private_key:
            timestamp = str(int(time.time() * 1000))
            # Create signature for API key auth
            msg = timestamp + method + path
            try:
                from cryptography.hazmat.primitives import hashes, serialization
                from cryptography.hazmat.primitives.asymmetric import padding

                private_key = serialization.load_pem_private_key(
                    self.private_key.encode(), password=None
                )
                signature = private_key.sign(
                    msg.encode(),
                    padding.PKCS1v15(),
                    hashes.SHA256(),
                )
                import base64

                sig_b64 = base64.b64encode(signature).decode()
                headers["KALSHI-ACCESS-KEY"] = self.api_key
                headers["KALSHI-ACCESS-SIGNATURE"] = sig_b64
                headers["KALSHI-ACCESS-TIMESTAMP"] = timestamp
            except ImportError:
                # Fall back to token auth if cryptography not available
                pass

        # Use token if we have one
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"

        return headers

    def login(self) -> bool:
        """Login to Kalshi and get an access token.

        Returns:
            True if login successful, False otherwise.
        """
        if not self.email or not self.password:
            return False

        try:
            response = self._client.post(
                f"{self.base_url}/login",
                json={"email": self.email, "password": self.password},
                headers={"Content-Type": "application/json"},
            )
            response.raise_for_status()
            data = response.json()
            self._token = data.get("token")
            return self._token is not None
        except Exception as e:
            print(f"Login failed: {e}")
            return False

    def get_markets(
        self,
        limit: int = 100,
        cursor: Optional[str] = None,
        event_ticker: Optional[str] = None,
        series_ticker: Optional[str] = None,
        status: Optional[str] = None,
        tickers: Optional[list[str]] = None,
    ) -> tuple[list[Market], Optional[str]]:
        """Get markets from Kalshi.

        Args:
            limit: Maximum number of markets to return
            cursor: Pagination cursor
            event_ticker: Filter by event ticker
            series_ticker: Filter by series ticker
            status: Filter by status (open, closed, settled)
            tickers: List of specific tickers to fetch

        Returns:
            Tuple of (list of markets, next cursor)
        """
        params = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        if event_ticker:
            params["event_ticker"] = event_ticker
        if series_ticker:
            params["series_ticker"] = series_ticker
        if status:
            params["status"] = status
        if tickers:
            params["tickers"] = ",".join(tickers)

        path = "/markets"
        try:
            response = self._client.get(
                f"{self.base_url}{path}",
                params=params,
                headers=self._get_headers("GET", path),
            )
            response.raise_for_status()
            data = response.json()

            markets = []
            for m in data.get("markets", []):
                try:
                    market = Market(
                        ticker=m.get("ticker", ""),
                        title=m.get("title", ""),
                        subtitle=m.get("subtitle"),
                        status=MarketStatus(m.get("status", "open")),
                        yes_bid=m.get("yes_bid"),
                        yes_ask=m.get("yes_ask"),
                        no_bid=m.get("no_bid"),
                        no_ask=m.get("no_ask"),
                        last_price=m.get("last_price"),
                        volume=m.get("volume"),
                        volume_24h=m.get("volume_24h"),
                        open_interest=m.get("open_interest"),
                        close_time=(
                            datetime.fromisoformat(m["close_time"].replace("Z", "+00:00"))
                            if m.get("close_time")
                            else None
                        ),
                        expiration_time=(
                            datetime.fromisoformat(m["expiration_time"].replace("Z", "+00:00"))
                            if m.get("expiration_time")
                            else None
                        ),
                        category=m.get("category"),
                        event_ticker=m.get("event_ticker"),
                    )
                    markets.append(market)
                except Exception as e:
                    # Skip malformed market data
                    continue

            return markets, data.get("cursor")

        except Exception as e:
            print(f"Error fetching markets: {e}")
            return [], None

    def get_all_open_markets(self, max_markets: int = 1000) -> list[Market]:
        """Get all open markets.

        Args:
            max_markets: Maximum number of markets to fetch

        Returns:
            List of open markets
        """
        all_markets = []
        cursor = None

        while len(all_markets) < max_markets:
            markets, cursor = self.get_markets(
                limit=min(100, max_markets - len(all_markets)),
                cursor=cursor,
                status="open",
            )
            all_markets.extend(markets)

            if not cursor or not markets:
                break

        return all_markets

    def get_market(self, ticker: str) -> Optional[Market]:
        """Get a single market by ticker.

        Args:
            ticker: Market ticker

        Returns:
            Market object or None
        """
        path = f"/markets/{ticker}"
        try:
            response = self._client.get(
                f"{self.base_url}{path}",
                headers=self._get_headers("GET", path),
            )
            response.raise_for_status()
            data = response.json()
            m = data.get("market", {})

            return Market(
                ticker=m.get("ticker", ""),
                title=m.get("title", ""),
                subtitle=m.get("subtitle"),
                status=MarketStatus(m.get("status", "open")),
                yes_bid=m.get("yes_bid"),
                yes_ask=m.get("yes_ask"),
                no_bid=m.get("no_bid"),
                no_ask=m.get("no_ask"),
                last_price=m.get("last_price"),
                volume=m.get("volume"),
                volume_24h=m.get("volume_24h"),
                open_interest=m.get("open_interest"),
                close_time=(
                    datetime.fromisoformat(m["close_time"].replace("Z", "+00:00"))
                    if m.get("close_time")
                    else None
                ),
                expiration_time=(
                    datetime.fromisoformat(m["expiration_time"].replace("Z", "+00:00"))
                    if m.get("expiration_time")
                    else None
                ),
                category=m.get("category"),
                event_ticker=m.get("event_ticker"),
            )
        except Exception as e:
            print(f"Error fetching market {ticker}: {e}")
            return None

    def get_orderbook(self, ticker: str, depth: int = 10) -> Optional[Orderbook]:
        """Get orderbook for a market.

        Args:
            ticker: Market ticker
            depth: Orderbook depth

        Returns:
            Orderbook object or None
        """
        path = f"/markets/{ticker}/orderbook"
        try:
            response = self._client.get(
                f"{self.base_url}{path}",
                params={"depth": depth},
                headers=self._get_headers("GET", path),
            )
            response.raise_for_status()
            data = response.json()
            ob = data.get("orderbook", {})

            yes_bids = [
                OrderbookLevel(price=level[0], quantity=level[1])
                for level in ob.get("yes", [])
                if len(level) >= 2 and level[1] > 0
            ]
            no_bids = [
                OrderbookLevel(price=level[0], quantity=level[1])
                for level in ob.get("no", [])
                if len(level) >= 2 and level[1] > 0
            ]

            # Yes asks are derived from no bids and vice versa
            yes_asks = [
                OrderbookLevel(price=100 - level.price, quantity=level.quantity)
                for level in no_bids
            ]
            no_asks = [
                OrderbookLevel(price=100 - level.price, quantity=level.quantity)
                for level in yes_bids
            ]

            return Orderbook(
                ticker=ticker,
                yes_bids=yes_bids,
                yes_asks=yes_asks,
                no_bids=no_bids,
                no_asks=no_asks,
            )
        except Exception as e:
            print(f"Error fetching orderbook for {ticker}: {e}")
            return None

    def get_events(
        self, limit: int = 100, status: Optional[str] = None, cursor: Optional[str] = None
    ) -> tuple[list[dict], Optional[str]]:
        """Get events from Kalshi.

        Args:
            limit: Maximum number of events
            status: Filter by status
            cursor: Pagination cursor

        Returns:
            Tuple of (list of events, next cursor)
        """
        params = {"limit": limit}
        if status:
            params["status"] = status
        if cursor:
            params["cursor"] = cursor

        path = "/events"
        try:
            response = self._client.get(
                f"{self.base_url}{path}",
                params=params,
                headers=self._get_headers("GET", path),
            )
            response.raise_for_status()
            data = response.json()
            return data.get("events", []), data.get("cursor")
        except Exception as e:
            print(f"Error fetching events: {e}")
            return [], None

    def close(self):
        """Close the HTTP client."""
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
