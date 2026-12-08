"""Daily incremental refresh: schemes -> NAVs -> Nifty TRI -> (TER when due) -> metrics.

Safe to run any number of times. Every loader upserts, and the NAV and TRI loaders restart from
their latest stored date minus a 7-day overlap, so a run after days of downtime catches up on
everything it missed. Scheme documents are not re-downloaded here.

    python -m fundsense.ingest.daily              # what the scheduled GitHub Actions job runs
    python -m fundsense.ingest.daily --force-ter  # also reload expense ratios now
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import date, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fundsense.db import connect, log_ingestion

ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = ROOT / "logs"
LOCK = LOG_DIR / "daily_refresh.lock"
STALE_LOCK_S = 2 * 3600
log = logging.getLogger("fundsense.daily")


def setup_logging() -> None:
    LOG_DIR.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RotatingFileHandler(LOG_DIR / "daily_refresh.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers[:] = [fh, sh]
    logging.getLogger("httpx").setLevel(logging.WARNING)


def acquire_lock() -> bool:
    """Stops two runs on the same machine from overlapping."""
    LOG_DIR.mkdir(exist_ok=True)
    if LOCK.exists() and time.time() - LOCK.stat().st_mtime > STALE_LOCK_S:
        LOCK.unlink(missing_ok=True)
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    return True


def wait_for_db(timeout_s: int = 300) -> None:
    """A free-tier database may be waking up; keep trying for a while."""
    deadline = time.time() + timeout_s
    while True:
        try:
            with connect() as conn:
                conn.execute("SELECT 1")
            return
        except Exception as e:
            if time.time() > deadline:
                raise RuntimeError(f"database not reachable after {timeout_s}s: {e}") from e
            log.info("waiting for the database (%s)", str(e).splitlines()[0][:120])
            time.sleep(15)


def snapshot() -> dict:
    with connect() as conn:
        return conn.execute(
            """SELECT (SELECT max(nav_date) FROM nav_history) AS nav,
                      (SELECT min(d) FROM (SELECT max(value_date) AS d FROM benchmark_history
                                           GROUP BY index_name) x) AS tri,
                      (SELECT max(month) FROM ter_history) AS ter,
                      (SELECT max(as_of) FROM fund_metrics) AS metrics,
                      (SELECT max(as_of) FROM portfolio_holdings) AS holdings"""
        ).fetchone()


def ter_due(snap: dict, force: bool) -> bool:
    today = date.today()
    # monthly data: reload when the current month is missing, plus a weekly re-check for revisions
    return force or snap["ter"] is None or snap["ter"] < today.replace(day=1) or today.weekday() == 6


def holdings_due(snap: dict, today: date | None = None) -> bool:
    """AMC portfolio files land within 10 days of month end: look for last month's from the 8th until loaded."""
    today = today or date.today()
    last_month_end = today.replace(day=1) - timedelta(days=1)
    have = snap.get("holdings")
    return have is None or (have < last_month_end and today.day >= 8)


def step(name: str, fn, failures: list[str]) -> None:
    t0 = time.perf_counter()
    try:
        out = fn()
        log.info("%s done in %.1fs (%s rows)", name, time.perf_counter() - t0, out)
    except Exception as e:
        failures.append(name)
        log.exception("%s failed: %s", name, e)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force-ter", action="store_true")
    a = ap.parse_args()
    setup_logging()
    return run_refresh(a.force_ter)


def run_refresh(force_ter: bool = False) -> int:
    """One incremental refresh. 0 = ok, 1 = a step failed. Used by the CLI and the API's auto-refresh."""
    if not acquire_lock():
        log.info("another refresh is already running; exiting")
        return 0
    try:
        from fundsense.ingest import amfi_nav_history, amfi_schemes, amfi_ter, nifty
        from fundsense.metrics.service import refresh_fund_metrics

        wait_for_db()
        from fundsense.migrate import migrate
        migrate()
        before = snapshot()
        log.info("start: NAV to %s, TRI to %s, TER month %s", before["nav"], before["tri"], before["ter"])
        failures: list[str] = []

        step("schemes", lambda: len(amfi_schemes.run()), failures)

        def navs() -> int:
            try:
                return amfi_nav_history.run("amfi")
            except Exception as e:
                log.warning("AMFI NAV history failed (%s); using the mfapi.in mirror", e)
                return amfi_nav_history.run("mfapi")

        step("nav_history", navs, failures)
        step("nifty_tri", nifty.run, failures)
        if ter_due(before, force_ter):
            step("ter", lambda: amfi_ter.run(years=1), failures)
        step("metrics", refresh_fund_metrics, failures)
        if holdings_due(before):
            from fundsense.ingest import portfolios
            # AMC websites are often slow or change paths; a miss here is logged but doesn't fail the run
            step("portfolio_holdings", lambda: portfolios.run(), [])

        after = snapshot()
        summary = (f"NAV {before['nav']} -> {after['nav']}, TRI {before['tri']} -> {after['tri']}, "
                   f"metrics as of {after['metrics']}" + (f"; failed: {', '.join(failures)}" if failures else ""))
        log.info("finished: %s", summary)
        with connect() as conn:
            log_ingestion(conn, "daily_refresh", "error" if failures else "ok", None, None, summary)
            conn.commit()
        return 1 if failures else 0
    finally:
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
