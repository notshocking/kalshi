"""Command-line interface for Kalshi EV Finder."""

import argparse
import os
import sys
from datetime import datetime
from typing import Optional

from dotenv import load_dotenv
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn
from rich.table import Table

from .client import KalshiClient
from .ev_calculator import ExternalFairValueProvider
from .models import EVOpportunity, OrderSide
from .scanner import ContinuousScanner, MarketScanner, ScanConfig, ScanResult

console = Console()


def create_opportunity_table(opportunities: list[EVOpportunity], title: str = "EV Opportunities") -> Table:
    """Create a rich table of opportunities.

    Args:
        opportunities: List of opportunities
        title: Table title

    Returns:
        Rich Table object
    """
    table = Table(title=title, show_header=True, header_style="bold magenta")

    table.add_column("Ticker", style="cyan", no_wrap=True)
    table.add_column("Title", style="white", max_width=40)
    table.add_column("Side", style="yellow")
    table.add_column("Price", justify="right", style="green")
    table.add_column("Fair Value", justify="right", style="blue")
    table.add_column("EV%", justify="right", style="bold green")
    table.add_column("Edge%", justify="right", style="magenta")
    table.add_column("Confidence", justify="right", style="dim")
    table.add_column("Kelly%", justify="right", style="cyan")
    table.add_column("Volume", justify="right", style="dim")

    for opp in opportunities:
        side_color = "green" if opp.side == OrderSide.YES else "red"
        ev_color = "green" if opp.ev_percent > 5 else "yellow"

        table.add_row(
            opp.ticker,
            opp.title[:40] + "..." if len(opp.title) > 40 else opp.title,
            f"[{side_color}]{opp.side.value.upper()}[/{side_color}]",
            f"{opp.price}¢",
            f"{opp.fair_value:.1%}",
            f"[{ev_color}]+{opp.ev_percent:.1f}%[/{ev_color}]",
            f"{opp.edge * 100:.1f}%",
            f"{opp.confidence:.0%}",
            f"{opp.kelly_fraction * 100:.1f}%",
            str(opp.volume_24h or "-"),
        )

    return table


def print_scan_summary(result: ScanResult):
    """Print scan summary.

    Args:
        result: Scan result
    """
    console.print()
    console.print(
        Panel(
            f"[bold]Scan Complete[/bold]\n\n"
            f"Markets scanned: {result.markets_scanned}\n"
            f"Markets with opportunities: {result.markets_with_opportunities}\n"
            f"Total opportunities: {len(result.opportunities)}\n"
            f"Scan time: {result.scan_time:.1f}s\n"
            f"Timestamp: {result.timestamp.strftime('%Y-%m-%d %H:%M:%S')}",
            title="Summary",
            border_style="blue",
        )
    )


