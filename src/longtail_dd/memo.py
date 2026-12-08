"""Transparent scoring + markdown memo renderer.

Every point in the score carries its reason, and every figure in the memo
carries its source. A figure the API cannot supply is rendered as
"not available" — never guessed, never filled from a fixture in a live memo.
"""

from __future__ import annotations

from dataclasses import dataclass, field

COINGECKO_ATTRS = "Data: CoinGecko API — https://www.coingecko.com/en/api"


def fmt_price(value: float) -> str:
    """Adaptive price formatting: $1.21 stays $1.21, $0.00000191 keeps its digits.

    Fixed 6-decimal formatting silently rounded micro-cap prices to $0.000002
    (BONK's real price is ~$0.00000191) — a rounding error bigger than the
    price itself for sub-cent tokens.
    """
    if value >= 1000:
        return f"${value:,.2f}"
    if value >= 1:
        return f"${value:.8g}"
    # Sub-dollar: fixed-point so 0.00000191 never becomes 1.91e-06.
    return "$" + f"{value:.10f}".rstrip("0").rstrip(".")


def fmt_usd(value: float) -> str:
    return f"${value:,.0f}"


@dataclass
class Figure:
    label: str
    value: str
    source: str  # endpoint or URL the figure came from


@dataclass
class Memo:
    symbol: str
    name: str
    mint: str | None
    coin_id: str | None
    score: int
    verdict: str
    reasons: list[str] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    unavailable: list[str] = field(default_factory=list)
    comparables: list[dict] = field(default_factory=list)
    generated_at: str = ""  # e.g. "2026-12-08 20:45 WIB" — when this memo was built


def verdict_for(score: int) -> str:
    if score >= 75:
        return "LOOKS SOLID — passes the checks this agent can run"
    if score >= 50:
        return "MIXED — workable, but mind the flags below"
    if score >= 25:
        return "RISKY — several red flags, size accordingly"
    return "AVOID — fails most checks this agent can run"


