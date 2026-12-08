"""Transparent scoring + markdown memo renderer.

Every point in the score carries its reason, and every figure in the memo
carries its source. A figure the API cannot supply is rendered as
"not available" — never guessed, never filled from a fixture in a live memo.
"""

from __future__ import annotations

from dataclasses import dataclass, field

COINGECKO_ATTRS = "Data: CoinGecko API — https://www.coingecko.com/en/api"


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
) -> tuple[int, list[str]]:
    """Rule-based 0–100 score. Each rule is shown in the memo with its reason."""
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

    return max(0, min(100, score)), reasons


def render_markdown(memo: Memo) -> str:
    lines = [
        f"# Due-diligence memo: {memo.name} ({memo.symbol})",
        "",
        f"**Verdict: {memo.score}/100 — {memo.verdict}**",
        "",
        "## Score breakdown",
        "",
    ]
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
            lines.append(
                f"- {comp.get('name')} ({comp.get('symbol', '').upper()}): "
                f"market cap ${comp.get('market_cap', 0):,.0f}"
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
