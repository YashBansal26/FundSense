from datetime import date, datetime

from fundsense.ingest.freshness import IST, AutoRefresher, expected_nav_date, is_stale


def at(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=IST)


def test_expected_nav_date_before_and_after_publication():
    # Tuesday 8 Dec 2026, morning: Monday's NAVs are the latest published
    assert expected_nav_date(at(2026, 12, 8, 10, 50)) == date(2026, 12, 7)
    # Tuesday night after 11 PM: Tuesday's NAVs are out
    assert expected_nav_date(at(2026, 12, 8, 23, 30)) == date(2026, 12, 8)


def test_expected_nav_date_skips_weekends():
    # Monday morning and the whole weekend expect Friday's NAVs
    assert expected_nav_date(at(2026, 12, 7, 9)) == date(2026, 12, 4)
    assert expected_nav_date(at(2026, 12, 6, 23, 50)) == date(2026, 12, 4)
    assert expected_nav_date(at(2026, 12, 5, 12)) == date(2026, 12, 4)


def test_is_stale():
    now = at(2026, 12, 8, 10, 50)
    assert is_stale(date(2026, 12, 4), now)      # the bug report: Friday's data on Tuesday morning
    assert not is_stale(date(2026, 12, 7), now)
    assert is_stale(None, now)


def test_check_does_nothing_when_disabled(monkeypatch):
    monkeypatch.setenv("AUTO_REFRESH", "0")
    r = AutoRefresher()
    r._nav_as_of = lambda: date(2020, 1, 1)
    assert r.check(at(2026, 12, 8, 10).astimezone()) is False


def test_check_starts_one_refresh_when_behind(monkeypatch):
    import threading
    monkeypatch.setenv("AUTO_REFRESH", "1")
    started, release = threading.Event(), threading.Event()
    r = AutoRefresher()
    r._nav_as_of = lambda: date(2026, 12, 4)

    def fake_run():
        started.set()
        release.wait(5)
        r.running = False
        r._lock.release()

    r._run = fake_run
    now = at(2026, 12, 8, 10, 50)
    assert r.check(now) is True
    assert started.wait(5)
    assert r.check(now) is False          # single flight: already running
    release.set()
    for _ in range(50):
        if not r.running:
            break
        threading.Event().wait(0.05)
    assert r.check(now) is False          # retry gap not reached yet
