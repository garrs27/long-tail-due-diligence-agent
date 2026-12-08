"""Fixture-based tests for the memo renderer (no network)."""

from longtail_dd.memo import (
    Figure,
    Memo,
    render_markdown,
    score_token,
    verdict_for,
)


def test_score_punishes_live_mint_and_concentration():
    score, reasons = score_token(
        gt_score=80,
        mint_authority=True,
        freeze_authority=True,
        top10_holder_pct=60,
        holder_count=500,
        liquidity_usd=2_000_000,
        change_24h=5.0,
    )
    assert score < 50
    assert any("Mint authority still live" in r for r in reasons)
    assert any(">50%" in r for r in reasons)


def test_score_rewards_revoked_authorities_and_depth():
    score, _ = score_token(
        gt_score=90,
        mint_authority=False,
        freeze_authority=False,
        top10_holder_pct=10,
        holder_count=50_000,
        liquidity_usd=5_000_000,
        change_24h=1.0,
    )
    assert score >= 75
    assert verdict_for(score).startswith("LOOKS SOLID")


def test_memo_marks_unavailable_instead_of_inventing():
    memo = Memo(
        symbol="BONK",
        name="Bonk",
        mint="DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB6Y",
        coin_id="bonk",
        score=55,
        verdict=verdict_for(55),
        reasons=["GT Score not available: 0 pts"],
        figures=[Figure("Price (USD)", "$0.000012", "GET /simple/price")],
        unavailable=["Top holders (Analyst endpoint — needs COINGECKO_API_KEY)"],
    )
    text = render_markdown(memo)
    assert "Not available (not guessed)" in text
    assert "CoinGecko API" in text
    assert "not CoinGecko fields" in text
