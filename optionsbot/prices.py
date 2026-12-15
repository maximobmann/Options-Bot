"""Daily history: market prices (Yahoo), fear and options indexes (Cboe), the economy (FRED)."""
import csv
import io
import json
import time
import urllib.parse
from datetime import date, datetime, timedelta, timezone

from .store import save_prices, save_series


def eastern(now=None):
    """New York time, worked out by hand because Python on Windows has no time zone data."""
    now = now or datetime.now(timezone.utc)

    def sunday(month, nth, hour):
        first = datetime(now.year, month, 1, hour, tzinfo=timezone.utc)
        return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (nth - 1))

    summer = sunday(3, 2, 7) <= now < sunday(11, 1, 6)
    return now - timedelta(hours=4 if summer else 5)


def last_finished_day(now=None):
    """The newest date whose prices are final. Today only counts after 5pm in New York."""
    now = eastern(now)
    return (now.date() if now.hour >= 17 else now.date() - timedelta(days=1)).isoformat()


def yahoo(db, web, symbol):
    newest = db.execute("SELECT MAX(date) FROM prices WHERE symbol = ?", (symbol,)).fetchone()[0]
    rows = []
    if newest:
        rows = _yahoo_rows(web, symbol, date.fromisoformat(newest) - timedelta(days=40))
    if not rows or _history_changed(db, symbol, rows):
        rows = _yahoo_rows(web, symbol, date(1970, 1, 2))
    if not rows:
        raise ValueError("Yahoo sent no prices")
    return save_prices(db, symbol, rows)


def _yahoo_rows(web, symbol, since):
    start = int(datetime(since.year, since.month, since.day, tzinfo=timezone.utc).timestamp())
    reply = json.loads(web.get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}"
        f"?period1={start}&period2={int(time.time())}&interval=1d"))
    result = reply["chart"]["result"][0]
    if result["meta"]["dataGranularity"] != "1d":
        raise ValueError("Yahoo didn't send daily prices")
    quote = result["indicators"]["quote"][0]
    adjusted = result["indicators"]["adjclose"][0]["adjclose"]
    final, rows = last_finished_day(), {}
    for i, stamp in enumerate(result.get("timestamp", [])):
        day = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
        close = quote["close"][i]
        if close and close > 0 and day <= final:
            rows[day] = (day, quote["open"][i], quote["high"][i], quote["low"][i], close,
                         adjusted[i], quote["volume"][i])
    return list(rows.values())


def _history_changed(db, symbol, rows):
    """A split or dividend rewrites every older price, so the whole history is needed again."""
    for day, _, _, _, close, adjusted, _ in rows:
        old = db.execute("SELECT close, adj_close FROM prices WHERE symbol = ? AND date = ?",
                         (symbol, day)).fetchone()
        if old and (abs(old["close"] / close - 1) > 1e-4 or abs(old["adj_close"] / adjusted - 1) > 1e-4):
            return True
    return False


def cboe(db, web, symbol):
    body = web.get(f"https://cdn.cboe.com/api/global/us_indices/daily_prices/{symbol}_History.csv",
                   only_if_changed=True)
    if body is None:
        return 0
    final, rows = last_finished_day(), []
    table = csv.reader(io.StringIO(body.decode("utf-8-sig")))
    header = next(table)
    if header[0] != "DATE" or len(header) not in (2, 5):
        raise ValueError(f"Cboe changed its file layout: {header}")
    for line in table:
        if not line or not line[-1].strip() or float(line[-1]) <= 0:
            continue
        day = datetime.strptime(line[0], "%m/%d/%Y").date()
        if day.weekday() > 4:
            continue  # Cboe's files contain the odd weekend day, when markets are closed
        day = day.isoformat()
        if day > final:
            web.forget()  # today's numbers aren't final yet, so fetch this file again even if unchanged
            continue
        close = float(line[-1])
        start, high, low = (float(x) if x.strip() else None for x in line[1:4]) if len(header) == 5 else (None,) * 3
        rows.append((day, start, high, low, close, None, None))
    if not rows:
        raise ValueError("Cboe sent no numbers")
    return save_prices(db, symbol, rows)


def fred(db, web, series):
    # FRED stalls on made-up browser names, so this sends Python's own.
    body = web.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}", agent=None,
                   only_if_changed=True)
    if body is None:
        return 0
    table = csv.DictReader(io.StringIO(body.decode("utf-8-sig")))
    rows = [(line["observation_date"], float(line[series])) for line in table
            if line[series] not in ("", ".")]
    if not rows:
        raise ValueError("FRED sent no numbers")
    return save_series(db, series, rows)
