"""Price bars for the charts: one Yahoo chart request per ticker.

Same endpoint and fallback the skills use: query2 first, query1 on a 429 or 5xx,
one retry after a 5-second wait on a 429. Free, unofficial, can lag.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (compatible; stock-trading-agent/0.1)"
HOSTS = ("query2", "query1")
BACKOFF = 5.0


class BarsError(Exception):
    pass


def _get(path: str) -> str:
    last = "no answer"
    for host in HOSTS:
        url = "https://%s.finance.yahoo.com%s" % (host, path)
        for attempt in (0, 1):
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    return r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                last = "HTTP %d" % e.code
                if e.code == 429 and attempt == 0:
                    time.sleep(BACKOFF)
                    continue
                if e.code == 429 or e.code >= 500:
                    break
                raise BarsError("Yahoo answered HTTP %d for %s" % (e.code, url.split("?")[0])) from None
            except (urllib.error.URLError, OSError) as e:
                last = "network error: %s" % (getattr(e, "reason", None) or e)
                break
    raise BarsError("Yahoo did not answer (%s on query2 and query1)" % last)


def parse(text: str, symbol: str, interval: str) -> dict:
    try:
        res = json.loads(text)["chart"]["result"][0]
    except (ValueError, KeyError, TypeError, IndexError):
        raise BarsError("Yahoo returned no chart for %s" % symbol) from None
    meta = res.get("meta") or {}
    q = ((res.get("indicators") or {}).get("quote") or [{}])[0] or {}
    fmt = "%Y-%m-%d %H:%M" if interval != "1d" else "%Y-%m-%d"
    bars = []
    for i, ts in enumerate(res.get("timestamp") or []):
        def at(k):
            arr = q.get(k) or []
            return arr[i] if i < len(arr) else None
        c = at("close")
        if ts is None or c is None:
            continue
        o, h, lo = at("open"), at("high"), at("low")
        bars.append({
            "t": datetime.fromtimestamp(int(ts), NY).strftime(fmt),
            "o": float(c if o is None else o), "h": float(c if h is None else h),
            "l": float(c if lo is None else lo), "c": float(c), "v": int(at("volume") or 0),
        })
    return {
        "symbol": symbol.upper(), "interval": interval, "source": "yahoo",
        "prev_close": meta.get("chartPreviousClose") if interval == "1d" else meta.get("previousClose") or meta.get("chartPreviousClose"),
        "fetched_at": datetime.now(NY).strftime("%Y-%m-%d %H:%M ET"),
        "bars": bars,
    }


def intraday(symbol: str, day: str) -> dict:
    """Today's 5-minute bars, regular session only (9:30 to 16:00 ET)."""
    sym = symbol.upper().replace(".", "-")
    doc = parse(_get("/v8/finance/chart/%s?range=1d&interval=5m" % sym), symbol, "5m")
    now = datetime.now(NY).strftime("%Y-%m-%d %H:%M")
    doc["bars"] = [b for b in doc["bars"] if b["t"].startswith(day) and "09:30" <= b["t"][11:] < "16:00"
                   and _plus5(b["t"]) <= now]   # completed bars only, like the skills
    return doc


def _plus5(t: str) -> str:
    dt = datetime.strptime(t, "%Y-%m-%d %H:%M")
    return (dt.replace(tzinfo=None) + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M")


def daily(symbol: str) -> dict:
    """About 6 months of daily bars: enough for a 3-month view with a 20-day average and RSI 14."""
    sym = symbol.upper().replace(".", "-")
    return parse(_get("/v8/finance/chart/%s?range=6mo&interval=1d" % sym), symbol, "1d")
