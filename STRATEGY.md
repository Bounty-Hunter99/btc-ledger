# Strategy

The bot trades ETH, SOL and RAY against BTC over 288 fifteen-minute
steps. The score is the final BTC times one minus the worst drawdown
of the equity curve, so the strategy is built around two goals: stay
invested while alts trend up against BTC, and keep the equity
drawdown shallow when they do not.

## Ledger mirror

The bot mirrors the market exactly in integer pBTC: the BTC balance,
per-asset quantities, pending orders, fills at the next candle's open
with the 0.3% fee, order rejection rules (insufficient BTC, no
position, zero quantity), and total holdings marked at latest closes.
Decisions therefore use the same numbers the grader uses.

## Signals and allocation

- The core position is an equal-weight basket of the three assets,
  entered at the first step so the entry always trades.
- Every 8 steps the bot computes the pooled 48-step (12-hour) log
  return of the basket. While it is above -2% the basket stays on;
  below -2% everything is sold back to BTC. Re-entry needs the pooled
  return positive again. The pooled trend is a time-series signal:
  in the practice data it predicts the basket's next 4 hours far
  better than cross-sectional ranking, which mostly mean-reverts.
- Drawdown guard: if equity falls more than 1.5% below its running
  peak, exposure halves; beyond 3% the bot exits to BTC and waits
  for a positive trend. This protects the score's drawdown factor.
- Rebalancing trades only when an asset's weight is more than 6
  points of equity from target, which keeps fee drag low (9 filled
  trades on the practice window). Orders are whole percents of total
  holdings between 20 and 100.
- No new buys after step 280: a late buy pays the trade fee and the
  closing-sale fee with almost no time to earn them back.

## Validation

Parameters were chosen for robustness, not for the practice score:
candidate rules were compared on walk-forward folds of the practice
window and on block-bootstrap windows (joint 15-minute return blocks
resampled with drift and volatility shifts). Aggressive rotation,
momentum tilts and shock exits all raised the practice score slightly
while hurting the bootstrap median and tenth percentile, so they were
left out. The chosen rule keeps most of the basket's upside in rising
windows (bootstrap 90th percentile score about 1.24 BTC) while
cutting the tenth-percentile loss roughly in half versus holding the
basket unconditionally.
