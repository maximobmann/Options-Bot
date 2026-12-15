"""News: live headlines, plus ready-made history of how the news sounded in past years."""
import csv
import html
import io
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from .store import save_series, utc_now

MOOD_FILE = "https://www.frbsf.org/wp-content/uploads/news_sentiment_data.xlsx"
MEASURES = {"volume": "timelinevol", "tone": "timelinetone"}
TRACKING = re.compile(r"utm_|at_|(mod|\.tsrc|feed_item_type)$")


def headlines(db, web, source, url):
    """Save a feed's new headlines. The first version of each one is kept, even if the site rewrites it."""
    body = web.get(url, only_if_changed=True)
    if body is None:
        return 0
    items = parse_feed(body)
    if not items:
        raise ValueError("no headlines in this feed")
    count = lambda: db.execute("SELECT COUNT(*) FROM headlines").fetchone()[0]
    before, now = count(), utc_now()
    db.executemany(
        "INSERT OR IGNORE INTO headlines (source, url, title, summary, published, first_seen) VALUES (?, ?, ?, ?, ?, ?)",
        [(source, *item, now) for item in items])
    return count() - before


def parse_feed(body):
    """[(url, title, summary, published)] from an RSS file."""
    found = []
    for item in ET.fromstring(body).iter():
        if _tag(item) != "item":
            continue
        fields = {_tag(child): child.text or "" for child in reversed(item)}
        url = (fields.get("link") or fields.get("guid") or "").strip()
        title = _clean(fields.get("title", ""))
        if url and title:
            found.append((_address(url), title[:500], _clean(fields.get("description", ""))[:1000],
                          _when(fields.get("pubDate") or fields.get("date"))))
    return found


def _address(url):
    """The story's address without tracking tags, which make copies of one story look different.

    Only known tags go: some sites put the story's own number there.
    """
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return url
    keep = [(name, value) for name, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
            if not TRACKING.match(name)]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(keep), fragment=""))


def _tag(element):
    return element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""


def _clean(text):
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(text)).split())


def _when(text):
    """The publishing time in UTC, or None if it's missing, unreadable or in the future."""
    try:
        when = parsedate_to_datetime(text.strip())
    except (AttributeError, ValueError):
        try:
            when = datetime.fromisoformat(text.strip())
        except (AttributeError, ValueError):
            return None
    when = when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when.astimezone(timezone.utc)
    if when > datetime.now(timezone.utc) + timedelta(hours=1):
        return None
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def mood(db, web):
    """The San Francisco Fed's daily score of how positive US economic news sounds, since 1980."""
    body = web.get(MOOD_FILE, only_if_changed=True)
    if body is None:
        return 0
    rows = [(day, float(value)) for day, value in _mood_rows(body)]
    if not rows:
        raise ValueError("the Fed's news file has no numbers")
    return save_series(db, "news mood", rows)


def _mood_rows(body):
    """Read the two columns of the Excel file's data sheet, which is XML inside a zip."""
    with zipfile.ZipFile(io.BytesIO(body)) as book:
        sheet = ET.fromstring(book.read("xl/worksheets/sheet2.xml"))
    for row in sheet.iter():
        if _tag(row) != "row":
            continue
        cells = {re.sub(r"\d", "", cell.get("r")): next((v.text for v in cell if _tag(v) == "v"), None)
                 for cell in row if cell.get("t") != "s"}  # "s" marks text, such as the header
        if cells.get("A") and cells.get("B"):
            yield (date(1899, 12, 30) + timedelta(days=int(float(cells["A"])))).isoformat(), cells["B"]


def topic(db, web, topic, measure):
    """How much of the world's news covers a topic each day, or how positive it sounds. From GDELT."""
    name = f"news {measure}: {topic}"
    phrase = f'"{topic}"' if " " in topic else topic
    today = datetime.now(timezone.utc)
    newest = db.execute("SELECT MAX(date) FROM series WHERE name = ?", (name,)).fetchone()[0]
    start = date.fromisoformat(newest) - timedelta(days=60) if newest else date(2017, 1, 1)
    body = web.get("https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode({
        "query": f"{phrase} sourcelang:english", "mode": MEASURES[measure], "format": "csv",
        "startdatetime": start.strftime("%Y%m%d000000"), "enddatetime": today.strftime("%Y%m%d%H%M%S")}))
    text = body.decode("utf-8-sig", "replace")
    if not text.startswith("Date,"):
        raise ValueError(f"GDELT said: {text.strip()[:100]}")
    rows = [(line["Date"][:10], float(line["Value"])) for line in csv.DictReader(io.StringIO(text))
            if line["Date"][:10] < today.date().isoformat()]  # today isn't over yet
    if len(rows) < (30 if newest else 1000):
        raise ValueError(f"GDELT sent only {len(rows)} days")
    return save_series(db, name, rows)
