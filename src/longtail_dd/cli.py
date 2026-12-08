"""CLI: `python -m longtail_dd dd BONK` or `dd <mint-address>`.

Runs the due-diligence pipeline and writes a markdown memo. Any figure the
API cannot supply (e.g. onchain endpoints without an API key) is reported as
unavailable — never invented.
"""

from __future__ import annotations

import argparse
import os
import sys

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from .coingecko import CoinGeckoClient, CoinGeckoError, _KeyRequired
from .memo import Figure, Memo, render_markdown, score_token, verdict_for
from .resolve import resolve

NETWORK = "solana"


def build_memo(client: CoinGeckoClient, query: str) -> Memo:
    token = resolve(client, query)
    figures: list[Figure] = []
    flags: list[str] = []
    unavailable: list[str] = []

    price = change_24h = None
    market_cap = None
    gt_score = None
    mint_auth = freeze_auth = None
    holder_count = None
    top10_pct = None
    liquidity = None

    # Public: price + market data (works keyless).
    if token.coin_id:
        try:
            data = client.simple_price([token.coin_id])
            entry = data.get(token.coin_id, {})
            price = entry.get("usd")
            change_24h = entry.get("usd_24h_change")
            if price is not None:
                figures.append(
                    Figure("Price (USD)", f"${price:,.6f}",
                           "GET /simple/price (CoinGecko API)")
                )
            if change_24h is not None:
                figures.append(
                    Figure("24h change", f"{change_24h:+.2f}%",
                           "GET /simple/price (CoinGecko API)")
                )
            coin = client.coin(token.coin_id)
            md = coin.get("market_data") or {}
            market_cap = (md.get("market_cap") or {}).get("usd")
            if market_cap:
                figures.append(
                    Figure("Market cap", f"${market_cap:,.0f}",
                           f"GET /coins/{token.coin_id} (CoinGecko API)")
                )
        except CoinGeckoError as exc:
            unavailable.append(f"Market data: {exc}")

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
    )


def wallet_holdings(client: CoinGeckoClient, address: str, top_n: int) -> list[dict]:
    """Top holdings of a Solana wallet by USD value (public address only)."""
    data = client.wallet_balances(address)
    rows = data.get("data") or []
    rows.sort(key=lambda r: (r.get("attributes", {}).get("value_usd") or 0), reverse=True)
    return rows[:top_n]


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
    args = parser.parse_args(argv)

    client = CoinGeckoClient()
    if not client.has_key:
        print(
            "NOTE: no COINGECKO_API_KEY — running in public mode. "
            "Onchain sections will be marked unavailable, not invented.",
            file=sys.stderr,
        )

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