def score_token(
    *,
    gt_score: float | None,
    mint_authority: bool | None,
    freeze_authority: bool | None,
    top10_holder_pct: float | None,
    holder_count: int | None,
    liquidity_usd: float | None,
    change_24h: float | None,
    # -- public-market signals (all from /coins/{id} market_data, keyless) --
    market_cap_usd: float | None = None,
    volume_24h_usd: float | None = None,
    change_7d: float | None = None,
    ath_change_pct: float | None = None,
    circulating_pct: float | None = None,
    range_swing_7d_pct: float | None = None,
) -> tuple[int, list[str]]:
    """Rule-based 0–100 score. Each rule is shown in the memo with its reason.

    Base 50. Onchain rules (GT Score, authorities, concentration, liquidity)
    only move the score when the Analyst key supplies them; in public mode
    the market rules below do the calibration instead, so two tokens with
    different market profiles do NOT both land on a flat 50/100.
    """
    score = 50
    reasons: list[str] = []

    if gt_score is not None:
        pts = int(max(0, min(20, (gt_score - 30) / 70 * 20)))
        score += pts - 10
        reasons.append(f"GT Score {gt_score:.1f}: {'+' if pts - 10 >= 0 else ''}{pts - 10} pts")
    else:
        reasons.append("GT Score not available: 0 pts")

    if mint_authority is False:
        score += 10
        reasons.append("Mint authority revoked: +10 pts")
    elif mint_authority is True:
        score -= 15
        reasons.append("Mint authority still live (supply can inflate): -15 pts")
    else:
        reasons.append("Mint authority unknown: 0 pts")

    if freeze_authority is False:
        score += 5
        reasons.append("Freeze authority revoked: +5 pts")
    elif freeze_authority is True:
        score -= 10
        reasons.append("Freeze authority still live (holders can be frozen): -10 pts")

    if top10_holder_pct is not None:
        if top10_holder_pct < 20:
            score += 10
            reasons.append(f"Top-10 holders {top10_holder_pct:.1f}% (<20%): +10 pts")
        elif top10_holder_pct > 50:
            score -= 15
            reasons.append(f"Top-10 holders {top10_holder_pct:.1f}% (>50%): -15 pts")
        else:
            reasons.append(f"Top-10 holders {top10_holder_pct:.1f}%: 0 pts")
    else:
        reasons.append("Holder concentration not available (needs Analyst key): 0 pts")

    if liquidity_usd is not None:
        if liquidity_usd >= 1_000_000:
            score += 10
            reasons.append(f"Liquidity ${liquidity_usd:,.0f} (≥$1M): +10 pts")
        elif liquidity_usd < 50_000:
            score -= 10
            reasons.append(f"Liquidity ${liquidity_usd:,.0f} (<$50k, thin): -10 pts")
        else:
            reasons.append(f"Liquidity ${liquidity_usd:,.0f}: 0 pts")
    else:
        reasons.append("Liquidity not available: 0 pts")

    if holder_count is not None and holder_count < 100:
        score -= 5
        reasons.append(f"Only {holder_count} holders: -5 pts")

    if change_24h is not None and abs(change_24h) > 50:
        reasons.append(f"24h move {change_24h:+.1f}% — extreme volatility, not scored")

    # -- public-market calibration (keyless, from /coins/{id} market_data) --
    if market_cap_usd is not None:
        if market_cap_usd >= 1_000_000_000:
            score += 10
            reasons.append(f"Market cap ${market_cap_usd:,.0f} (≥$1B, established): +10 pts")
        elif market_cap_usd >= 100_000_000:
            score += 5
            reasons.append(f"Market cap ${market_cap_usd:,.0f} (≥$100M): +5 pts")
        elif market_cap_usd < 1_000_000:
            score -= 10
            reasons.append(f"Market cap ${market_cap_usd:,.0f} (<$1M, micro-cap): -10 pts")
        elif market_cap_usd < 10_000_000:
            score -= 5
            reasons.append(f"Market cap ${market_cap_usd:,.0f} (<$10M, small): -5 pts")
        else:
            reasons.append(f"Market cap ${market_cap_usd:,.0f}: 0 pts")
    else:
        reasons.append("Market cap not available: 0 pts")

    if market_cap_usd and volume_24h_usd is not None:
        turnover = volume_24h_usd / market_cap_usd if market_cap_usd else 0
        if turnover >= 0.10:
            score += 5
            reasons.append(f"24h turnover {turnover:.0%} of market cap (liquid): +5 pts")
        elif turnover < 0.01:
            score -= 5
            reasons.append(f"24h turnover {turnover:.1%} of market cap (thin trading): -5 pts")
        else:
            reasons.append(f"24h turnover {turnover:.1%} of market cap: 0 pts")

    if change_7d is not None:
        if change_7d < -20:
            score -= 5
            reasons.append(f"7d change {change_7d:+.1f}% (downtrend): -5 pts")
        elif change_7d > 100:
            reasons.append(f"7d change {change_7d:+.1f}% — parabolic, flagged not scored")
        else:
            reasons.append(f"7d change {change_7d:+.1f}%: 0 pts")

    if ath_change_pct is not None and ath_change_pct <= -95:
        score -= 5
        reasons.append(f"{ath_change_pct:.1f}% below all-time high (deep drawdown): -5 pts")

    if circulating_pct is not None and circulating_pct < 50:
        score -= 5
        reasons.append(
            f"Only {circulating_pct:.0f}% of supply circulating (unlock overhang): -5 pts"
        )

    if range_swing_7d_pct is not None and range_swing_7d_pct > 60:
        score -= 5
        reasons.append(f"7d high-low swing {range_swing_7d_pct:.0f}% (very choppy): -5 pts")

    return max(0, min(100, score)), reasons


def render_markdown(memo: Memo) -> str:
    lines = [
        f"# Due-diligence memo: {memo.name} ({memo.symbol})",
        "",
        f"**Verdict: {memo.score}/100 — {memo.verdict}**",
        "",
    ]
    if memo.generated_at:
        lines += [f"_Generated {memo.generated_at} from live CoinGecko API data._", ""]
    lines += ["## Score breakdown", ""]
    for reason in memo.reasons:
        lines.append(f"- {reason}")
    lines += ["", "## Key figures", ""]
    for fig in memo.figures:
        lines.append(f"- **{fig.label}:** {fig.value} — _{fig.source}_")
    if memo.flags:
        lines += ["", "## Security flags", ""]
        for flag in memo.flags:
            lines.append(f"- ⚠ {flag}")
    if memo.unavailable:
        lines += ["", "## Not available (not guessed)", ""]
        for item in memo.unavailable:
            lines.append(f"- {item}")
    if memo.comparables:
        lines += ["", "## Same-category comparables", ""]
        for comp in memo.comparables:
            chg = comp.get("price_change_percentage_24h")
            chg_txt = f", {chg:+.1f}% (24h)" if isinstance(chg, (int, float)) else ""
            lines.append(
                f"- {comp.get('name')} ({comp.get('symbol', '').upper()}): "
                f"market cap ${comp.get('market_cap', 0):,.0f}{chg_txt}"
            )
    lines += [
        "",
        "---",
        "",
        COINGECKO_ATTRS,
        "",
        "Scores, labels and verdicts above are computed by this agent from "
        "CoinGecko API data — they are not CoinGecko fields.",
        "",
        f"Token: `{memo.mint or 'n/a'}`"
        + (f" · CoinGecko: https://www.coingecko.com/en/coins/{memo.coin_id}" if memo.coin_id else ""),
    ]
    return "\n".join(lines)
