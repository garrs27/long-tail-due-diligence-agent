"""CLI: `python -m longtail_dd dd BONK` or `dd <mint-address>`.

Runs the due-diligence pipeline and writes a markdown memo. Any figure the
API cannot supply (e.g. onchain endpoints without an API key) is reported as
unavailable — never invented.

Watch mode: `dd --watch BONK --interval 300` re-builds the memo every
interval and writes a timestamped copy each time, so a token can be tracked
over a session without re-running the command by hand.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timedelta, timezone

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from .coingecko import CoinGeckoClient, CoinGeckoError, _KeyRequired
from .memo import Figure, Memo, fmt_price, fmt_usd, render_markdown, score_token, verdict_for
from .resolve import ResolvedToken, resolve

NETWORK = "solana"
WIB = timezone(timedelta(hours=7))


def now_wib() -> str:
    return datetime.now(WIB).strftime("%Y-%m-%d %H:%M WIB")


def _pick_category(categories: list[str]) -> str | None:
    """Choose the most informative category for comparables.

    Preference order: a specific Solana category ("Solana Meme" → TRUMP/PENGU
    for BONK) > any non-ecosystem category ("Decentralized Exchange (DEX)"
    for JUP) > a Solana ecosystem category > the first category. The generic
    "Solana Ecosystem" top list is just USDT/USDC/SOL and says nothing about
    the token, so it is only a fallback.
    """
    if not categories:
        return None
    sol_specific = [c for c in categories if "Solana" in c and not c.endswith("Ecosystem")]
    if sol_specific:
        return sol_specific[0]
    non_eco = [c for c in categories if not c.endswith("Ecosystem")]
    if non_eco:
        return non_eco[0]
    sol = [c for c in categories if "Solana" in c]
    return sol[0] if sol else categories[0]


def _num(value):
    return value if isinstance(value, (int, float)) else None


def build_memo(
    client: CoinGeckoClient, query: str, token: ResolvedToken | None = None
) -> Memo:
    token = token or resolve(client, query)
    figures: list[Figure] = []
    flags: list[str] = []
    unavailable: list[str] = []
    comparables: list[dict] = []

    price = change_24h = None
    market_cap = volume_24h = None
    change_7d = change_30d = None
    ath_change_pct = None
    circulating_pct = None
    range_swing_7d = None
    gt_score = None
    mint_auth = freeze_auth = None
    holder_count = None
    top10_pct = None
    liquidity = None

    # Public: price + market data (works keyless).
    if token.coin_id:
        coin_detail: dict | None = None
        try:
            data = client.simple_price([token.coin_id])
            entry = data.get(token.coin_id, {})
            price = _num(entry.get("usd"))
            change_24h = _num(entry.get("usd_24h_change"))
            if price is not None:
                figures.append(
                    Figure("Price (USD)", fmt_price(price),
                           "GET /simple/price (CoinGecko API)")
                )
            if change_24h is not None:
                figures.append(
                    Figure("24h change", f"{change_24h:+.2f}%",
                           "GET /simple/price (CoinGecko API)")
                )
            coin = client.coin(token.coin_id)
            coin_detail = coin
            md = coin.get("market_data") or {}
            market_cap = _num((md.get("market_cap") or {}).get("usd"))
            volume_24h = _num((md.get("total_volume") or {}).get("usd"))
            change_7d = _num((md.get("price_change_percentage_7d_in_currency") or {}).get("usd"))
            change_30d = _num((md.get("price_change_percentage_30d_in_currency") or {}).get("usd"))
            ath_change_pct = _num((md.get("ath_change_percentage") or {}).get("usd"))
            circ = _num(md.get("circulating_supply"))
            total = _num(md.get("total_supply")) or _num(md.get("max_supply"))
            if circ is not None and total:
                circulating_pct = circ / total * 100
            if market_cap:
                figures.append(
                    Figure("Market cap", fmt_usd(market_cap),
                           f"GET /coins/{token.coin_id} (CoinGecko API)")
                )
            if volume_24h:
                figures.append(
                    Figure("24h volume", fmt_usd(volume_24h),
                           f"GET /coins/{token.coin_id} (CoinGecko API)")
                )
            if change_7d is not None:
                figures.append(
                    Figure("7d change", f"{change_7d:+.2f}%",
                           f"GET /coins/{token.coin_id} (CoinGecko API)")
                )
            if change_30d is not None:
                figures.append(
                    Figure("30d change", f"{change_30d:+.2f}%",
                           f"GET /coins/{token.coin_id} (CoinGecko API)")
                )
            if ath_change_pct is not None:
                figures.append(
                    Figure("vs all-time high", f"{ath_change_pct:+.1f}%",
                           f"GET /coins/{token.coin_id} (CoinGecko API)")
                )
            if circulating_pct is not None:
                figures.append(
                    Figure("Supply circulating", f"{circulating_pct:.1f}%",
                           f"GET /coins/{token.coin_id} (CoinGecko API)")
                )
        except CoinGeckoError as exc:
            unavailable.append(f"Market data: {exc}")

        # 7d price range from the public chart endpoint (keyless).
        try:
            now = datetime.now(timezone.utc)
            chart = client.market_chart_range(
                token.coin_id,
                int((now - timedelta(days=7)).timestamp()),
                int(now.timestamp()),
            )
            prices = [p[1] for p in chart.get("prices", []) if len(p) == 2]
            if len(prices) >= 2:
                lo, hi = min(prices), max(prices)
                if lo > 0:
                    range_swing_7d = (hi - lo) / lo * 100
                    figures.append(
                        Figure("7d range", f"{fmt_price(lo)} – {fmt_price(hi)}",
                               f"GET /coins/{token.coin_id}/market_chart/range")
                    )
                if change_7d is None and prices[0] > 0:
                    change_7d = (prices[-1] / prices[0] - 1) * 100
        except CoinGeckoError:
            pass  # chart is garnish; the memo stands without it

        # Same-category comparables (public /coins/markets, keyless).
        # Reuses the coin detail fetched above — no extra /coins/{id} call.
        try:
            if coin_detail is None:
                coin_detail = client.coin(token.coin_id)
            categories = coin_detail.get("categories") or []
            category = _pick_category(categories)
            category_id = client.category_id(category) if category else None
            if category_id:
                rows = client.markets_by_category(category_id, per_page=5)
                comparables = [
                    r for r in rows
                    if (r.get("id") or "") != token.coin_id
                ][:3]
        except CoinGeckoError as exc:
            # Comparables are context, not a failure — but say so on stderr
            # instead of failing silently, so a missing section is explainable.
            print(f"NOTE: comparables unavailable: {exc}", file=sys.stderr)

    # Onchain: needs a key on the public base URL (Analyst on pro).
    if token.mint:
        try:
            info = client.token_info(NETWORK, token.mint)
            attrs = info.get("data", {}).get("attributes", {})
            gt_score = attrs.get("gt_score")
            mint_auth = attrs.get("mint_authority")
            freeze_auth = attrs.get("freeze_authority")
            holder_count = attrs.get("holders_count") or attrs.get("holder_count")
            if gt_score is not None:
                figures.append(Figure("GT Score", f"{gt_score:.1f}",
                                      "GET /onchain/.../tokens/{address}/info"))
            if mint_auth is True:
                flags.append("Mint authority is still live — supply can be inflated.")
            if freeze_auth is True:
                flags.append("Freeze authority is still live — holders can be frozen.")
            if holder_count:
                figures.append(Figure("Holders", f"{holder_count:,}",
                                      "GET /onchain/.../tokens/{address}/info"))
        except _KeyRequired:
            unavailable.append(
                "Token info / GT Score / mint & freeze authority "
                "(onchain endpoint — needs COINGECKO_API_KEY)"
            )
        except CoinGeckoError as exc:
            unavailable.append(f"Token info: {exc}")

        try:
            pools = client.token_with_pools(NETWORK, token.mint)
            top = (pools.get("data", {}).get("relationships", {}).get("top_pools", {})
                   .get("data", []))
            # Top-pools payload is relationship stubs; full pool data needs a
            # second call — keep the memo honest and report what we have.
            if top:
                figures.append(
                    Figure("Top pools tracked", str(len(top)),
                           "GET /onchain/.../tokens/{address}?include=top_pools")
                )
        except _KeyRequired:
            unavailable.append(
                "Top pools / liquidity (onchain endpoint — needs COINGECKO_API_KEY)"
            )
        except CoinGeckoError as exc:
            unavailable.append(f"Top pools: {exc}")

        try:
            holders = client.top_holders(NETWORK, token.mint)
            entries = holders.get("data", [])
            if entries:
                top10 = sum(float(e.get("attributes", {}).get("percentage", 0) or 0)
                            for e in entries[:10])
                top10_pct = top10
                figures.append(
                    Figure("Top-10 holder share", f"{top10:.1f}%",
                           "GET /onchain/.../tokens/{address}/top_holders")
                )
        except _KeyRequired:
            unavailable.append(
                "Top holders (Analyst endpoint — needs COINGECKO_API_KEY)"
            )
        except CoinGeckoError:
            pass  # holders are optional garnish, not a failure

    score, reasons = score_token(
        gt_score=gt_score,
        mint_authority=mint_auth,
        freeze_authority=freeze_auth,
        top10_holder_pct=top10_pct,
        holder_count=holder_count,
        liquidity_usd=liquidity,
        change_24h=change_24h,
        market_cap_usd=market_cap,
        volume_24h_usd=volume_24h,
        change_7d=change_7d,
        ath_change_pct=ath_change_pct,
        circulating_pct=circulating_pct,
        range_swing_7d_pct=range_swing_7d,
    )
    return Memo(
        symbol=token.symbol,
        name=token.name,
        mint=token.mint,
        coin_id=token.coin_id,
        score=score,
        verdict=verdict_for(score),
        reasons=reasons,
        figures=figures,
        flags=flags,
        unavailable=unavailable,
        comparables=comparables,
        generated_at=now_wib(),
    )


def wallet_holdings(client: CoinGeckoClient, address: str, top_n: int) -> list[dict]:
    """Top holdings of a Solana wallet by USD value (public address only)."""
    data = client.wallet_balances(address)
    rows = data.get("data") or []
    rows.sort(key=lambda r: (r.get("attributes", {}).get("value_usd") or 0), reverse=True)
    return rows[:top_n]


def _price_of(memo: Memo) -> str:
    for fig in memo.figures:
        if fig.label == "Price (USD)":
            return fig.value
    return "n/a"


def watch_loop(
    client: CoinGeckoClient,
    query: str,
    interval: int,
    runs: int,
    out_dir: str,
) -> int:
    """Re-build one token's memo every `interval` seconds.

    Resolves the token once, then reuses it (fewer API calls per tick, and
    the watch survives a single failed tick instead of dying on it).
    `runs=0` means watch forever (Ctrl-C to stop).
    """
    try:
        token = resolve(client, query)
    except (CoinGeckoError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    os.makedirs(out_dir, exist_ok=True)
    print(
        f"Watching {token.name} ({token.symbol}) every {interval}s"
        + (f" for {runs} run(s)" if runs else " (Ctrl-C to stop)")
        + f" — memos to {out_dir}/",
        file=sys.stderr,
    )
    last_price: float | None = None
    run_no = 0
    while True:
        run_no += 1
        stamp = datetime.now(WIB).strftime("%Y%m%d-%H%M%S")
        try:
            memo = build_memo(client, query, token=token)
        except (CoinGeckoError, ValueError) as exc:
            print(f"[{now_wib()}] tick failed: {exc} — retrying next interval",
                  file=sys.stderr)
            if runs and run_no >= runs:
                return 0
            time.sleep(interval)
            continue
        fname = os.path.join(out_dir, f"memo-{memo.symbol}-{stamp}.md")
        with open(fname, "w", encoding="utf-8") as fh:
            fh.write(render_markdown(memo) + "\n")
        price_txt = _price_of(memo)
        try:
            price_val = float(price_txt.replace("$", "").replace(",", ""))
        except ValueError:
            price_val = None
        delta = ""
        if price_val is not None and last_price:
            delta = f" ({(price_val / last_price - 1) * 100:+.2f}% since last check)"
        if price_val is not None:
            last_price = price_val
        print(
            f"[{now_wib()}] {memo.symbol} {price_txt} "
            f"score {memo.score}/100 {memo.verdict.split(' — ')[0]}{delta} → {fname}"
        )
        if runs and run_no >= runs:
            return 0
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            print("\nWatch stopped.", file=sys.stderr)
            return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="longtail_dd",
        description="Token due-diligence agent for Solana (CoinGecko API).",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    dd = sub.add_parser("dd", help="write a due-diligence memo for a ticker or mint")
    dd.add_argument("query", nargs="?", help="ticker (BONK) or Solana mint address")
    dd.add_argument("--wallet", help="Solana wallet address: memo your top holdings")
    dd.add_argument("--top", type=int, default=5, help="holdings to cover in wallet mode")
    dd.add_argument("--out", help="output markdown file (default: stdout)")
    dd.add_argument("--watch", action="store_true",
                    help="re-build the memo every --interval seconds")
    dd.add_argument("--interval", type=int, default=300,
                    help="watch interval in seconds (default 300, min 30)")
    dd.add_argument("--runs", type=int, default=0,
                    help="watch runs then stop (default 0 = until Ctrl-C)")
    dd.add_argument("--out-dir", default="memos",
                    help="watch mode output directory (default: memos/)")
    args = parser.parse_args(argv)

    client = CoinGeckoClient()
    if not client.has_key:
        print(
            "NOTE: no COINGECKO_API_KEY — running in public mode. "
            "Onchain sections will be marked unavailable, not invented.",
            file=sys.stderr,
        )

    if args.watch:
        if not args.query:
            parser.error("--watch needs a ticker or mint to watch")
        if args.interval < 30:
            print("NOTE: interval below 30s risks the public rate limit; using 30s.",
                  file=sys.stderr)
            args.interval = 30
        try:
            return watch_loop(client, args.query, args.interval, args.runs, args.out_dir)
        except KeyboardInterrupt:
            print("\nWatch stopped.", file=sys.stderr)
            return 0

    memos: list[Memo] = []
    if args.wallet:
        try:
            holdings = wallet_holdings(client, args.wallet, args.top)
        except _KeyRequired:
            print("ERROR: wallet endpoints need COINGECKO_API_KEY.", file=sys.stderr)
            return 2
        except CoinGeckoError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        for row in holdings:
            attrs = row.get("attributes", {})
            mint = attrs.get("address")
            if not mint:
                continue
            memos.append(build_memo(client, mint))
    else:
        if not args.query:
            parser.error("dd needs a ticker/mint or --wallet")
        try:
            memos.append(build_memo(client, args.query))
        except (CoinGeckoError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    text = "\n\n---\n\n".join(render_markdown(m) for m in memos)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(f"Wrote {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
