"""CoinGecko REST client for the Long Tail due-diligence agent.

Uses the Pro base URL with the Analyst key when one is configured, and falls
back to the keyless public base URL (price/search endpoints only — onchain
endpoints return 401 without a key, which we surface instead of faking).
"""

from __future__ import annotations

import os
import time

import requests

PUBLIC_BASE = "https://api.coingecko.com/api/v3"
PRO_BASE = "https://pro-api.coingecko.com/api/v3"


class CoinGeckoError(Exception):
    """Raised when the API call fails. ``needs_key`` means a key is required."""


class CoinGeckoClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: int = 20,
    ) -> None:
        self.api_key = api_key or os.getenv("COINGECKO_API_KEY") or None
        self.base_url = (
            base_url
            or os.getenv("COINGECKO_BASE_URL")
            or (PRO_BASE if self.api_key else PUBLIC_BASE)
        ).rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        if self.api_key:
            self.session.headers["x-cg-pro-api-key"] = self.api_key
        self.session.headers["Accept"] = "application/json"

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

    def get(self, path: str, params: dict | None = None) -> dict:
        url = f"{self.base_url}{path}"
        last_exc: Exception | None = None
        rate_limited = False
        for attempt in range(3):
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:  # network blip: retry once
                last_exc = exc
                time.sleep(2 * (attempt + 1))
                continue
            if resp.status_code == 429:
                rate_limited = True
                time.sleep(10 * (attempt + 1))
                continue
            if resp.status_code == 401:
                raise _KeyRequired(path)
            if not resp.ok:
                raise CoinGeckoError(f"{resp.status_code} on {path}: {resp.text[:300]}")
            return resp.json()
        if rate_limited:
            raise CoinGeckoError(
                f"CoinGecko rate limit (429) on {path} after 3 retries: the keyless "
                "public API allows roughly 5–15 calls/min. Wait a minute and retry, "
                "or set COINGECKO_API_KEY for the higher Analyst allowance."
            )
        raise CoinGeckoError(f"network error on {path}: {last_exc}")

    # -- public endpoints (work keyless) -------------------------------------
    def search(self, query: str) -> dict:
        return self.get("/search", {"query": query})

    def coin(self, coin_id: str) -> dict:
        return self.get(
            f"/coins/{coin_id}",
            {
                "localization": "false",
                "tickers": "false",
                "market_data": "true",
                "community_data": "false",
                "developer_data": "false",
                "sparkline": "false",
            },
        )

    def simple_price(self, coin_ids: list[str], vs: str = "usd") -> dict:
        return self.get(
            "/simple/price",
            {"ids": ",".join(coin_ids), "vs_currencies": vs, "include_24hr_change": "true"},
        )

    def market_chart_range(self, coin_id: str, from_ts: int, to_ts: int) -> dict:
        return self.get(
            f"/coins/{coin_id}/market_chart/range",
            {"vs_currency": "usd", "from": from_ts, "to": to_ts},
        )

    def markets_by_category(self, category: str, per_page: int = 10) -> list:
        return self.get(
            "/coins/markets",
            {
                "vs_currency": "usd",
                "category": category,
                "order": "market_cap_desc",
                "per_page": per_page,
                "page": 1,
                "sparkline": "false",
            },
        )

    def categories(self) -> list:
        return self.get("/coins/categories")

    def category_id(self, name: str) -> str | None:
        """Map a category display name ('Solana Meme') to its markets id.

        /coins/markets takes the id ('solana-meme-coins'), while /coins/{id}
        only reports the display name — the lookup bridges the two.
        Result is cached on the client (watch mode reuses it across ticks).
        """
        if not hasattr(self, "_category_ids"):
            self._category_ids = None
        if self._category_ids is None:
            try:
                self._category_ids = {
                    c.get("name"): c.get("id")
                    for c in self.categories()
                    if c.get("name") and c.get("id")
                }
            except CoinGeckoError:
                self._category_ids = {}
        return self._category_ids.get(name)

    # -- onchain endpoints (need a key on the public base; Analyst on pro) ---
    def token_info(self, network: str, address: str) -> dict:
        return self.get(f"/onchain/networks/{network}/tokens/{address}/info")

    def token_with_pools(self, network: str, address: str) -> dict:
        return self.get(
            f"/onchain/networks/{network}/tokens/{address}",
            {"include": "top_pools"},
        )

    def top_holders(self, network: str, address: str) -> dict:
        return self.get(f"/onchain/networks/{network}/tokens/{address}/top_holders")

    def holders_chart(self, network: str, address: str) -> dict:
        return self.get(f"/onchain/networks/{network}/tokens/{address}/holders_chart")

    def wallet_balances(self, address: str, networks: str = "solana") -> dict:
        return self.get(f"/onchain/wallets/{address}/balances", {"networks": networks})

    def wallet_pnl(self, address: str, networks: str = "solana") -> dict:
        return self.get(f"/onchain/wallets/{address}/pnl", {"networks": networks})

    def megafilter(self, network: str, **filters) -> dict:
        params = {"networks": network}
        params.update(filters)
        return self.get("/onchain/pools/megafilter", params)


class _KeyRequired(CoinGeckoError):
    def __init__(self, path: str) -> None:
        super().__init__(
            f"401 on {path}: this endpoint needs an API key "
            "(set COINGECKO_API_KEY in .env). Value not shown, never fabricated."
        )
        self.needs_key = True
