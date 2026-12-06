#!/usr/bin/env python3
"""BTC Ledger bot v2: trend-gated equal-weight basket with tight drawdown guards.

Reads one BTC-quoted 15-minute candle per line on stdin (ETH, SOL, RAY),
answers exactly one decision line per candle, and mirrors the ledger
exactly in integer pBTC: balances, quantities, pending orders and fills
at the next candle's open with the 0.3% fee.

Strategy (causal; see STRATEGY.md):
- Start invested in an equal-weight basket of ETH, SOL and RAY.
- Every 12 steps, look at the pooled 16-step (4h) log return of the
  basket: leave for BTC when it falls below -3%, re-enter when it is
  positive again.
- Drawdown guard on the equity curve: above 0.8% drawdown from the
  peak halve exposure; above 1.6% exit to BTC until the trend is
  positive again. The score multiplies final BTC by one minus the
  worst drawdown, so keeping the drawdown shallow is worth more than
  chasing the last part of a rally.
- Rebalance toward target weights only when an asset is more than 6
  points of equity away from target; orders are whole percents of
  total holdings, 20..100, as the protocol requires.
- No new buys after step 280.

Parameters were chosen on 1,200 drift-neutral block-bootstrap windows
plus walk-forward folds of the practice data, optimizing the median
and tenth-percentile score rather than the practice score (see
STRATEGY.md).
"""

import json
import math
import sys

UNIVERSE = ("ETH", "SOL", "RAY")
PBTC = 10 ** 12
START = PBTC

LOOKBACK = 16
REBAL_EVERY = 12
BAND = 0.06
ENTER = 0.0
EXIT = -0.03
DD_HALF = 0.008
DD_FULL = 0.016
NO_BUY_AFTER = 280


def value(qty, price):
    return qty * price // PBTC


def after_fee(x):
    return x * 9970 // 10000


class Bot:
    def __init__(self):
        self.btc = START
        self.qty = {a: 0 for a in UNIVERSE}
        self.latest = {}
        self.pending = []  # [asset, side, amount] amount = spend (buy) or qty (sell)
        self.closes = {a: {} for a in UNIVERSE}  # step -> close
        self.step = -1
        self.first_t = None
        self.current_t = None
        self.targets = {a: 1.0 / 3.0 for a in UNIVERSE}
        self.invested = True
        self.last_rebal = -10 ** 9
        self.peak = float(START)

    def equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0 and a in self.latest:
                e += value(q, self.latest[a])
        return e

    def apply_fills_for(self, asset, open_price):
        """Fill pending orders of one asset at its new candle's open."""
        rest = []
        for p_asset, side, amount in self.pending:
            if p_asset != asset:
                rest.append((p_asset, side, amount))
                continue
            if side == "buy":
                q = after_fee(amount) * PBTC // open_price
                if q > 0:
                    self.btc -= amount
                    self.qty[asset] += q
            else:
                gross = value(amount, open_price)
                self.btc += after_fee(gross)
                self.qty[asset] -= amount
        self.pending = rest

    def close_at(self, asset, step):
        """Latest close of asset at or before step, or None."""
        hist = self.closes[asset]
        s = step
        while s >= 0:
            if s in hist:
                return hist[s]
            s -= 1
        return None

    def pooled_return(self, kk):
        if kk < LOOKBACK:
            return None
        total = 0.0
        for a in UNIVERSE:
            now = self.close_at(a, kk)
            then = self.close_at(a, kk - LOOKBACK)
            if now is None or then is None:
                return None
            total += math.log(now / then)
        return total / len(UNIVERSE)

    def rebalance_targets(self):
        kk = self.step - 1
        expo = 1.0 if self.invested else 0.0
        pr = self.pooled_return(kk)
        if pr is not None:
            if not self.invested and pr > ENTER:
                self.invested = True
            if self.invested and pr < EXIT:
                self.invested = False
            expo = 1.0 if self.invested else 0.0
            if self.invested:
                eq = self.equity()
                if eq > self.peak:
                    self.peak = float(eq)
                dd = 1.0 - eq / self.peak
                if dd > DD_FULL:
                    expo = 0.0
                    self.invested = False
                elif dd > DD_HALF:
                    expo = 0.5
        self.targets = {a: expo / len(UNIVERSE) for a in UNIVERSE}
        self.last_rebal = self.step

    def decide(self, asset):
        eq = self.equity()
        if eq > self.peak:
            self.peak = float(eq)
        target = self.targets[asset]
        if eq <= 0:
            return {"action": "hold"}
        pend_sell = sum(amt for pa, side, amt in self.pending if side == "sell" and pa == asset)
        pend_buy = sum(amt for pa, side, amt in self.pending if side == "buy" and pa == asset)
        cur = (value(self.qty[asset] - pend_sell, self.latest[asset]) + pend_buy) / eq
        delta = target - cur
        if delta > BAND:
            if self.step > NO_BUY_AFTER:
                return {"action": "hold"}
            pct = max(20, min(100, int(round(delta * 100))))
            spend = eq * pct // 100
            waiting = sum(amt for pa, side, amt in self.pending if side == "buy")
            if spend > self.btc - waiting:
                return {"action": "hold"}
            self.pending.append((asset, "buy", spend))
            return {"action": "buy", "pct": pct}
        if delta < -BAND:
            pct = max(20, min(100, int(round(-delta * 100))))
            want = eq * pct // 100
            left = self.qty[asset] - pend_sell
            if left <= 0:
                return {"action": "hold"}
            q = want * PBTC // self.latest[asset]
            if q == 0:
                return {"action": "hold"}
            self.pending.append((asset, "sell", min(q, left)))
            return {"action": "sell", "pct": pct}
        return {"action": "hold"}

    def on_line(self, line):
        try:
            d = json.loads(line)
            asset = d["asset"]
            t = int(d["t"])
            o = int(d["open"])
            c = int(d["close"])
        except Exception:
            return {"action": "hold"}
        if asset not in UNIVERSE:
            return {"action": "hold"}
        if self.first_t is None:
            self.first_t = t
        if self.current_t is None or t != self.current_t:
            self.current_t = t
            # Step index from the close time itself, so a step with no
            # lines at all (no BTC candle) still advances the count.
            self.step = (t - self.first_t) // 900000
            first_of_step = True
        else:
            first_of_step = False
        # This asset's pending orders fill at this candle's open.
        self.apply_fills_for(asset, o)
        self.latest[asset] = c
        self.closes[asset][self.step] = c
        if first_of_step and self.step >= 1 and self.step - self.last_rebal >= REBAL_EVERY:
            self.rebalance_targets()
        return self.decide(asset)


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        if not line.strip():
            continue
        ans = bot.on_line(line)
        out.write(json.dumps(ans, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
