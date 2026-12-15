"""Offline checks with made-up data. Run: py -3.13 -m unittest discover tests"""
import io
import json
import sys
import time
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from optionsbot import collector, news, news_scorer, prices, store  # noqa: E402

UTC = timezone.utc


class FakeWeb:
    """Hands out prepared replies in order and remembers what was asked for."""

    def __init__(self, *replies):
        self.replies, self.asked, self.etag, self.modified = list(replies), [], "tag", None

    def get(self, url, **_):
        self.asked.append(url)
        return self.replies.pop(0)

    def forget(self):
        self.etag = None


def yahoo_reply(days):
    """days: {date: (close, adj_close)}"""
    stamps = [int(datetime.fromisoformat(d + "T14:30:00+00:00").timestamp()) for d in days]
    close = [c for c, _ in days.values()]
    return json.dumps({"chart": {"result": [{
        "meta": {"dataGranularity": "1d"}, "timestamp": stamps,
        "indicators": {"quote": [{"open": close, "high": close, "low": close, "close": close,
                                  "volume": [1] * len(days)}],
                       "adjclose": [{"adjclose": [a for _, a in days.values()]}]}}]}}).encode()


class Clock(unittest.TestCase):
    def test_new_york_time_in_winter_and_summer(self):
        self.assertEqual(prices.eastern(datetime(2026, 12, 15, 4, 0, tzinfo=UTC)).isoformat()[:16], "2026-12-14T23:00")
        self.assertEqual(prices.eastern(datetime(2026, 7, 1, 4, 0, tzinfo=UTC)).isoformat()[:16], "2026-07-01T00:00")

    def test_clock_change_days(self):
        self.assertEqual(prices.eastern(datetime(2026, 3, 8, 6, 59, tzinfo=UTC)).hour, 1)
        self.assertEqual(prices.eastern(datetime(2026, 3, 8, 7, 0, tzinfo=UTC)).hour, 3)
        self.assertEqual(prices.eastern(datetime(2026, 11, 1, 5, 59, tzinfo=UTC)).hour, 1)
        self.assertEqual(prices.eastern(datetime(2026, 11, 1, 6, 0, tzinfo=UTC)).hour, 1)

    def test_today_only_counts_after_the_close(self):
        self.assertEqual(prices.last_finished_day(datetime(2026, 12, 14, 21, 59, tzinfo=UTC)), "2026-12-13")
        self.assertEqual(prices.last_finished_day(datetime(2026, 12, 14, 22, 0, tzinfo=UTC)), "2026-12-14")


