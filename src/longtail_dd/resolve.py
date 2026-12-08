"""Resolve user input (ticker or Solana mint address) to what the API needs."""

from __future__ import annotations

import re

from .coingecko import CoinGeckoClient

_BASE58 = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


def looks_like_address(text: str) -> bool:
    return bool(_BASE58.match(text.strip()))


class ResolvedToken:
    def __init__(self, symbol: str, name: str, coin_id: str | None, mint: str | None):
        self.symbol = symbol
        self.name = name
        self.coin_id = coin_id
        self.mint = mint


def resolve(client: CoinGeckoClient, query: str) -> ResolvedToken:
    """Ticker (BONK) or mint address -> coin id + Solana mint address.

    For a mint address there is no coin id until token_info confirms it; the
    memo then leans on onchain endpoints only.
    """
    query = query.strip()
    if looks_like_address(query):
        return ResolvedToken(symbol=query[:8], name=query, coin_id=None, mint=query)

    result = client.search(query)
    coins = result.get("coins") or []
    if not coins:
        raise ValueError(f"no coin found for ticker {query!r}")
    best = coins[0]
    coin_id = best["id"]
    mint = None
    try:
        detail = client.coin(coin_id)
        mint = (detail.get("platforms") or {}).get("solana")
    except Exception:
        mint = None  # public coin detail may fail; memo still works from search
    return ResolvedToken(
        symbol=best.get("symbol", query).upper(),
        name=best.get("name", query),
        coin_id=coin_id,
        mint=mint,
    )
