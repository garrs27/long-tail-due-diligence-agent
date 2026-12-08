# Screenshots

PNGs of real CLI runs in public mode (no Analyst key yet — onchain sections
are honestly marked "not available" in the output itself). Each image is
rendered from a verbatim capture of the terminal output by
`scripts/render_screenshots.py` — the text is the actual run output, wrapped
at terminal width the way a terminal emulator would draw it. No mock, no
fixture, no hand-edited text.

- `01-dd-bonk.png` — `python -m longtail_dd dd BONK` (live memo, 55/100)
- `02-dd-jup.png` — `python -m longtail_dd dd JUP` (live memo, 50/100)
- `03-watch-mode.png` — `python -m longtail_dd dd --watch BONK --interval 30 --runs 2`

Captured 8 Dec 2026, WIB evening, CoinGecko public API.
