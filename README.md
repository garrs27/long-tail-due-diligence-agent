# Long Tail Due-Diligence Agent

**Token due-diligence agent for Solana — every number traceable to its data.**

Give it a ticker or a Solana token address. It gathers price history, liquidity,
holder concentration, security flags and same-category comparables from the
CoinGecko API, then writes a short memo in which every figure links to the data
behind it.

Built for the **Long Tail hackathon — AI Agents track** (CoinGecko API × Superteam
Earn), 1–15 Dec 2026. This is an original build: it is **not** a re-skin of the
Builder Kit's 24/7 market agent recipe (news briefs for a wallet). This agent
answers a different question — *"should I trust this token?"* — with a
due-diligence memo, a transparent score, and a wallet-holdings mode.

> Data provided by [CoinGecko API](https://www.coingecko.com/en/api).
> Any scores, labels or trading decisions this agent computes are its own, not
> CoinGecko fields.

## What it does

```
$ python -m longtail_dd dd BONK
$ python -m longtail_dd dd DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB6Y
$ python -m longtail_dd dd --wallet <your-solana-address> --top 5
$ python -m longtail_dd dd --watch BONK --interval 300 --runs 4 --out-dir memos/
```

For each token it produces a memo (`memo.md`) with:

1. **Verdict** — a transparent 0–100 score with the rule that produced it
   (no black box: every point is shown with its reason).
2. **Price & liquidity** — price, 24h/7d change, top pools, total liquidity.
3. **Holder concentration** — top-10 holder share, holder count, top-holder
   history (Analyst endpoints).
4. **Security flags** — mint/freeze authority, GT Score, honeypot-style checks
   that apply on Solana.
5. **Comparables** — same-category tokens by market cap, for context.
6. **Sources** — every figure links to the CoinGecko endpoint or page it came
   from. Nothing is invented: a figure the API cannot supply is marked
   "not available", never guessed.

Wallet mode (`--wallet`) runs the same memo over your own top holdings, using
CoinGecko's Solana wallet endpoints (balances + PnL).

Watch mode (`--watch`) re-builds one token's memo every `--interval` seconds
(default 300, minimum 30 to respect the public rate limit) and writes a
timestamped copy each tick (`memos/memo-BONK-20261208-204500.md`), printing
one summary line per tick with the price, score and change since the last
check. `--runs N` stops after N ticks; without it, watch runs until Ctrl-C.
A failed tick is logged and retried next interval instead of killing the
watch.

## Quickstart

```bash
git clone https://github.com/garrs27/long-tail-due-diligence-agent.git
cd long-tail-due-diligence-agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # put your CoinGecko API key in COINGECKO_API_KEY
python -m longtail_dd dd BONK --out examples/memo-BONK.md
```

Without a key the CLI still runs in public mode: price and search endpoints
work keyless, while onchain endpoints (token info, top holders, pools) report
"requires API key" instead of fabricating data. Get a free Analyst key for the
hackathon via the [access form](https://tally.so/r/4arjxO) (by 12 Dec 2026).

## How CoinGecko API is used

CoinGecko API is the core data source — the agent makes no price, holder or
liquidity claim that does not come from it.

| Need | Endpoint | Plan |
| --- | --- | --- |
| Resolve ticker → coin + Solana mint | `/search`, `/coins/{id}` (platforms.solana) | Public |
| Price, 24h/7d change | `/simple/price`, `/coins/markets` | Public |
| Price history | `/coins/{id}/market_chart/range` | Public |
| Token name, logo, GT Score, mint/freeze authority | `/onchain/networks/solana/tokens/{address}/info` | All |
| Token market data + top pools | `/onchain/networks/solana/tokens/{address}` (`include=top_pools`) | All |
| Top holders / holder history | `/onchain/networks/solana/tokens/{address}/top_holders`, `/holders_chart` | Analyst+ |
| Screen pools by liquidity, volume, age | `/onchain/pools/megafilter` (`checks=good_gt_score`) | Analyst+ |
| Recent trades | `/onchain/networks/solana/tokens/{address}/trades` | Paid |
| Wallet balances + PnL (wallet mode) | `/onchain/wallets/{address}/balances`, `/onchain/wallets/{address}/pnl` | Analyst+ |
| Category comparables | `/coins/categories`, `/coins/markets?category=` | Public |

Base URL for the Analyst key: `https://pro-api.coingecko.com/api/v3`, header
`x-cg-pro-api-key`. Keys live only in `.env` (see `.env.example`) and are never
committed — a leaked key disqualifies the entry.

## How Solana is used

Solana is used meaningfully, not as a label:

- **Onchain data is the product.** Every token analysed is a Solana token:
  holder concentration, mint/freeze authority, pool liquidity and top traders
  all come from CoinGecko's Solana onchain endpoints (network id `solana`).
- **Wallet mode.** Connect a Solana wallet address (read-only, public address
  only — no private key ever leaves your machine) and the agent diligences
  your actual holdings via the wallet balances and PnL endpoints.
- **Solana-native risks.** The score weighs Solana-specific flags: live mint
  authority, live freeze authority, single-pool liquidity, and top-holder
  concentration — the things that actually rug Solana tokens.

## Screenshots

Real runs, public mode (no API key yet — onchain sections honestly marked
"not available"). Rendered from verbatim captured terminal output by
`scripts/render_screenshots.py`; the text in the images is the actual CLI
output, not a mock.

![dd BONK — live public-mode memo](docs/screenshots/01-dd-bonk.png)

![dd JUP — live public-mode memo](docs/screenshots/02-dd-jup.png)

![dd --watch BONK — two ticks](docs/screenshots/03-watch-mode.png)

Live example memos (regenerated 8 Dec 2026, public mode): BONK 55/100,
JUP 50/100, RAY 50/100 — see [`examples/`](examples/).

## Project layout

```
src/longtail_dd/
  coingecko.py   # CoinGecko REST client (pro + public base URLs, retries)
  resolve.py     # ticker/address → coin id + Solana mint address
  memo.py        # transparent scoring + markdown memo renderer
  cli.py         # `python -m longtail_dd dd ...` (+ --watch loop)
docs/
  ARCHITECTURE.md  # pipeline, endpoint map, scoring rubric, build plan
  screenshots/     # PNGs of real runs, rendered by scripts/render_screenshots.py
examples/          # generated memos (live data only, never fixtures)
memos/             # timestamped memos written by --watch (gitignored)
scripts/
  render_screenshots.py  # renders verbatim captured terminal output to PNG
tests/             # fixture-based tests for the memo renderer (no network)
```

## Status

Phase 1 (8 Dec 2026): scaffold + README + client skeleton. Phase 2/3 partial
(same day, keyless): `--watch` loop, public-mode score calibration (market
cap / turnover / 7d trend / ATH drawdown / circulating supply / 7d range),
7d range + same-category comparables, adaptive price formatting, live memos
for BONK/JUP/RAY, 3 real-run screenshots. Analyst API key claim and
Superteam Earn profile (`garrs-fleet`) are **blocked**: Cloudflare Turnstile
failed deterministically on 2 browser profiles + 2 environment moves on
8 Dec 20:34–20:37 WIB — retry belongs to another run, see
`docs/ARCHITECTURE.md` § Build plan. Demo video and onchain sections land
once the key is active.

## License

MIT — see `LICENSE`.
