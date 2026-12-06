# Strategy

The bot trades ETH, SOL and RAY against BTC over 288 fifteen-minute
steps. The score is the final BTC times one minus the worst drawdown
of the equity curve, so the strategy is built around two goals: stay
invested while alts trend up against BTC, and keep the equity
drawdown shallow when they do not. Version 2 tightens the drawdown
guard and shortens the trend window relative to version 1, after a
wider robustness search (below).

## Ledger mirror

The bot mirrors the market exactly in integer pBTC: the BTC balance,
per-asset quantities, pending orders, fills at the next candle's open
with the 0.3% fee, order rejection rules (insufficient BTC, no
position, zero quantity), and total holdings marked at latest closes.
Decisions therefore use the same numbers the grader uses. The step
index is derived from each candle's close time, so a step with no
lines at all (no BTC candle) still advances the count, and an asset
with no candle at a step simply gets no decision that step.

## Signals and allocation

- The core position is an equal-weight basket of the three assets,
  entered at the first step so the entry always trades.
- Every 12 steps the bot computes the pooled 16-step (4-hour) log
  return of the basket. While it is above -3% the basket stays on;
  below -3% everything is sold back to BTC. Re-entry needs the pooled
  return positive again.
- Drawdown guard: if equity falls more than 0.8% below its running
  peak, exposure halves; beyond 1.6% the bot exits to BTC and waits
  for a positive trend. Because the score multiplies by
  (1 - worst drawdown), cutting a drawdown early is worth more than
  the upside given up: in the bootstrap below, tightening the guard
  from v1's 1.5%/3% to 0.8%/1.6% raised the tenth-percentile score
  from 0.929 to 0.950 BTC while costing about 0.01 BTC at the 90th
  percentile.
- Rebalancing trades only when an asset's weight is more than 6
  points of equity from target, which keeps fee drag low (9 filled
  trades on the practice window). Orders are whole percents of total
  holdings between 20 and 100.
- No new buys after step 280: a late buy pays the trade fee and the
  closing-sale fee with almost no time to earn them back.

## Validation

Parameters were chosen for robustness, not for the practice score.
Candidate rules were compared on:

- Walk-forward folds of the practice window (three 96-step folds and
  two 144-step halves, each run cold from 1 BTC).
- 1,200 block-bootstrap windows: joint 15-minute (open-gap, return)
  blocks of 16 steps resampled across all three assets, with the
  practice window's drift removed so windows are drift-neutral, plus
  drift shifts of up to ±0.03% per step and volatility scalings of
  0.6x-1.5x. Half the windows use a fresh random seed the search
  never saw; rankings were unchanged.

The selection metric was the mean of the bootstrap median and
tenth-percentile score, with worst-fold score and per-window regret
against the best candidate as tie-breaks. Momentum tilts, top-1/top-2
rotation, positive-only baskets, per-asset exits, fast crash exits,
volatility scaling and slower trend gates were all tried; none beat
the equal-weight basket with the tight drawdown guard, and rotation
variants were consistently worse (cross-sectional ranking mostly
mean-reverts at this horizon, and extra turnover pays the 0.3% fee
twice).

Chosen rule vs version 1 (48-step trend, -2% exit, 1.5%/3% guard,
8-step rebalance) on the 1,200 bootstrap windows:

| metric (score, BTC) | v1 | v2 |
|---|---|---|
| median | 0.951 | 0.966 |
| 10th percentile | 0.929 | 0.950 |
| 90th percentile | 1.020 | 1.010 |
| worst fold | 0.970 | 0.972 |
| practice score | 1.0350 | 1.0355 |
| practice drawdown | 2.24% | 1.96% |

The chosen parameters sit on a plateau, not a spike: moving the
trend window to 12 or 24 steps, the exit threshold to -2% or -4%,
the guard to 0.7%/1.4% or 0.9%/1.8%, or the rebalance interval to
16 steps changes the selection metric by at most 0.004. The guard
levels are the one choice that matters much: loosening them toward
v1's levels steadily trades tenth-percentile protection for
90th-percentile upside, and the chosen point keeps most of the
protection while giving up little upside. Per fold, v2 matches or
beats v1 on three of five folds and trails by at most 0.026 on the
others (the rising third fold, where v1's looser guard rides more
of the rally).

Honest limit: in a strongly rising final window this bot will
finish well behind an unguarded basket (bootstrap up-regime median
1.00 vs 1.07 for buy-and-hold). It is built to be near the best
achievable score in flat and falling windows, which is where the
drawdown factor separates entries.
