[![make.fun · btc-race-4h-20261129-1500](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/huahhhas/btc-scalp-race/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/huahhhas/btc-scalp-race/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)

# BTC Scalp Race Bot

A deterministic, programmatic (no model calls) 1-minute-bar scalping bot for
Coinbase Wrapped BTC (CBBTC) vs USDC. It holds a core long of 85% of equity
and trades one $100 satellite lot around it.

## Strategy

- **Opening session (scored bars 0–239):** the core long is established on the
  first bar; one $100 satellite lot flips every 10 bars (buy, sell, buy…).
  The 10-bar cadence at the minimum $100 size guarantees the race guardrail
  (≥ 20 filled trades in 240 bars) at the lowest possible cost per trade,
  while the core does the earning.
- **Trend hold (scored bars ≥ 240):** the core is kept at 85% and the
  satellite trades only on confirmed breakouts — buy $100 when the close
  clears the 10-bar high by 5 bps, exit at +40 bps take-profit or −25 bps
  stop-loss versus the entry close.

## Why this shape

A full-size round trip pays ~26–40 bps (4 bps fee + 2 bps slippage +
constant-product impact), while a typical 1-minute bar moves only ~6 bps,
so frequent full-size trading bleeds: the EMA-cross baseline loses $91 on
the dev window. Measured on the dev window, multi-bar momentum is ~0 and
the only reliable edge is the small 1-bar return autocorrelation, so the bot
keeps every tactical trade at the $100 minimum, lets the core ride the
drift, and only chases breakouts that clear the recent high by 5 bps.

## Results (dev window, `grade-local`)

- Net PnL: **+$4.03 USDC** (gate: > 0)
- Trades: **45** (25 in the first 240 bars — the race window's length)
- Max drawdown: **2.04%**
- Fees: $2.44
- Determinism: the grader's two executions reproduced byte-identical
  action logs.

## Running

Python 3.13, standard library only. `main.py` speaks
`agent-fun/bars-replay/v1` on stdin/stdout via the vendored kit shim
(`vendor/makefun_bars.py`, copied byte-for-byte from the kit SDK).