def run_scan(
    email: Optional[str] = None,
    password: Optional[str] = None,
    api_key: Optional[str] = None,
    private_key: Optional[str] = None,
    use_demo: bool = False,
    min_volume: int = 0,
    min_ev: float = 2.0,
    min_edge: float = 0.03,
    max_spread: int = 50,
    max_markets: int = 500,
    ticker: Optional[str] = None,
):
    """Run a market scan.

    Args:
        email: Kalshi email
        password: Kalshi password
        api_key: API key ID
        private_key: API private key
        use_demo: Use demo environment
        min_volume: Minimum 24h volume
        min_ev: Minimum EV percentage
        min_edge: Minimum edge
        max_spread: Maximum spread
        max_markets: Maximum markets to scan
        ticker: Specific ticker to scan
    """
    console.print("[bold blue]Kalshi EV Finder[/bold blue]")
    console.print()

    # Create client
    client = KalshiClient(
        email=email,
        password=password,
        api_key=api_key,
        private_key=private_key,
        use_demo=use_demo,
    )

    # Login if credentials provided
    if email and password:
        console.print("Logging in...", style="dim")
        if client.login():
            console.print("[green]Login successful[/green]")
        else:
            console.print("[yellow]Login failed, continuing without authentication[/yellow]")

    # Create scanner config
    config = ScanConfig(
        min_volume=min_volume,
        min_ev_percent=min_ev,
        min_edge=min_edge,
        max_spread=max_spread,
        max_markets=max_markets,
    )

    scanner = MarketScanner(client, config)

    if ticker:
        # Scan specific market
        console.print(f"Scanning market: [cyan]{ticker}[/cyan]")
        opportunities = scanner.scan_market(ticker)

        if opportunities:
            table = create_opportunity_table(opportunities, f"Opportunities for {ticker}")
            console.print(table)
        else:
            console.print("[yellow]No opportunities found for this market[/yellow]")
    else:
        # Full scan with progress
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            console=console,
        ) as progress:
            task = progress.add_task("Scanning markets...", total=100)

            def update_progress(current: int, total: int):
                progress.update(task, completed=int(current / total * 100))

            scanner.set_progress_callback(update_progress)
            result = scanner.scan()

        print_scan_summary(result)

        if result.opportunities:
            console.print()
            table = create_opportunity_table(result.opportunities[:20], "Top 20 EV Opportunities")
            console.print(table)

            if len(result.opportunities) > 20:
                console.print(
                    f"\n[dim]Showing top 20 of {len(result.opportunities)} opportunities[/dim]"
                )
        else:
            console.print("[yellow]No +EV opportunities found[/yellow]")

    client.close()


def run_continuous(
    email: Optional[str] = None,
    password: Optional[str] = None,
    api_key: Optional[str] = None,
    private_key: Optional[str] = None,
    use_demo: bool = False,
    interval: int = 60,
    min_ev: float = 2.0,
):
    """Run continuous scanning.

    Args:
        email: Kalshi email
        password: Kalshi password
        api_key: API key ID
        private_key: API private key
        use_demo: Use demo environment
        interval: Seconds between scans
        min_ev: Minimum EV percentage
    """
    console.print("[bold blue]Kalshi EV Finder - Continuous Mode[/bold blue]")
    console.print(f"Scanning every {interval} seconds. Press Ctrl+C to stop.\n")

    client = KalshiClient(
        email=email,
        password=password,
        api_key=api_key,
        private_key=private_key,
        use_demo=use_demo,
    )

    if email and password:
        client.login()

    config = ScanConfig(min_ev_percent=min_ev)
    scanner = MarketScanner(client, config)

    def on_opportunity(opp: EVOpportunity):
        side_str = "[green]YES[/green]" if opp.side == OrderSide.YES else "[red]NO[/red]"
        console.print(
            f"[bold]NEW:[/bold] {opp.ticker} - {side_str} @ {opp.price}¢ "
            f"| EV: [green]+{opp.ev_percent:.1f}%[/green] | Edge: {opp.edge * 100:.1f}%"
        )

    continuous = ContinuousScanner(scanner, interval_seconds=interval, on_opportunity=on_opportunity)

    try:
        continuous.run()
    except KeyboardInterrupt:
        console.print("\n[yellow]Stopping...[/yellow]")
        continuous.stop()

    client.close()


def run_arbitrage(
    email: Optional[str] = None,
    password: Optional[str] = None,
    use_demo: bool = False,
):
    """Find arbitrage opportunities.

    Args:
        email: Kalshi email
        password: Kalshi password
        use_demo: Use demo environment
    """
    console.print("[bold blue]Kalshi Arbitrage Finder[/bold blue]\n")

    client = KalshiClient(email=email, password=password, use_demo=use_demo)

    if email and password:
        client.login()

    scanner = MarketScanner(client)
    arbs = scanner.find_arbitrage()

    if arbs:
        table = Table(title="Arbitrage Opportunities")
        table.add_column("Event", style="cyan")
        table.add_column("Type", style="yellow")
        table.add_column("Markets", style="white")
        table.add_column("Profit%", style="green")

        for arb in arbs:
            table.add_row(
                arb["event"],
                arb["type"],
                ", ".join(arb["markets"]),
                f"+{arb['profit_percent']:.2f}%",
            )

        console.print(table)
    else:
        console.print("[yellow]No arbitrage opportunities found[/yellow]")

    client.close()


