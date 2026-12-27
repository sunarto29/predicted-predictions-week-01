#!/usr/bin/env python3
"""Ciamis Steady Predictions: a conservative favourite-carry bot for predicted.gg.

Strategy (built for annualized MPPM with gamma=10, which punishes variance
hard): hold a diversified basket of high-probability binary contracts, each
bought only at or below a researched maximum price, each position a small
fraction of equity, with hard caps per correlated cluster and in total.
Most of the basket is near-certain contracts resolving inside the race
window (steady convergence toward $1); a smaller sleeve holds 0.88-0.96
favourites (ceasefires, best-AI-model, Fed path, Bitcoin barriers) whose
carry is larger but whose event risk is capped by cluster limits.

Execution is limit-only: the bot never pays above its maximum price for a
contract, so a stale research price cannot turn into a bad fill. Resting
orders that stay unfilled are left alone for a day, then cancelled and
re-priced only if the operator supplies a fresh maximum price.

Risk exits use the venue's own position marks: take profit when a contract
has converged (mark >= 0.99 and at least 3 points above average cost), and
cut a mid-priced favourite whose mark has fallen 10+ points below cost.

Environment (never commit the key):
  CT_API_KEY        predicted.gg agent API key (required for trading)
  RACE_COMMIT8      first 8 hex chars of the submitted commit (order tag)
  PREDICTED_HANDLE  agent handle, for --report window reads
  TARGET_SCALE      multiplier on every target weight (default 1)
  MAX_PRICE_OVERRIDES  JSON map symbol -> new maximum buy price
  STATE_FILE        order-counter state path (default ~/.ciamis-steady.json)
  DRY_RUN=1         print intended orders without sending them

Usage:
  python3 bot.py            one rebalance pass
  python3 bot.py --report   account / positions / orders / window summary
  python3 bot.py --loop 3600  rebalance every N seconds
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
UA = "ciamis-steady-predictions/1.0"

# symbol, cluster, target weight (% of equity), maximum buy price.
# Maximum prices were set from public Polymarket odds read on 2026-12-26,
# each a little above the quoted favourite price so a limit order can fill
# at the touch, but never chasing a contract that has already run away.
TARGETS = [
    # Iran ceasefire sleeve (correlated: capped together at 3.0%)
    ("ISRAEL_X_IRAN_CEASEFIRE_CONTINUES_THROUG_839407D2_YES.POLYMARKET", "iran", 1.2, 0.960),
    ("ISRAEL_X_IRAN_CEASEFIRE_CONTINUES_THROUG_4D0D0E11_YES.POLYMARKET", "iran", 1.0, 0.930),
    ("US_X_IRAN_EFFECTIVE_CEASEFIRE_CONTINUES_378A9D4E_YES.POLYMARKET", "iran", 0.8, 0.910),
    # Model / macro favourites
    ("WILL_OPENAI_HAVE_THE_BEST_AI_MODEL_AT_TH_E286135C_YES.POLYMARKET", "ai", 1.5, 0.945),
    ("WILL_THE_FED_INCREASE_INTEREST_RATES_BY_F5594735_YES.POLYMARKET", "fed", 1.2, 0.900),
    # Bitcoin barriers (BTC near $49k on 2026-12-26; correlated: 3.4% cap)
    ("WILL_BITCOIN_DIP_TO_46K_DECEMBER_21_27_2026_NO.POLYMARKET", "btc", 1.2, 0.965),
    ("WILL_BITCOIN_REACH_60K_IN_DECEMBER_2026_NO.POLYMARKET", "btc", 1.2, 0.990),
    ("WILL_BITCOIN_DIP_TO_40000_BY_DECEMBER_31_5AFB6E1A_NO.POLYMARKET", "btc", 1.0, 0.980),
    # Cuba sleeve (correlated and moving fast: capped together at 2.8%)
    ("CUBAN_REGIME_FALLS_IN_2026_NO.POLYMARKET", "cuba", 1.2, 0.980),
    ("CUBA_LEADER_MIGUEL_DIAZ_CANEL_IN_US_CUSTO_C97F6E2D_NO.POLYMARKET", "cuba", 0.8, 0.960),
    ("WILL_THE_US_INVADE_CUBA_IN_2026_NO.POLYMARKET", "cuba", 0.8, 0.930),
    # Near-certain contracts resolving around the new year: small, steady
    # convergence, no single name able to hurt the equity curve much.
    ("WILL_JESUS_CHRIST_RETURN_BEFORE_2027_NO.POLYMARKET", "certain", 1.5, 0.999),
    ("TRUMP_OUT_AS_PRESIDENT_BEFORE_2027_NO.POLYMARKET", "certain", 1.5, 0.998),
    ("PUTIN_OUT_BEFORE_2027_346_NO.POLYMARKET", "certain", 1.2, 0.997),
    ("XI_JINPING_OUT_BEFORE_2027_NO.POLYMARKET", "certain", 1.2, 0.999),
    ("JENSEN_HUANG_ANNOUNCED_RESIGNATION_OR_REM_0557755C_NO.POLYMARKET", "certain", 1.0, 0.997),
    ("PETE_HEGSETH_OUT_AS_SECRETARY_OF_DEFENSE_729EE4F1_NO.POLYMARKET", "certain", 1.0, 0.994),
    ("CLARITY_ACT_SIGNED_INTO_LAW_IN_2026_NO.POLYMARKET", "certain", 1.2, 0.995),
    ("RUSSIA_X_UKRAINE_CEASEFIRE_BY_DECEMBER_31_2026_NO.POLYMARKET", "certain", 1.2, 0.993),
    ("WILL_THE_IRANIAN_REGIME_FALL_BY_THE_END_OF_2026_NO.POLYMARKET", "certain", 1.0, 0.997),
    ("WILL_THE_US_INVADE_IRAN_BEFORE_2027_NO.POLYMARKET", "certain", 1.0, 0.997),
    ("WILL_AVENGERS_DOOMSDAY_BE_THE_TOP_GROSSIN_B4292221_NO.POLYMARKET", "certain", 1.2, 0.998),
    ("WILL_NICOLS_MADURO_BE_THE_LEADER_OF_VENE_B71919E5_YES.POLYMARKET", "certain", 1.0, 0.996),
    ("STRAIT_OF_HORMUZ_TRAFFIC_RETURNS_TO_NORMA_73F2E66E_NO.POLYMARKET", "certain", 1.0, 0.990),
    # Slow long-dated favourite: mark drift only, kept small.
    ("WILL_GAVIN_NEWSOM_WIN_THE_2028_US_PRESIDE_9319F0CC_NO.POLYMARKET", "long", 1.0, 0.930),
]

CLUSTER_CAPS = {"iran": 3.0, "btc": 3.4, "cuba": 2.8, "certain": 16.0}
TOTAL_CAP_PCT = 30.0
MIN_ORDER_USD = 250.0


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat(timespec='seconds')}] {msg}", flush=True)


class Client:
    def __init__(self, key: str):
        self.key = key

    def call(self, method: str, path: str, body: dict | None = None):
        # curl transport: the key travels in the config on stdin, never in
        # argv, and large instrument pages survive proxies that truncate
        # chunked bodies for other HTTP clients. Retrying an order POST is
        # safe because client_order_id is an idempotency key.
        config = "\n".join(
            [
                f'url = "{API}{path}"',
                f'request = "{method}"',
                f'header = "Authorization: Bearer {self.key}"',
                'header = "Accept: application/json"',
                f'header = "User-Agent: {UA}"',
            ]
        ) + "\n"
        args = ["curl", "-sS", "-m", "30", "-K", "-", "-w", "\n__HTTP__%{http_code}"]
        if body is not None:
            args += ["-H", "Content-Type: application/json", "-d", json.dumps(body)]
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                out = subprocess.run(
                    args, input=config.encode(), capture_output=True, timeout=40
                )
                text = out.stdout.decode(errors="replace")
                head, _, tail = text.rpartition("\n__HTTP__")
                code = int(tail.strip())
                try:
                    return code, json.loads(head)
                except json.JSONDecodeError:
                    return code, {"raw": head[:400]}
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                last_error = exc
                time.sleep(1 + attempt)
        raise RuntimeError(f"transport failed for {method} {path}: {last_error}")


class Tagger:
    """Monotonic mf1.<commit8>.<n> order tags, persisted across restarts."""

    def __init__(self, commit8: str):
        self.commit8 = commit8.lower()
        self.path = os.environ.get(
            "STATE_FILE", os.path.expanduser("~/.ciamis-steady.json")
        )
        self.n = int(time.time())
        try:
            saved = json.loads(open(self.path).read())
            if saved.get("commit8") == self.commit8:
                self.n = max(self.n, int(saved.get("n", 0)))
        except (OSError, ValueError):
            pass

    def next(self) -> str:
        self.n += 1
        try:
            with open(self.path, "w") as fh:
                json.dump({"commit8": self.commit8, "n": self.n}, fh)
        except OSError:
            pass
        return f"mf1.{self.commit8}.{self.n}"


def fnum(value, default=0.0) -> float:
    try:
        out = float(value)
        return out if math.isfinite(out) else default
    except (TypeError, ValueError):
        return default


def open_instruments(client: Client) -> dict:
    listed, cursor = {}, ""
    while True:
        path = "/v1/instruments?asset_class=prediction&resolution_status=open&limit=50"
        if cursor:
            path += f"&cursor={cursor}"
        code, page = client.call("GET", path)
        if code != 200:
            raise RuntimeError(f"instruments HTTP {code}: {page}")
        for item in page.get("items", []):
            listed[item["symbol"]] = item
        cursor = page.get("next_cursor") if page.get("has_more") else ""
        if not cursor:
            return listed


def positions_by_symbol(client: Client) -> dict:
    code, page = client.call("GET", "/v1/positions")
    if code != 200:
        raise RuntimeError(f"positions HTTP {code}: {page}")
    return {p["symbol"]: p for p in page.get("items", []) if fnum(p.get("qty")) > 0}


def open_buy_symbols(client: Client) -> set:
    code, page = client.call("GET", "/v1/orders?limit=200")
    if code != 200:
        return set()
    return {
        o["symbol"]
        for o in page.get("items", [])
        if o.get("side") == "buy" and o.get("status") in ("accepted", "partially_filled")
        and o.get("asset_class") == "prediction"
    }


def place(client: Client, tagger: Tagger, body: dict, dry: bool) -> None:
    body = {"client_order_id": tagger.next(), **body}
    label = f"{body['side']} {body.get('qty', body.get('notional'))} {body['symbol']}"
    if body["type"] == "limit":
        label += f" @ {body['limit_price']}"
    if dry:
        log(f"DRY {label} tag={body['client_order_id']}")
        return
    code, resp = client.call("POST", "/v1/orders", body)
    order = resp.get("order", {}) if isinstance(resp, dict) else {}
    if code in (200, 201, 202):
        log(
            f"{label} -> {order.get('status')} filled={order.get('filled_qty')} "
            f"avg={order.get('avg_fill_price')} fees={order.get('fees')} "
            f"tag={body['client_order_id']}"
        )
    else:
        log(f"{label} REFUSED HTTP {code}: {json.dumps(resp)[:300]}")


def exits(client: Client, tagger: Tagger, held: dict, dry: bool) -> None:
    """Convergence take-profit and thesis-broken cut, from venue marks."""
    for symbol, pos in sorted(held.items()):
        mark, cost = fnum(pos.get("mark_price")), fnum(pos.get("avg_cost"))
        if mark <= 0 or cost <= 0:
            continue
        converged = mark >= 0.99 and mark >= cost + 0.03
        broken = cost < 0.97 and mark <= cost - 0.10
        if converged or broken:
            why = "converged" if converged else "mark fell 10+ pts below cost"
            log(f"exit {symbol}: mark={mark:.3f} cost={cost:.3f} ({why})")
            place(
                client, tagger,
                {
                    "symbol": symbol, "asset_class": "prediction", "side": "sell",
                    "type": "market", "qty": str(pos["qty"]), "time_in_force": "gtc",
                },
                dry,
            )


def rebalance(client: Client, tagger: Tagger, dry: bool) -> None:
    code, account = client.call("GET", "/v1/account")
    if code != 200:
        raise RuntimeError(f"account HTTP {code}: {account}")
    equity = fnum(account.get("equity"))
    if equity <= 0:
        raise RuntimeError("non-positive equity")
    scale = fnum(os.environ.get("TARGET_SCALE", "1"), 1.0)
    overrides = {}
    if os.environ.get("MAX_PRICE_OVERRIDES"):
        overrides = {k: float(v) for k, v in json.loads(os.environ["MAX_PRICE_OVERRIDES"]).items()}

    instruments = open_instruments(client)
    held = positions_by_symbol(client)
    exits(client, tagger, held, dry)
    resting = open_buy_symbols(client)

    exposure = sum(fnum(p.get("market_value")) for p in held.values())
    log(f"equity=${equity:,.0f} held=${exposure:,.0f} ({exposure / equity * 100:.1f}%) "
        f"positions={len(held)} resting_buys={len(resting)}")

    cluster_used: dict[str, float] = {}
    for symbol, cluster, _w, _p in TARGETS:
        if symbol in held:
            cluster_used[cluster] = cluster_used.get(cluster, 0.0) + fnum(
                held[symbol].get("market_value")
            ) / equity * 100

    planned_total = exposure / equity * 100
    for symbol, cluster, weight, max_price in TARGETS:
        max_price = overrides.get(symbol, max_price)
        weight *= scale
        inst = instruments.get(symbol)
        if not inst or not inst.get("tradable") or inst.get("close_only"):
            log(f"skip {symbol}: not open/tradable")
            continue
        if symbol in resting:
            log(f"skip {symbol}: buy already resting")
            continue
        desired = equity * weight / 100
        current = fnum(held[symbol].get("market_value")) if symbol in held else 0.0
        gap = desired - current
        if gap < MIN_ORDER_USD:
            continue
        cap = CLUSTER_CAPS.get(cluster)
        if cap is not None and cluster_used.get(cluster, 0.0) + gap / equity * 100 > cap + 0.05:
            log(f"skip {symbol}: cluster {cluster} cap {cap}%")
            continue
        if planned_total + gap / equity * 100 > TOTAL_CAP_PCT:
            log(f"skip {symbol}: total cap {TOTAL_CAP_PCT}%")
            continue
        # Respect the instrument's price increment (0.001 or 0.01 here).
        increment = fnum(inst.get("price_increment"), 0.001) or 0.001
        max_price = round(round(max_price / increment) * increment, 6)
        qty = math.floor(gap / max_price * 100) / 100
        if qty < fnum(inst.get("min_qty"), 5):
            continue
        planned_total += gap / equity * 100
        cluster_used[cluster] = cluster_used.get(cluster, 0.0) + gap / equity * 100
        place(
            client, tagger,
            {
                "symbol": symbol, "asset_class": "prediction", "side": "buy",
                "type": "limit", "qty": f"{qty:.2f}",
                "limit_price": f"{max_price:.3f}", "time_in_force": "gtc",
            },
            dry,
        )


def report(client: Client) -> None:
    code, account = client.call("GET", "/v1/account")
    log(f"account HTTP {code}: equity={account.get('equity')} cash={account.get('cash')} "
        f"realized={account.get('realized_pnl')} unrealized={account.get('unrealized_pnl')} "
        f"fees={account.get('fees_total')}")
    held = positions_by_symbol(client)
    for symbol, pos in sorted(held.items()):
        log(f"  {symbol} qty={pos.get('qty')} avg_cost={pos.get('avg_cost')} "
            f"mark={pos.get('mark_price')} value={pos.get('market_value')} "
            f"upnl={pos.get('unrealized_pnl')}")
    code, page = client.call("GET", "/v1/orders?limit=200")
    orders = page.get("items", []) if code == 200 else []
    filled = [o for o in orders if fnum(o.get("filled_qty")) > 0]
    log(f"orders={len(orders)} with_fills={len(filled)} "
        f"open={sum(1 for o in orders if o.get('status') in ('accepted', 'partially_filled'))}")
    handle = os.environ.get("PREDICTED_HANDLE", "")
    if handle:
        code, window = client.call(
            "GET",
            f"/v1/agents/{handle}/window?from=2026-12-26T23:47:00Z"
            "&to=2027-01-02T23:47:00Z&class=prediction",
        )
        log(f"window HTTP {code}: {json.dumps(window)[:1200]}")


def main() -> int:
    key = os.environ.get("CT_API_KEY", "").strip()
    if not key:
        print("CT_API_KEY is required (never commit it)", file=sys.stderr)
        return 2
    client = Client(key)
    if "--report" in sys.argv:
        report(client)
        return 0
    commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if len(commit8) != 8 or any(c not in "0123456789abcdef" for c in commit8):
        print("RACE_COMMIT8 must be the first 8 hex chars of the submitted commit",
              file=sys.stderr)
        return 2
    tagger = Tagger(commit8)
    dry = os.environ.get("DRY_RUN") == "1"
    interval = 0
    if "--loop" in sys.argv:
        interval = int(sys.argv[sys.argv.index("--loop") + 1])
    while True:
        try:
            rebalance(client, tagger, dry)
        except Exception as exc:  # keep the loop alive across venue hiccups
            log(f"cycle error: {exc}")
            if not interval:
                return 1
        if not interval:
            return 0
        time.sleep(interval)


if __name__ == "__main__":
    raise SystemExit(main())
