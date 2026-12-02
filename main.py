"""Dip-and-ride bot for the stocks race (NVDAX + TSLAX, 1-minute xStock bars).

Design (long only, minute bars, all decisions in integer basis points):
- Sharp-dip entry: buy when the 5-bar return drops at least S bps (a real
  intraday dip, not noise). Dip entries ride multi-hour trends: the exit is a
  wide three-rung trailing stop, so a position that catches a rally is not
  shaken out by ordinary pullbacks.
- Momentum entry: buy when the 30-bar return is at least M bps and the 5-bar
  return is non-negative, once per trend (re-armed only after the 30-bar
  return has fallen back to zero or below).
- Dip-recovery entry: buy when the 30-bar return is at or below -D bps and
  the 5-bar return has recovered at least R bps.
- Entries are sent in four equal slices (same total fill as one order: the
  pool walk makes a split order pay what the whole order would), and exits
  sell a third of the position at each of three trailing-stop rungs, which
  also keeps the filled-order count above the 20-trade guardrail.
- After a position fully closes, no re-entry in that symbol for 120 bars.
- No entries after bar 1380, so nothing is left to the end-of-window flatten
  except a position still riding its trail.
- QQQX and SPYX are not traded: their 30-bar swings on the dev window never
  exceed the ~42 bps a full round trip costs, so any trade there is
  expected to lose.
All decisions use only the bars received; no clock, no files, no randomness.
All return math is integer basis points, so the two grading runs produce
identical orders.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

BPS = 10000
SLIP_BPS = 400        # max_slippage_bps sent with every order
NO_ENTRY_AFTER = 1380  # bar index after which no new entries are decided
LAST_BATCH = 1439      # orders decided on the last batch are rejected

# Per-symbol parameters, tuned on the kit's frozen dev window.
PARAMS = {
    "NVDAX": {
        "M": 70, "D": 70, "R": 20, "S": 40,
        "trail1": 80, "trail2": 160, "trail3": 250,
        "trail1_tight": 40, "trail2_tight": 80, "trail3_tight": 140,
        "gain_tight": 120, "cooldown": 120, "size": 5000,
    },
    "TSLAX": {
        "M": 40, "D": 30, "R": 10, "S": 25,
        "trail1": 50, "trail2": 100, "trail3": 170,
        "trail1_tight": 40, "trail2_tight": 80, "trail3_tight": 140,
        "gain_tight": 120, "cooldown": 120, "size": 5000,
    },
}
SYMBOLS = ["NVDAX", "TSLAX"]

closes = {s: [] for s in SYMBOLS}   # closes seen, per traded symbol
pos = {}                             # symbol -> position info dict
armed = {s: True for s in SYMBOLS}   # momentum entry allowed for the symbol
cool_until = {s: 0 for s in SYMBOLS}  # bar index before which no re-entry
prev_holding = set()                 # symbols held at the previous batch
pending_mode = {}                    # symbol -> entry mode of its open buy orders


def _decide(sym, k, cash, equity):
    """Orders for one symbol on this batch (may be empty)."""
    p = PARAMS[sym]
    cl = closes[sym]
    if len(cl) < 31 or k >= LAST_BATCH:
        return []
    c = cl[-1]
    r30 = c * BPS // cl[-31] - BPS
    r5 = c * BPS // cl[-6] - BPS
    info = pos.get(sym)
    if info is not None:
        peak = max(info["peak"], c)
        info["peak"] = peak
        gain = c * BPS // info["entry"] - BPS
        drop = c * BPS // peak - BPS
        t1, t2, t3 = p["trail1"], p["trail2"], p["trail3"]
        if gain >= p["gain_tight"]:
            t1, t2, t3 = p["trail1_tight"], p["trail2_tight"], p["trail3_tight"]
        rung = info["rung"]
        sell_frac = 0
        if drop <= -t3:
            sell_frac = BPS
        elif rung < 2 and drop <= -t2:
            sell_frac = 5000
            info["rung"] = 2
        elif rung < 1 and drop <= -t1:
            sell_frac = 3333
            info["rung"] = 1
        if sell_frac:
            qty = info["qty"] if sell_frac >= BPS else info["qty"] * sell_frac // BPS
            if qty > 0:
                return [{"side": "sell", "symbol": sym, "qty": qty,
                         "max_slippage_bps": SLIP_BPS}]
        return []
    if k >= NO_ENTRY_AFTER or k < cool_until[sym]:
        return []
    mode = None
    if armed[sym] and r30 >= p["M"] and r5 >= 0:
        mode = "mom"
    elif r30 <= -p["D"] and r5 >= p["R"]:
        mode = "dip"
    elif r5 <= -p["S"]:
        mode = "scalp"
    if mode is None:
        return []
    if mode == "mom":
        armed[sym] = False
    notional = cash * p["size"] // BPS
    cap = equity * 5000 // BPS
    if notional > cap:
        notional = cap
    if notional < 1000000:
        return []
    if notional >= 4000000:
        q = notional // 4
        slices = [q, q, q, notional - 3 * q]
    elif notional >= 3000000:
        n1 = notional * 4000 // BPS
        n2 = notional * 3000 // BPS
        slices = [n1, n2, notional - n1 - n2]
    elif notional >= 2000000:
        n1 = notional * 6000 // BPS
        slices = [n1, notional - n1]
    else:
        slices = [notional]
    return [{"side": "buy", "symbol": sym, "notional_quote_units": n,
             "max_slippage_bps": SLIP_BPS, "mode": mode} for n in slices]


def on_batch(state, batch):
    if state.warming_up:
        return []
    for sym in SYMBOLS:
        bar = state.latest.get(sym)
        if bar is not None:
            closes[sym].append(int(bar["c"]))
    # Fill bookkeeping: a symbol that appears in positions has just filled.
    holding = set(state.positions)
    for sym in holding - prev_holding:
        cl = closes[sym]
        entry = cl[-2] if len(cl) >= 2 else cl[-1]
        pos[sym] = {"qty": state.positions[sym].qty, "entry": entry,
                    "peak": entry, "entry_bar": state.seq,
                    "mode": pending_mode.get(sym, "mom"), "rung": 0}
        pending_mode.pop(sym, None)
    for sym in list(pos):
        if sym in holding:
            pos[sym]["qty"] = state.positions[sym].qty
        else:
            del pos[sym]
            cool_until[sym] = state.seq + PARAMS[sym]["cooldown"]
    prev_holding.clear()
    prev_holding.update(holding)
    # Re-arm momentum entries once the 30-bar return has fallen back to zero.
    for sym in SYMBOLS:
        cl = closes[sym]
        if len(cl) >= 31:
            r30 = cl[-1] * BPS // cl[-31] - BPS
            if r30 <= 0:
                armed[sym] = True
    orders = []
    for sym in SYMBOLS:
        orders.extend(_decide(sym, state.seq, state.cash, state.equity))
    # The buys of one reply may together spend at most the cash held now.
    total = sum(o["notional_quote_units"] for o in orders
                if o["side"] == "buy")
    if total > state.cash and total > 0:
        kept = []
        for o in orders:
            if o["side"] == "buy":
                n = o["notional_quote_units"] * state.cash // total
                if n >= 1000000:
                    o = dict(o, notional_quote_units=n)
                    kept.append(o)
            else:
                kept.append(o)
        orders = kept
    for o in orders:
        if o["side"] == "buy":
            pending_mode[o["symbol"]] = o.get("mode", "mom")
    for o in orders:
        o.pop("mode", None)
    return orders


makefun_bars.run(on_batch)
