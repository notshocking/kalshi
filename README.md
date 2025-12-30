# Kalshi EV Finder

Find positive expected value (+EV) betting opportunities on [Kalshi](https://kalshi.com) prediction markets.

## Features

- **Market Scanning**: Automatically scan all open markets for +EV opportunities
- **EV Calculation**: Calculate expected value based on market prices and fair value estimates
- **Orderbook Analysis**: Use orderbook data to improve fair value estimates
- **Arbitrage Detection**: Find arbitrage opportunities across related markets
- **Continuous Monitoring**: Watch mode for real-time opportunity alerts
- **Kelly Criterion**: Calculate optimal bet sizing using Kelly criterion
- **Rich CLI**: Beautiful terminal output with tables and progress bars

## Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/kalshi-ev-finder.git
cd kalshi-ev-finder

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install the package
pip install -e .
```

## Configuration

Create a `.env` file with your Kalshi credentials:

```bash
cp .env.example .env
# Edit .env with your credentials
```

### Authentication Options

**Option 1: Email/Password**
```
KALSHI_EMAIL=your-email@example.com
KALSHI_PASSWORD=your-password
```

**Option 2: API Key (Recommended)**
```
KALSHI_API_KEY=your-api-key-id
KALSHI_PRIVATE_KEY=your-private-key
```

Generate API keys at [kalshi.com/account/api](https://kalshi.com/account/api).

## Usage

### Scan Markets

```bash
# Scan all markets for +EV opportunities
kalshi-ev scan

# Scan with filters
kalshi-ev scan --min-ev 5 --min-volume 100

# Scan specific market
kalshi-ev scan --ticker KXBTC-24DEC31
```

### Watch Mode

```bash
# Continuously monitor for new opportunities
kalshi-ev watch

# Custom interval (seconds)
kalshi-ev watch --interval 30 --min-ev 3
```

### Find Arbitrage

```bash
# Find arbitrage opportunities
kalshi-ev arbitrage
```

### Command Line Options

```
kalshi-ev scan [OPTIONS]

Options:
  --ticker TEXT       Specific market ticker to scan
  --min-volume INT    Minimum 24h volume (default: 0)
  --min-ev FLOAT      Minimum EV percentage (default: 2.0)
  --min-edge FLOAT    Minimum edge (default: 0.03)
  --max-spread INT    Maximum spread in cents (default: 50)
  --max-markets INT   Maximum markets to scan (default: 500)
  --demo              Use demo environment
```

## Understanding the Output

| Column | Description |
|--------|-------------|
| Ticker | Market identifier |
| Side | YES or NO position |
| Price | Entry price in cents (1-99¢) |
| Fair Value | Estimated true probability |
| EV% | Expected value as percentage |
| Edge% | Your edge over the market price |
| Confidence | Confidence in fair value estimate |
| Kelly% | Optimal bet size (Kelly criterion) |
| Volume | 24-hour trading volume |

## How It Works

### Fair Value Estimation

The tool estimates fair value using multiple signals:

1. **Mid-price**: Average of bid and ask prices
2. **Last trade**: Most recent transaction price
3. **Orderbook imbalance**: Ratio of buy vs sell pressure

### EV Calculation

Expected Value is calculated as:

```
EV = (Fair Value × Win Payout) - ((1 - Fair Value) × Loss Amount)
```

For a YES bet at price P:
- Win Payout = (100 - P) / 100
- Loss Amount = P / 100

### Kelly Criterion

The Kelly fraction for optimal bet sizing:

```
Kelly = (p × b - q) / b
```

Where:
- p = probability of winning (fair value)
- q = probability of losing (1 - p)
- b = odds received (payout / stake)

## Advanced Usage

### Programmatic Access

```python
from kalshi_ev import KalshiClient, MarketScanner, ScanConfig

# Create client
client = KalshiClient(email="...", password="...")
client.login()

# Configure scanner
config = ScanConfig(
    min_volume=100,
    min_ev_percent=3.0,
    min_edge=0.05,
)

# Scan markets
scanner = MarketScanner(client, config)
result = scanner.scan()

# Process opportunities
for opp in result.opportunities:
    print(f"{opp.ticker}: {opp.side} @ {opp.price}¢ | EV: +{opp.ev_percent:.1f}%")

client.close()
```

### External Fair Value Provider

Integrate with external sources (polls, other markets):

```python
from kalshi_ev import ExternalFairValueProvider

provider = ExternalFairValueProvider()
provider.set_fair_value(
    ticker="PRES-2024-DEM",
    value=0.52,
    confidence=0.8,
    source="polling_average",
)

scanner = MarketScanner(client, config, fair_value_provider=provider)
```

## Disclaimer

This tool is for educational and research purposes only. Trading on prediction markets involves risk. Past performance does not guarantee future results. Always:

- Do your own research
- Never bet more than you can afford to lose
- Understand the markets you're trading
- Be aware of fees and transaction costs

## License

MIT License - see [LICENSE](LICENSE) for details.