class Prices(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        self.addCleanup(self.db.close)

    def closes(self, symbol):
        return dict(self.db.execute("SELECT date, close FROM prices WHERE symbol = ? ORDER BY date", (symbol,)).fetchall())

    def test_yahoo_skips_empty_days_and_unfinished_ones(self):
        today = prices.eastern().date().isoformat()
        with mock.patch.object(prices, "last_finished_day", return_value="2026-01-07"):
            new = prices.yahoo(self.db, FakeWeb(yahoo_reply(
                {"2026-01-05": (10, 9), "2026-01-06": (None, None), "2026-01-07": (11, 10), today: (12, 11)})), "SPY")
        self.assertEqual(new, 2)
        self.assertEqual(self.closes("SPY"), {"2026-01-05": 10, "2026-01-07": 11})

    def test_yahoo_asks_only_for_recent_days_once_it_has_history(self):
        prices.yahoo(self.db, FakeWeb(yahoo_reply({"2026-01-05": (10, 9)})), "SPY")
        web = FakeWeb(yahoo_reply({"2026-01-05": (10, 9), "2026-01-06": (11, 10)}))
        self.assertEqual(prices.yahoo(self.db, web, "SPY"), 1)
        self.assertEqual(len(web.asked), 1)

    def test_yahoo_reloads_everything_after_a_split(self):
        prices.yahoo(self.db, FakeWeb(yahoo_reply({"2020-01-06": (100, 100), "2026-01-05": (200, 200)})), "SPY")
        web = FakeWeb(yahoo_reply({"2026-01-05": (100, 100), "2026-01-06": (101, 101)}),
                      yahoo_reply({"2020-01-06": (50, 50), "2026-01-05": (100, 100), "2026-01-06": (101, 101)}))
        prices.yahoo(self.db, web, "SPY")
        self.assertEqual(self.closes("SPY"), {"2020-01-06": 50, "2026-01-05": 100, "2026-01-06": 101})

    def test_cboe_both_layouts(self):
        prices.cboe(self.db, FakeWeb(b"DATE,OPEN,HIGH,LOW,CLOSE\n01/02/1990,17,18,16,17.24\n"), "VIX")
        prices.cboe(self.db, FakeWeb(b"DATE,SKEW\n01/02/1990,126.09\n01/03/1990,\n"), "SKEW")
        self.assertEqual(self.closes("VIX"), {"1990-01-02": 17.24})
        self.assertEqual(self.closes("SKEW"), {"1990-01-02": 126.09})
        self.assertEqual(tuple(self.db.execute("SELECT open, high, low FROM prices WHERE symbol = 'VIX'").fetchone()), (17, 18, 16))

    def test_cboe_fetches_again_when_today_was_left_out(self):
        web = FakeWeb(b"DATE,VVIX\n12/11/2026,90\n12/14/2026,105\n")
        with mock.patch.object(prices, "last_finished_day", return_value="2026-12-13"):
            prices.cboe(self.db, web, "VVIX")
        self.assertEqual(self.closes("VVIX"), {"2026-12-11": 90})
        self.assertIsNone(web.etag)

    def test_cboe_skips_weekend_days(self):
        prices.cboe(self.db, FakeWeb(b"DATE,SPX\n12/04/2026,7297.07\n12/06/2026,7297.07\n12/07/2026,7222.54\n"), "SPX")
        self.assertEqual(list(self.closes("SPX")), ["2026-12-04", "2026-12-07"])

    def test_cboe_unchanged_file_and_changed_layout(self):
        self.assertEqual(prices.cboe(self.db, FakeWeb(None), "VIX"), 0)
        with self.assertRaises(ValueError):
            prices.cboe(self.db, FakeWeb(b"<html>sorry</html>"), "VIX")

    def test_fred_skips_holidays_and_keeps_the_first_value(self):
        prices.fred(self.db, FakeWeb(b"observation_date,DGS10\n2026-01-01,\n2026-01-02,4.1\n"), "DGS10")
        prices.fred(self.db, FakeWeb(b"observation_date,DGS10\n2026-01-01,.\n2026-01-02,4.2\n"), "DGS10")
        rows = self.db.execute("SELECT date, value, first_value FROM series").fetchall()
        self.assertEqual([tuple(r) for r in rows], [("2026-01-02", 4.2, 4.1)])


class News(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        self.addCleanup(self.db.close)

    FEED = """<?xml version="1.0"?><rss><channel><title>Site name</title>
        <item><title><![CDATA[Stocks &amp; bonds fall]]></title><link>https://x.com/a?mod=rss</link>
          <description>&lt;p&gt;A bad  day&lt;/p&gt;</description><pubDate>Tue, 15 Dec 2026 03:15 GMT</pubDate></item>
        <item><title>No date</title><link>https://x.com/b</link></item>
        <item><title>No link</title></item>
        </channel></rss>"""

    def test_feed_is_cleaned_up(self):
        with mock.patch.object(news, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 12, 15, 4, 0, tzinfo=UTC)
            items = news.parse_feed(self.FEED)
        self.assertEqual(items, [("https://x.com/a", "Stocks & bonds fall", "A bad day", "2026-12-15T03:15:00Z"),
                                 ("https://x.com/b", "No date", "", None)])

    def test_time_zones_and_impossible_dates(self):
        self.assertEqual(news._when("Mon, 14 Dec 2020 18:48:22 -0500"), "2020-12-14T23:48:22Z")
        self.assertEqual(news._when("2020-01-22T17:00:50Z"), "2020-01-22T17:00:50Z")
        self.assertIsNone(news._when("soon"))
        self.assertIsNone(news._when((datetime.now(UTC) + timedelta(days=2)).isoformat()))

    def test_same_story_is_saved_once(self):
        self.assertEqual(news.headlines(self.db, FakeWeb(self.FEED), "One", "u"), 2)
        self.assertEqual(news.headlines(self.db, FakeWeb(self.FEED.replace("mod=rss", "mod=other")), "Two", "u"), 0)
        self.assertEqual(news.headlines(self.db, FakeWeb(None), "One", "u"), 0)

    def test_only_tracking_tags_are_dropped_from_addresses(self):
        self.assertEqual(news._address("https://x.com/go?g=1&mod=rss#top"), "https://x.com/go?g=1")
        self.assertNotEqual(news._address("https://x.com/go?g=1&mod=rss"), news._address("https://x.com/go?g=2&mod=rss"))
        for tags in ["utm_source=a&utm_medium=b&feed_item_type=news", "at_medium=RSS&at_campaign=rss", ".tsrc=rss"]:
            self.assertEqual(news._address("https://x.com/story?" + tags), "https://x.com/story")

    def test_mood_file(self):
        sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                 '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
                 '<row r="2"><c r="A2"><v>29221</v></c><c r="B2"><v>-0.0378</v></c></row></sheetData></worksheet>')
        book = io.BytesIO()
        with zipfile.ZipFile(book, "w") as z:
            z.writestr("xl/worksheets/sheet2.xml", sheet)
        news.mood(self.db, FakeWeb(book.getvalue()))
        self.assertEqual(tuple(self.db.execute("SELECT date, value FROM series").fetchone()), ("1980-01-01", -0.0378))

    def test_topic_leaves_out_today_and_rejects_error_pages(self):
        start = datetime.now(UTC).date() - timedelta(days=1200)
        table = "Date,Series,Value\n" + "".join(f"{start + timedelta(days=i)},Volume,0.5\n" for i in range(1201))
        self.assertEqual(news.topic(self.db, FakeWeb(table.encode()), "war", "volume"), 1200)
        with self.assertRaises(ValueError):
            news.topic(self.db, FakeWeb(b"Please limit requests"), "war", "volume")

    def test_topic_asks_only_for_recent_days_once_it_has_history(self):
        today = datetime.now(UTC).date()
        days = lambda n: "Date,Series,Value\n" + "".join(f"{today - timedelta(days=i)},Tone,-1.5\n" for i in range(n, 0, -1))
        first, later = FakeWeb(days(1200).encode()), FakeWeb(days(60).encode())
        news.topic(self.db, first, "war", "tone")
        news.topic(self.db, later, "war", "tone")
        self.assertIn("startdatetime=20170101000000", first.asked[0])
        self.assertIn(f"startdatetime={today - timedelta(days=61):%Y%m%d}000000", later.asked[0])


class Reader(unittest.TestCase):
    def setUp(self):
        self.db, self.unloaded = store.connect(":memory:"), 0
        self.addCleanup(self.db.close)
        for i in range(3):
            self.db.execute("INSERT INTO headlines VALUES (?, ?, 'x', ?, '', NULL, 'now')", (i, f"u{i}", f"story {i}"))

    def read(self, answer, keep_going=lambda: True):
        def ollama(path, body=None):
            if path == "/api/tags":
                return {"models": [{"name": "m", "digest": "abc"}]}
            if path == "/api/ps":
                return {"models": []}
            if path == "/api/generate":
                self.unloaded += 1
                return {}
            return {"message": {"content": answer(body["messages"][1]["content"].count("\n") + 1)}}
        with mock.patch.object(news_scorer, "_ollama", ollama):
            return news_scorer.read_new(self.db, None, "m", keep_going)

    def scores(self):
        return [tuple(r) for r in self.db.execute("SELECT headline_id, direction, impact FROM scores ORDER BY headline_id")]

    def test_scores_go_to_the_right_headlines(self):
        shuffled = json.dumps({"ratings": [{"n": 3, "direction": -2, "impact": 3}, {"n": 1, "direction": 1, "impact": 1},
                                           {"n": 2, "direction": 0, "impact": 0}]})
        self.assertEqual(self.read(lambda n: shuffled), 3)
        self.assertEqual(self.scores(), [(0, -2, 3), (1, 0, 0), (2, 1, 1)])  # newest first, so number 3 is id 0
        self.assertEqual(self.unloaded, 1)
        self.assertEqual(self.read(lambda n: self.fail("nothing left to read")), 0)

    def test_bad_batch_is_retried_one_at_a_time(self):
        one = json.dumps({"ratings": [{"n": 1, "direction": 1, "impact": 2}]})
        self.read(lambda n: one)  # too few answers for a batch of 3, right for a single headline
        self.assertEqual(self.scores(), [(0, 1, 2), (1, 1, 2), (2, 1, 2)])

    def test_nonsense_is_never_saved_as_a_score(self):
        for answer in ["not json", '{"ratings": [{"n": 1, "direction": 9, "impact": 2}]}']:
            self.db.execute("DELETE FROM scores")
            self.read(lambda n: answer)
            self.assertEqual(self.scores(), [(0, None, None), (1, None, None), (2, None, None)])

    def test_stops_when_someone_comes_back(self):
        self.assertEqual(self.read(lambda n: self.fail("should not ask"), keep_going=lambda: False), 0)


class Jobs(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_failure_saves_nothing_and_backs_off(self):
        def half_done(db, web):
            store.save_series(db, "x", [("2026-01-01", 1.0)])
            raise OSError("cable unplugged")
        job = collector.Job("g", "x", 6 * collector.HOUR, half_done)
        self.assertTrue(collector.is_due(self.db, job))
        with self.assertLogs("collector"):
            self.assertFalse(collector.run_job(self.db, job))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM series").fetchone()[0], 0)
        self.assertFalse(collector.is_due(self.db, job))
        with mock.patch.object(collector.time, "time", return_value=time.time() + 16 * 60):
            self.assertTrue(collector.is_due(self.db, job))

    def test_success_waits_the_full_time_and_clears_the_problem(self):
        job = collector.Job("g", "x", 6 * collector.HOUR, lambda db, web: 0)
        self.db.execute("INSERT INTO jobs VALUES ('x', 0, NULL, 3, 'old problem', NULL, NULL)")
        self.assertTrue(collector.run_job(self.db, job))
        self.assertEqual(tuple(self.db.execute("SELECT fails, problem FROM jobs").fetchone()), (0, None))
        with mock.patch.object(collector.time, "time", return_value=time.time() + 5 * 3600):
            self.assertFalse(collector.is_due(self.db, job))

    def test_settings_file_makes_uniquely_named_jobs(self):
        names = [job.name for job in collector.make_jobs(collector.load_settings())]
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
