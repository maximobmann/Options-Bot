"""Keeps the bot's data up to date around the clock. It only collects: no training and no trading.

    py -3.13 -m optionsbot.collector run | stop | status
"""
import ctypes
import logging
import logging.handlers
import msvcrt
import sys
import time
import tomllib
from dataclasses import dataclass
from functools import partial
from typing import Callable

from . import news, news_scorer, prices
from .store import DATA, connect
from .web import Web

MINUTE, HOUR = 60, 3600
PRICES, OPTIONS, ECONOMY, HEADLINES = "Market prices", "Fear and options", "Economy", "Headlines"
MOOD, TOPICS, READER = "News mood", "News topics", "AI reader"
STOP = DATA / "stop"
log = logging.getLogger("collector")


@dataclass
class Job:
    group: str
    name: str
    every: int  # seconds
    work: Callable  # work(db, web) returns how many new rows it saved


def load_settings():
    with open(DATA.parent / "settings.toml", "rb") as file:
        return tomllib.load(file)


def make_jobs(settings):
    feed, reader = settings["news"], settings["reader"]
    free = lambda: not STOP.exists() and pc_is_free(reader["idle_minutes"])
    return [
        *(Job(HEADLINES, name, feed["check_every_minutes"] * MINUTE, partial(news.headlines, source=name, url=url))
          for name, url in feed["feeds"].items()),
        *(Job(PRICES, s, 6 * HOUR, partial(prices.yahoo, symbol=s)) for s in settings["prices"]["symbols"]),
        *(Job(OPTIONS, s, 6 * HOUR, partial(prices.cboe, symbol=s)) for s in settings["options"]["symbols"]),
        *(Job(ECONOMY, s, 12 * HOUR, partial(prices.fred, series=s)) for s in settings["economy"]),
        Job(MOOD, "news mood", 12 * HOUR, news.mood),
        *(Job(TOPICS, f"news {measure}: {topic}", 24 * HOUR, partial(news.topic, topic=topic, measure=measure))
          for topic in feed["topics"] for measure in news.MEASURES),
        Job(READER, reader["model"], 15 * MINUTE,
            partial(news_scorer.read_new, model=reader["model"], keep_going=free)),
    ]


def is_due(db, job):
    last = db.execute("SELECT last_try, fails FROM jobs WHERE name = ?", (job.name,)).fetchone()
    if last is None:
        return True
    wait = min(job.every, 15 * MINUTE * 2 ** (min(last["fails"], 10) - 1)) if last["fails"] else job.every
    return time.time() >= last["last_try"] + wait


def run_job(db, job):
    """Do one job and note how it went. A source that fails never stops the others."""
    last = db.execute("SELECT * FROM jobs WHERE name = ?", (job.name,)).fetchone()
    web = Web(last["etag"], last["modified"]) if last else Web()
    try:
        with db:  # the data and the note that it arrived are saved together, or not at all
            new = job.work(db, web)
            db.execute("INSERT OR REPLACE INTO jobs VALUES (?, ?, ?, 0, NULL, ?, ?)",
                       (job.name, time.time(), time.time(), web.etag, web.modified))
    except Exception as error:
        problem = f"{type(error).__name__}: {error}"[:300]
        log.warning("%s: %s", job.name, problem)
        with db:
            db.execute(
                """INSERT INTO jobs VALUES (?, ?, NULL, 1, ?, NULL, NULL) ON CONFLICT (name) DO UPDATE
                   SET last_try = excluded.last_try, fails = fails + 1, problem = excluded.problem""",
                (job.name, time.time(), problem))
        return False
    if new:
        log.info("%s: %d new", job.name, new)
    return True


def pc_is_free(idle_minutes):
    """True when nobody has used the PC for a while and no full-screen game or video is open."""

    class LastInput(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("tick", ctypes.c_uint)]

    last, screen = LastInput(ctypes.sizeof(LastInput)), ctypes.c_int()
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last))
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(screen))
    idle = ((ctypes.windll.kernel32.GetTickCount() - last.tick) & 0xFFFFFFFF) / 1000
    return idle >= idle_minutes * MINUTE and screen.value not in (2, 3, 4)  # 2-4: something is full screen


def take_lock():
    """Held for as long as the collector runs, so two can't run at once. None if it's taken."""
    DATA.mkdir(exist_ok=True)
    file = open(DATA / "collector.lock", "w")
    try:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        return file
    except OSError:
        file.close()
        return None


