"""Live paper-trading bot for predicted.gg (stdlib only, runs on entrant infra).

Strategy (long-only, risk-adjusted for MPPM gamma=10):
  * Signal per symbol from 15m bars: EMA(12/48) trend gap + 24h momentum,
    each normalised by realised volatility, squashed with tanh.
  * Weights proportional to positive signal, per-symbol cap, gross cap,
    volatility-target scaling (halve exposure when median daily vol is high).
  * Portfolio drawdown brake: >3% from peak halves targets, >5% flattens.
  * Per-position trailing stop at -4.5% from tracked entry price.
  * Flatten before race end to lock PnL; initial basket + flatten alone
    clears the >=10 window-fills gate.
Orders are tagged mf1.<commit8>.<n> with a persisted counter (idempotent
client_order_id, safe to retry after a restart). Keys come from the
environment only; nothing secret is read from the repository.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

CONFIG = {
    "asset_class": "stock",
    "symbols": ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META"],
    "feed": "yahoo",
    "gross_cap": 0.70,
    "per_symbol_cap": 0.15,
    "min_gross": 0.15,
    "poll_sec": 600,
    "race_end": "2026-12-23T03:44:00Z",
    "flatten_at": "2026-12-22T20:45:00Z",
    "market_hours_utc": (14 * 60 + 30, 21 * 60),
}


def http_json(url, payload=None, headers=None, timeout=30):
    data = None if payload is None else json.dumps(payload).encode()
    req = Request(url, data=data, method="GET" if payload is None else "POST",
                  headers={"Accept": "application/json", "Content-Type": "application/json",
                           "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36", **(headers or {})})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def api(path, key, payload=None):
    base = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
    return http_json(base + path, payload, {"Authorization": f"Bearer {key}"}, timeout=60)


def fetch_closes(symbol):
    """15m closes, oldest first, from a free public feed."""
    if CONFIG["feed"] == "coinbase":
        rows = http_json(f"https://api.exchange.coinbase.com/products/{symbol}/candles?granularity=900", timeout=20)
        rows = sorted(rows, key=lambda r: r[0])
        return [float(r[4]) for r in rows if float(r[4]) > 0]
    doc = http_json(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=15m", timeout=20)
    result = doc["chart"]["result"][0]
    closes = result["indicators"]["quote"][0]["close"]
    return [float(c) for c in closes if c]


def ema(values, span):
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


def signal(closes):
    """Return (score in [-1,1], daily_vol). Needs >= 60 bars."""
    if len(closes) < 60:
        return 0.0, 0.02
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    recent = rets[-96:]
    mean = sum(recent) / len(recent)
    var = sum((r - mean) ** 2 for r in recent) / max(1, len(recent) - 1)
    bar_vol = math.sqrt(var)
    daily_vol = bar_vol * math.sqrt(96 if CONFIG["feed"] == "coinbase" else 26)
    daily_vol = max(daily_vol, 0.002)
    gap = (ema(closes, 12) - ema(closes, 48)) / closes[-1]
    lookback = 96 if CONFIG["feed"] == "coinbase" else 26
    mom = closes[-1] / closes[-1 - min(lookback, len(closes) - 1)] - 1.0
    score = 0.55 * math.tanh(mom / (1.5 * daily_vol)) + 0.45 * math.tanh(gap / (0.6 * daily_vol))
    return score, daily_vol


def target_weights(scores, vols):
    """Top-5 equal basket (30% gross, guarantees >=10 fills with flatten)
    plus a positive-signal tilt up to the gross cap, vol-scaled."""
    ranked = sorted(scores, key=scores.get, reverse=True)[:5]
    weights = {s: 0.30 / len(ranked) for s in ranked}
    pos = {s: max(0.0, v) for s, v in scores.items()}
    total = sum(pos.values())
    if total <= 0:
        return weights
    median_vol = sorted(vols.values())[len(vols) // 2]
    vol_scale = min(1.0, 0.035 / median_vol) if median_vol > 0 else 1.0
    tilt_gross = max(0.0, CONFIG["gross_cap"] * vol_scale - 0.30)
    for s, v in pos.items():
        weights[s] = min(CONFIG["per_symbol_cap"], weights.get(s, 0.0) + tilt_gross * v / total)
    return weights


class Bot:
    def __init__(self):
        self.key = os.environ["CT_API_KEY"].strip()
        self.commit8 = os.environ["RACE_COMMIT8"].strip().lower()
        assert len(self.commit8) == 8 and all(c in "0123456789abcdef" for c in self.commit8)
        self.state_path = Path(os.environ.get("BOT_STATE", "bot-state.json"))
        self.state = {"seq": 0, "peak_equity": 0.0, "entries": {}}
        if self.state_path.exists():
            self.state.update(json.loads(self.state_path.read_text()))
        self.dry = os.environ.get("DRY_RUN") == "1"

    def save(self):
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state))
        tmp.replace(self.state_path)

    def order(self, symbol, side, notional=None, qty=None):
        self.state["seq"] += 1
        cid = f"mf1.{self.commit8}.{self.state['seq']}"
        body = {"client_order_id": cid, "symbol": symbol,
                "asset_class": CONFIG["asset_class"], "side": side,
                "type": "market", "time_in_force": "gtc"}
        if notional is not None:
            body["notional"] = f"{notional:.2f}"
        else:
            body["qty"] = f"{qty:.8f}".rstrip("0").rstrip(".")
        self.save()
        if self.dry:
            print("DRY", body, flush=True)
            return {"order": {"status": "dry"}}
        last = None
        for attempt in range(3):
            try:
                out = api("/v1/orders", self.key, body)
                print(cid, side, symbol, body.get("notional") or body.get("qty"),
                      out.get("order", {}).get("status"), flush=True)
                return out
            except Exception as exc:  # idempotent id: safe to resend same body
                last = exc
                print(cid, "retry", attempt, type(exc).__name__, str(exc)[:160], flush=True)
                time.sleep(10 * (attempt + 1))
        raise RuntimeError(f"order {cid} failed: {last}")

    def in_market_hours(self, now):
        mh = CONFIG["market_hours_utc"]
        if not mh:
            return True
        start, end = mh
        mins = now.hour * 60 + now.minute
        return now.weekday() < 5 and start <= mins < end

    def step(self):
        now = datetime.now(timezone.utc)
        flatten_at = datetime.fromisoformat(CONFIG["flatten_at"].replace("Z", "+00:00"))
        account = api("/v1/account", self.key)
        equity = float(account.get("equity") or 0)
        if equity <= 0:
            raise RuntimeError(f"bad equity {account}")
        self.state["peak_equity"] = max(self.state["peak_equity"], equity)
        drawdown = 1 - equity / self.state["peak_equity"] if self.state["peak_equity"] else 0
        positions = {}
        for item in api("/v1/positions", self.key).get("positions", []):
            positions[str(item["symbol"])] = item
        print(now.isoformat(), "equity", round(equity, 2), "dd", round(drawdown, 4),
              "positions", list(positions), flush=True)

        if now >= flatten_at or drawdown > 0.05:
            for sym, item in positions.items():
                qty = abs(float(item.get("qty") or item.get("quantity") or 0))
                if qty > 0:
                    self.order(sym, "sell", qty=qty)
                    self.state["entries"].pop(sym, None)
            self.save()
            return now >= flatten_at

        if not self.in_market_hours(now):
            print("outside market hours, waiting", flush=True)
            return False

        scores, vols, prices = {}, {}, {}
        for sym in CONFIG["symbols"]:
            try:
                closes = fetch_closes(sym)
                scores[sym], vols[sym] = signal(closes)
                prices[sym] = closes[-1]
            except Exception as exc:
                print(sym, "feed error", type(exc).__name__, str(exc)[:120], flush=True)
        if not scores:
            return False
        weights = target_weights(scores, vols)
        if drawdown > 0.03:
            weights = {s: w / 2 for s, w in weights.items()}
        print("scores", {s: round(v, 3) for s, v in scores.items()},
              "weights", {s: round(w, 3) for s, w in weights.items() if w > 0}, flush=True)

        for sym in CONFIG["symbols"]:
            if sym not in prices:
                continue
            item = positions.get(sym, {})
            qty = float(item.get("qty") or item.get("quantity") or 0)
            mark = float(item.get("mark_price") or item.get("current_price") or prices[sym])
            current = qty * mark
            entry = self.state["entries"].get(sym)
            if qty > 0 and entry and prices[sym] < entry * 0.955:
                self.order(sym, "sell", qty=qty)
                self.state["entries"].pop(sym, None)
                continue
            target = equity * weights.get(sym, 0.0)
            delta = target - current
            if abs(delta) < max(500.0, equity * 0.015):
                continue
            if delta > 0:
                self.order(sym, "buy", notional=delta)
                if sym not in self.state["entries"]:
                    self.state["entries"][sym] = prices[sym]
            elif qty > 0:
                sell_qty = min(qty, abs(delta) / mark)
                self.order(sym, "sell", qty=sell_qty)
                if sell_qty >= qty * 0.999:
                    self.state["entries"].pop(sym, None)
        self.save()
        return False

    def run(self):
        while True:
            try:
                done = self.step()
            except Exception as exc:
                print("step error", type(exc).__name__, str(exc)[:300], flush=True)
                done = False
            if done or os.environ.get("ONCE") == "1":
                return 0
            time.sleep(CONFIG["poll_sec"])


if __name__ == "__main__":
    raise SystemExit(Bot().run())
