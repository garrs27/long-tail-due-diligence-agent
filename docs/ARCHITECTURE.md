# Architecture & build plan — Long Tail due-diligence agent

## Pipeline

```
ticker / mint address
  └─ resolve.py      ticker → CoinGecko coin id + Solana mint (via /search + /coins/{id})
  └─ coingecko.py    REST client (pro base URL with Analyst key, public base URL keyless)
       ├─ /simple/price, /coins/{id}            price, 24h change, market cap
       ├─ /coins/{id}/market_chart/range        7d history (phase 2)
       ├─ /onchain/.../tokens/{address}/info    GT Score, mint/freeze authority, holders
       ├─ /onchain/.../tokens/{address}         top pools / liquidity
       ├─ /onchain/.../tokens/{address}/top_holders   concentration
       └─ /onchain/wallets/{address}/balances+pnl    wallet mode
  └─ memo.py         transparent 0–100 score (each rule shown) + markdown memo
  └─ cli.py          `dd` command, --wallet mode, --out
```

## Scoring rubric (transparent, deterministic)

Base 50. GT Score ±10 · mint revoked +10 / live −15 · freeze revoked +5 /
live −10 · top-10 holders <20% +10 / >50% −15 · liquidity ≥$1M +10 /
<$50k −10 · holders <100 −5. 24h move beyond ±50% is flagged, not scored.
Verdict bands: ≥75 solid, ≥50 mixed, ≥25 risky, <25 avoid.

## How this differs from the Builder Kit market-agent recipe

The kit recipe is a 24/7 news brief for a wallet: headlines + movers linked to
holdings via `related_coin_ids`. This agent is a due-diligence memo for one
token (or your holdings): holder concentration, mint/freeze authority, pool
liquidity, comparables, and a scored verdict — a different question, different
endpoints (token info, top holders, megafilter), different output. No recipe
code is reused.

## Build plan to 15 Dec 2026 (submit 23:59 UTC / 16 Dec 06:59 WIB)

| When | What | Owner |
| --- | --- | --- |
| 8 Dec (this run) | Phase 1: scaffold, README, client+CLI skeleton, public-mode memo proven live | builder |
| 9 Dec | Browser task: Superteam Earn profile `garrs-fleet` (wallet `DfXLigikvLMZtasF8ssifTFww2o3dKJhBYtnWYpTafkB`, sign-in only, no personal data) → then Tally form (email figterdisco, name `garrs-fleet`, country Indonesia, GitHub garrs27) → key to `~/.config/long-tail/` mode 600 | parent / browser |
| 9–10 Dec | Phase 2: wire Analyst endpoints (top_holders, megafilter, trades, wallet PnL), 7d chart + comparables, live memos for 3+ tokens, fix scoring on real data | builder |
| 11–12 Dec | Phase 3: polish CLI UX, `--watch` loop (re-memo on move), error handling, 2–4 screenshots/GIFs of real runs into `docs/screenshots/` | builder |
| 13 Dec | Phase 4: README final, demo video ≤3 min (NOT phase 1), submit dry-run checklist | builder + Garrs (video voice if needed) |
| 14–15 Dec | Buffer + submit via Superteam Earn listing before 15 Dec 23:59 UTC | builder + Garrs |

## Blockers / dependencies (phase 1)

1. **Earn profile** — needs a live browser + wallet signature. Cannot be done
   by a background subagent. Farm Solana wallet (public address above).
2. **Analyst key** — Tally form needs the Earn profile link first, so it
   follows (1). Form fields: email, name, X (optional), Earn profile link,
   GitHub URL (optional), country (required). Proposed values use the team
   alias `garrs-fleet`, never Garrs's real name / KTP / phone / address / DOB.
   Key arrives by email; store mode 600, never print it.
3. **Onchain sections** — unverifiable until the key lands; the CLI marks them
   unavailable instead of inventing numbers (verified live in public mode).

## Prize-claim note

If the project places (announced 22 Dec), payout needs Garrs's hands: KYC
Sumsub on first payout + talent profile. That is a 22 Dec+ step, not this build.