def main():
    """Main entry point."""
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Find +EV betting opportunities on Kalshi",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  kalshi-ev scan                    # Scan all markets
  kalshi-ev scan --min-ev 5         # Only show opportunities with 5%+ EV
  kalshi-ev scan --ticker KXBTC     # Scan specific market
  kalshi-ev watch                   # Continuous monitoring
  kalshi-ev arbitrage               # Find arbitrage opportunities

Environment Variables:
  KALSHI_EMAIL       Your Kalshi email
  KALSHI_PASSWORD    Your Kalshi password
  KALSHI_API_KEY     API key ID (alternative to password auth)
  KALSHI_PRIVATE_KEY API private key (for API key auth)
        """,
    )

    parser.add_argument(
        "--email",
        default=os.getenv("KALSHI_EMAIL"),
        help="Kalshi email (or set KALSHI_EMAIL env var)",
    )
    parser.add_argument(
        "--password",
        default=os.getenv("KALSHI_PASSWORD"),
        help="Kalshi password (or set KALSHI_PASSWORD env var)",
    )
    parser.add_argument(
        "--api-key",
        default=os.getenv("KALSHI_API_KEY"),
        help="API key ID (or set KALSHI_API_KEY env var)",
    )
    parser.add_argument(
        "--private-key",
        default=os.getenv("KALSHI_PRIVATE_KEY"),
        help="API private key (or set KALSHI_PRIVATE_KEY env var)",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Use demo environment",
    )

    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Scan command
    scan_parser = subparsers.add_parser("scan", help="Scan markets for +EV opportunities")
    scan_parser.add_argument("--ticker", help="Specific market ticker to scan")
    scan_parser.add_argument(
        "--min-volume",
        type=int,
        default=0,
        help="Minimum 24h volume (default: 0)",
    )
    scan_parser.add_argument(
        "--min-ev",
        type=float,
        default=2.0,
        help="Minimum EV percentage (default: 2.0)",
    )
    scan_parser.add_argument(
        "--min-edge",
        type=float,
        default=0.03,
        help="Minimum edge (default: 0.03)",
    )
    scan_parser.add_argument(
        "--max-spread",
        type=int,
        default=50,
        help="Maximum spread in cents (default: 50)",
    )
    scan_parser.add_argument(
        "--max-markets",
        type=int,
        default=500,
        help="Maximum markets to scan (default: 500)",
    )

    # Watch command
    watch_parser = subparsers.add_parser("watch", help="Continuously monitor for opportunities")
    watch_parser.add_argument(
        "--interval",
        type=int,
        default=60,
        help="Seconds between scans (default: 60)",
    )
    watch_parser.add_argument(
        "--min-ev",
        type=float,
        default=2.0,
        help="Minimum EV percentage (default: 2.0)",
    )

    # Arbitrage command
    arb_parser = subparsers.add_parser("arbitrage", help="Find arbitrage opportunities")

    args = parser.parse_args()

    if not args.command:
        # Default to scan
        args.command = "scan"
        args.ticker = None
        args.min_volume = 0
        args.min_ev = 2.0
        args.min_edge = 0.03
        args.max_spread = 50
        args.max_markets = 500

    if args.command == "scan":
        run_scan(
            email=args.email,
            password=args.password,
            api_key=args.api_key,
            private_key=args.private_key,
            use_demo=args.demo,
            min_volume=args.min_volume,
            min_ev=args.min_ev,
            min_edge=args.min_edge,
            max_spread=args.max_spread,
            max_markets=args.max_markets,
            ticker=args.ticker,
        )
    elif args.command == "watch":
        run_continuous(
            email=args.email,
            password=args.password,
            api_key=args.api_key,
            private_key=args.private_key,
            use_demo=args.demo,
            interval=args.interval,
            min_ev=args.min_ev,
        )
    elif args.command == "arbitrage":
        run_arbitrage(
            email=args.email,
            password=args.password,
            use_demo=args.demo,
        )


if __name__ == "__main__":
    main()
