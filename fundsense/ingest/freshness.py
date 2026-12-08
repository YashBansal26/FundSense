"""Keeps the data fresh without anyone running a refresh.

AMFI publishes each business day's NAVs by about 11 PM IST. ``expected_nav_date`` says which NAV date
should be in the database at a given moment; ``AutoRefresher`` checks the database against it when the
API starts and then every few hours, and when the data is behind it runs the incremental daily refresh
(``fundsense.ingest.daily.run_refresh``) in a background thread. Only one refresh runs at a time
(a thread lock here, plus the file lock in daily.py against a scheduled run on the same machine), and
requests are never blocked.

Settings (environment):
    AUTO_REFRESH=0                 turn it off (tests and read-only deployments)
    AUTO_REFRESH_CHECK_HOURS=3     how often to re-check while the process is up
    AUTO_REFRESH_RETRY_MINUTES=90  minimum gap between attempts that found nothing new
"""
from __future__ import annotations

import logging
import os
import threading
from datetime import date, datetime, timedelta, timezone

log = logging.getLogger("fundsense.freshness")
IST = timezone(timedelta(hours=5, minutes=30))
PUBLISH_HOUR_IST = 23  # AMFI's daily NAV file is complete by about 11 PM IST


def previous_weekday(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def expected_nav_date(now: datetime | None = None) -> date:
    """Latest NAV date AMFI should have published by ``now`` (weekends skipped; exchange holidays are not
    known here, so on a holiday this is one day ahead and the refresh simply finds nothing new)."""
    now = (now or datetime.now(timezone.utc)).astimezone(IST)
    today = now.date()
    if now.hour >= PUBLISH_HOUR_IST and today.weekday() < 5:
        return today
    return previous_weekday(today)


def is_stale(nav_as_of: date | None, now: datetime | None = None) -> bool:
    return nav_as_of is None or nav_as_of < expected_nav_date(now)


def _enabled() -> bool:
    return os.environ.get("AUTO_REFRESH", "1").strip().lower() not in ("0", "false", "no", "off")


class AutoRefresher:
    def __init__(self):
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.running = False
        self.last_attempt: datetime | None = None
        self.last_result: str | None = None
        self.check_hours = float(os.environ.get("AUTO_REFRESH_CHECK_HOURS", "3"))
        self.retry_minutes = float(os.environ.get("AUTO_REFRESH_RETRY_MINUTES", "90"))

    def status(self) -> dict:
        return {"auto_refresh": _enabled(), "refreshing": self.running,
                "last_attempt": self.last_attempt.isoformat() if self.last_attempt else None,
                "last_result": self.last_result}

    def _nav_as_of(self) -> date | None:
        from fundsense.db import connect
        with connect() as conn:
            return conn.execute("SELECT max(nav_date) AS d FROM nav_history").fetchone()["d"]

    def check(self, now: datetime | None = None) -> bool:
        """Starts a background refresh if the data is behind. Returns True if one was started."""
        if not _enabled() or self.running:
            return False
        now = now or datetime.now(timezone.utc)
        if self.last_attempt and now - self.last_attempt < timedelta(minutes=self.retry_minutes):
            return False
        try:
            nav = self._nav_as_of()
        except Exception as e:
            log.warning("freshness check skipped: %s", e)
            return False
        if not is_stale(nav, now):
            return False
        if not self._lock.acquire(blocking=False):
            return False
        self.running, self.last_attempt = True, now
        log.info("data is behind (NAV %s, expected %s): refreshing in the background", nav, expected_nav_date(now))
        threading.Thread(target=self._run, name="fundsense-refresh", daemon=True).start()
        return True

    def _run(self) -> None:
        try:
            from fundsense.ingest.daily import run_refresh
            code = run_refresh()
            self.last_result = "ok" if code == 0 else "a step failed (see ingestion_log)"
        except Exception as e:  # never let the refresh take the API down
            self.last_result = f"error: {e}"[:300]
            log.exception("background refresh failed")
        finally:
            self.running = False
            self._lock.release()

    def start(self) -> None:
        """Checks now, then every ``check_hours`` until the process exits."""
        if not _enabled():
            return

        def loop():
            while True:
                self.check()
                if self._stop.wait(self.check_hours * 3600):
                    return

        threading.Thread(target=loop, name="fundsense-freshness", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()


refresher = AutoRefresher()