def is_running():
    lock = take_lock()
    if lock:
        lock.close()
    return lock is None


def run():
    for _ in range(6):  # status.bat borrows the lock for an instant, so don't give up on the first try
        lock = take_lock()
        if lock:
            break
        time.sleep(0.5)
    else:
        return print("The collector is already running.")
    STOP.unlink(missing_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[
        logging.handlers.RotatingFileHandler(DATA / "collector.log", maxBytes=1_000_000, backupCount=2,
                                             encoding="utf-8")])
    settings = load_settings()
    db, jobs, topics_after = connect(), make_jobs(settings), 0
    log.info("started with %d sources", len(jobs) - 1)
    while not STOP.exists():
        try:
            for job in jobs:
                if STOP.exists():
                    break
                if (not is_due(db, job)
                        or job.group == TOPICS and time.time() < topics_after
                        or job.group == READER and not pc_is_free(settings["reader"]["idle_minutes"])):
                    continue
                ok = run_job(db, job)
                if job.group == TOPICS:  # GDELT asks for few, spaced-out requests
                    topics_after = time.time() + (1 if ok else 10) * MINUTE
        except Exception:
            log.exception("unexpected problem, carrying on")
            time.sleep(MINUTE)
        time.sleep(5)
    log.info("stopped")
    lock.close()
    STOP.unlink(missing_ok=True)


def stop():
    if not is_running():
        return print("The collector isn't running.")
    STOP.touch()
    print("Stopping. It finishes what it's doing first, which can take a minute or two.")
    for _ in range(180):
        time.sleep(1)
        if not is_running():
            return print("Stopped. Everything collected so far is saved.")
    print("It's still finishing something. It will stop by itself when that's done.")


def status():
    settings, db = load_settings(), connect()
    jobs = make_jobs(settings)
    print("The collector is", "RUNNING." if is_running() else "NOT running. Double-click collect.bat to start it.")
    print()
    for group, table, key in [(PRICES, "prices", "symbol"), (OPTIONS, "prices", "symbol"), (ECONOMY, "series", "name"),
                              (MOOD, "series", "name"), (TOPICS, "series", "name")]:
        names = [job.name for job in jobs if job.group == group]
        have, rows, first, last = db.execute(
            f"""SELECT COUNT(DISTINCT {key}), COUNT(*), MIN(date), MAX(date) FROM {table}
                WHERE {key} IN ({','.join('?' * len(names))})""", names).fetchone()
        print(f"{group:17} {have} of {len(names)} sources, {rows:,} daily numbers"
              + (f", {first} to {last}" if rows else ""))
    total, recent = db.execute(
        """SELECT COUNT(*), COUNT(CASE WHEN first_seen >= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-1 day')
           THEN 1 END) FROM headlines""").fetchone()
    read = db.execute("SELECT COUNT(DISTINCT headline_id) FROM scores").fetchone()[0]
    print(f"{HEADLINES:17} {total:,} saved, {recent:,} of them in the last day")
    print(f"{READER:17} {read:,} headlines read, {total - read:,} waiting "
          f"(it reads once you've been away {settings['reader']['idle_minutes']} minutes)")

    latest = db.execute(
        """SELECT title, direction, impact FROM headlines JOIN scores ON headline_id = id
           WHERE impact > 0 ORDER BY scored_at DESC, id DESC LIMIT 5""").fetchall()
    if latest:
        print("\nLatest news it thinks could move the market:")
        feeling = {-2: "very bad", -1: "bad", 0: "unclear", 1: "good", 2: "very good"}
        size = {1: "small", 2: "medium", 3: "big"}
        for row in latest:
            print(f"  {feeling[row['direction']]:>9}, {size[row['impact']]:6}  {row['title'][:90]}")

    names = {job.name for job in jobs}
    failing = [row for row in db.execute("SELECT name, problem FROM jobs WHERE fails > 0 ORDER BY name")
               if row["name"] in names]
    print("\nProblems: none" if not failing else "\nNot answering right now (it keeps retrying):")
    for row in failing:
        print(f"  {row['name']}: {row['problem'][:100]}")


if __name__ == "__main__":
    command = {"run": run, "stop": stop, "status": status}.get(" ".join(sys.argv[1:]))
    if command is None:
        sys.exit(__doc__)
    if sys.stdout:  # there is none when it runs without a window
        sys.stdout.reconfigure(errors="replace")
    command()
