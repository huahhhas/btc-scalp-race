"""BTC scalp bot for btc-race-4h-20261129-1500 (agent-fun/bars-replay/v1).

Strategy, written from scratch (stdlib only, deterministic, no clock/env/files):
one asset CBBTC vs USDC, start 1,000 USDC, long only.

Two phases, keyed on the scored-bar index (bars the bot has answered):
  * Opening session (scored bars 0..239): hold a core long of 85% of equity and
    flip one $100 satellite lot every 10 bars (buy, then sell, then buy...).
    The flip cadence guarantees the trade count the race guardrail needs
    (>= 20 filled trades in 240 bars) at the smallest allowed size, so each
    flip costs only ~8 bps one way; the core does the earning.
  * Trend hold (scored bars >= 240): keep the core at 85% and trade the
    satellite only on confirmed breakouts: buy $100 when the close clears
    the 10-bar high by 5 bps, exit at +40 bps take-profit or -25 bps
    stop-loss versus the entry close. Breakouts confirmed past the high
    carry the only momentum edge found in the dev window (1-bar return
    autocorrelation ~+0.09, multi-bar momentum ~0), so the satellite stays
    out the rest of the time instead of churning on noise. After a
    stop-loss exit the satellite sits out for 10 bars (SL_COOLDOWN_BARS):
    a stop-out means the breakout just failed, so re-entering on the very
    next breakout signal would usually buy straight back into the same
    whipsaw; the cooldown lets the failed move clear before risking the
    next $100 lot. Take-profit exits carry no cooldown — a win is not
    evidence the next breakout is bad.

Costs: a full-size round trip pays ~26-40 bps in fee (4 bps) + slippage
(2 bps) + constant-product impact, while a typical 1-minute bar moves only
~6 bps, so frequent full-size trading bleeds (the EMA-cross baseline loses
$91 on the dev window). This bot therefore keeps every tactical trade at
the $100 minimum and lets the core ride the drift.

Determinism: all decisions are integer comparisons on closes, cash, qty and
equity supplied by the harness; no randomness, no wall clock, no environment,
no files. Two runs on the same data produce byte-identical action logs.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
LOT = 100_000_000            # $100 in quote units (min notional per buy)
SELL_WORTH = 102_000_000     # $102 worth when selling a lot (clears the $100
                             # min-notional rule despite integer truncation)
CORE_W_BPS = 8500            # core target: 85% of equity
PHASE_BARS = 240             # opening session length, in scored bars
FLIP_EVERY = 10              # satellite flip cadence in the opening session
BRK_N = 10                   # breakout lookback (bars)
BRK_BUF_BPS = 5              # close must clear the N-bar high by this much
TP_BPS = 40                  # satellite take-profit, bps vs entry close
SL_BPS = 25                  # satellite stop-loss, bps vs entry close
SL_COOLDOWN_BARS = 10        # bars to sit out after a stop-loss exit
                             # before the next breakout satellite entry
MAX_SLIP_BPS = 100           # 1% past the latest close


class Bot:
    def __init__(self):
        self.closes = []     # closes seen, oldest first (ints, price units)
        self.scored = 0      # scored bars answered (excludes warm-up)
        self.core_bought = False
        self.sat = False     # one $100 satellite lot held
        self.entry = None    # close at which the satellite was bought
        self.sl_cooldown_until = -10 ** 9  # first scored bar a breakout
                             # entry is allowed again after an SL exit
        self.last_flip = -10 ** 9

    def _buy(self, state, amount):
        if amount < LOT or amount > state.cash:
            return None
        return {"side": "buy", "symbol": SYMBOL,
                "notional_quote_units": amount,
                "max_slippage_bps": MAX_SLIP_BPS}

    def _sell_sat(self, state):
        if not self.sat:
            return None
        holding = state.positions.get(SYMBOL)
        if holding is None or holding.qty <= 0:
            self.sat = False
            self.entry = None
            return None
        close = state.close(SYMBOL)
        if close is None:
            return None
        qty = SELL_WORTH * 10 ** 7 // close
        qty = min(qty, holding.qty)
        if qty <= 0:
            return None
        self.sat = False
        self.entry = None
        return {"side": "sell", "symbol": SYMBOL, "qty": qty,
                "max_slippage_bps": MAX_SLIP_BPS}

    def on_batch(self, state, batch):
        if state.warming_up:
            return []
        close = state.close(SYMBOL)
        if close is None:
            return []
        self.closes.append(close)
        i = self.scored
        self.scored += 1

        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding else 0
        val = state.value(SYMBOL, qty) if qty else 0

        if not self.core_bought:
            self.core_bought = True
            target = state.equity * CORE_W_BPS // 10000
            if val < target and state.cash > LOT:
                amt = min(target - val, state.cash - LOT)
                order = self._buy(state, amt)
                if order is not None:
                    return [order]
            return []

        if i < PHASE_BARS:
            if i - self.last_flip >= FLIP_EVERY:
                self.last_flip = i
                if self.sat:
                    order = self._sell_sat(state)
                    return [order] if order is not None else []
                if state.cash >= LOT and val + LOT <= state.equity + 20_000_000:
                    self.sat = True
                    self.entry = close
                    order = self._buy(state, LOT)
                    return [order] if order is not None else []
            return []

        # Trend-hold phase.
        if self.sat and self.entry is not None:
            if (close * 10000 >= self.entry * (10000 + TP_BPS)
                    or close * 10000 <= self.entry * (10000 - SL_BPS)):
                if close * 10000 <= self.entry * (10000 - SL_BPS):
                    # Stopped out: sit out SL_COOLDOWN_BARS before the
                    # next breakout entry, so a failed breakout is not
                    # chased straight back into the same whipsaw.
                    self.sl_cooldown_until = i + SL_COOLDOWN_BARS
                order = self._sell_sat(state)
                return [order] if order is not None else []
            return []

        target = state.equity * CORE_W_BPS // 10000
        if val < target - LOT and state.cash >= LOT + 50_000_000:
            amt = min(target - val, state.cash - LOT)
            order = self._buy(state, amt)
            if order is not None:
                return [order]

        if len(self.closes) > BRK_N:
            hi = max(self.closes[-BRK_N - 1:-1])
            if (i >= self.sl_cooldown_until
                    and close * 10000 > hi * (10000 + BRK_BUF_BPS)):
                if state.cash >= LOT and val + LOT <= state.equity + 20_000_000:
                    self.sat = True
                    self.entry = close
                    order = self._buy(state, LOT)
                    return [order] if order is not None else []
        return []


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
