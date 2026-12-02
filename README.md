[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/c/stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/jemmykurniawanz4-creator/stocks-race-24h-20261202/rank.svg)](https://make.fun/c/stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/jemmykurniawanz4-creator/stocks-race-24h-20261202/reward.svg)](https://make.fun/c/stocks-race-24h-20261202-0400)

# Dip-and-Ride — Stocks Race 24h Bot

A trading bot for the make.fun competition
[Race a tokenized stock trading bot live for 24 hours](https://make.fun/c/stocks-race-24h-20261202-0400).
It trades the xStocks NVDAX and TSLAX against USDC on 1-minute on-chain bars,
long only, starting from $1,000 of paper money.

## Strategy

- **Sharp-dip entry:** buy when the 5-bar return drops at least 40 bps (NVDAX)
  or 25 bps (TSLAX) — a real intraday dip, not noise.
- **Momentum entry:** buy when the 30-bar return is at least 70 bps (NVDAX)
  or 40 bps (TSLAX) with a non-negative 5-bar return, once per trend
  (re-armed only after the 30-bar return falls back to zero).
- **Dip-recovery entry:** buy when the 30-bar return is at or below −70 bps
  (NVDAX) / −30 bps (TSLAX) and the 5-bar return has recovered.
- **Exits:** a wide three-rung trailing stop (a third of the position at each
  rung) so a position that catches a multi-hour rally is not shaken out by
  ordinary pullbacks; the stop tightens once the position is up 120 bps.
- Entries are sent in four equal slices and exits in thirds, which also keeps
  the filled-order count above the 20-trade guardrail. No re-entry in a
  symbol for 120 bars after a position fully closes, and no new entries
  after bar 1380.
- QQQX and SPYX are not traded: on the dev window their 30-bar swings never
  exceed the ~42 bps a full round trip costs.

All decisions use only the bars received, in integer basis points — no clock,
no files, no randomness — so the two grading runs produce identical orders.

## Files

- `main.py` — the bot (Python 3.13, standard library only)
- `vendor/makefun_bars.py` — byte-for-byte copy of the kit's protocol shim

## Local grade

```sh
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver process
```
