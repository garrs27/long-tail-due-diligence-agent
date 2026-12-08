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


# --- public-mode calibration (8 Dec 2026): two tokens with different market
# profiles must NOT both land on a flat 50/100 when no Analyst key is set. ---

def _public_kwargs(**over):
    base = dict(
        gt_score=None,
        mint_authority=None,
        freeze_authority=None,
        top10_holder_pct=None,
        holder_count=None,
        liquidity_usd=None,
        change_24h=1.0,
        market_cap_usd=500_000_000,
        volume_24h_usd=50_000_000,
        change_7d=2.0,
        ath_change_pct=-60.0,
        circulating_pct=90.0,
        range_swing_7d_pct=20.0,
    )
    base.update(over)
    return base


def test_public_mode_scores_differ_by_market_profile():
    big_liquid, _ = score_token(**_public_kwargs())
    micro_thin, _ = score_token(
        **_public_kwargs(
            market_cap_usd=500_000,
            volume_24h_usd=1_000,
            change_7d=-30.0,
            ath_change_pct=-98.0,
            circulating_pct=30.0,
        )
    )
    assert big_liquid > 50 > micro_thin
    assert big_liquid - micro_thin >= 25


def test_market_cap_tiers():
    s_billion, _ = score_token(**_public_kwargs(market_cap_usd=2_000_000_000))
    s_micro, _ = score_token(**_public_kwargs(market_cap_usd=500_000))
    assert s_billion > s_micro


def test_thin_turnover_and_drawdown_penalised():
    s, reasons = score_token(
        **_public_kwargs(volume_24h_usd=100_000, ath_change_pct=-97.0)
    )
    assert any("thin trading" in r for r in reasons)
    assert any("deep drawdown" in r for r in reasons)


def test_fmt_price_keeps_microcap_digits():
    from longtail_dd.memo import fmt_price

    assert fmt_price(0.00000191) == "$0.00000191"
    assert fmt_price(0.199672) == "$0.199672"
    assert fmt_price(1.21) == "$1.21"
    assert fmt_price(1234.5) == "$1,234.50"


def test_memo_renders_generated_at_and_comparables():
    memo = Memo(
        symbol="BONK",
        name="Bonk",
        mint="DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB6Y",
        coin_id="bonk",
        score=55,
        verdict=verdict_for(55),
        reasons=["Market cap $168,815,340 (≥$100M): +5 pts"],
        figures=[],
        comparables=[
            {"name": "dogwifhat", "symbol": "wif", "market_cap": 500_000_000,
             "price_change_percentage_24h": -1.5}
        ],
        generated_at="2026-12-08 20:45 WIB",
    )
    text = render_markdown(memo)
    assert "Generated 2026-12-08 20:45 WIB" in text
    assert "dogwifhat (WIF)" in text
    assert "-1.5% (24h)" in text


def test_pick_category_prefers_specific_over_generic():
    from longtail_dd.cli import _pick_category

    assert _pick_category(
        ["Solana Ecosystem", "Meme", "Solana Meme", "Dog-Themed"]
    ) == "Solana Meme"
    assert _pick_category(
        ["Solana Ecosystem", "Decentralized Exchange (DEX)"]
    ) == "Decentralized Exchange (DEX)"
    assert _pick_category(["Solana Ecosystem"]) == "Solana Ecosystem"
    assert _pick_category([]) is None
