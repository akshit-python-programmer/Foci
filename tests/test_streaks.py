import datetime

import foci_store as store

TODAY = datetime.date(2026, 9, 20)


def ago(n):
    return TODAY - datetime.timedelta(days=n)


def iso(d):
    return d.strftime("%Y-%m-%d")


def test_no_activity():
    assert store.compute_streak(set(), TODAY) == (0, 0)


def test_streak_including_today():
    assert store.compute_streak({ago(0), ago(1), ago(2), ago(5)}, TODAY) == (3, 3)


def test_streak_survives_until_today_is_over():
    assert store.compute_streak({ago(1), ago(2)}, TODAY) == (2, 2)


def test_gap_breaks_current_streak_but_best_remains():
    dates = {ago(2), ago(10), ago(11), ago(12), ago(13)}
    assert store.compute_streak(dates, TODAY) == (0, 4)


def test_future_days_are_ignored():
    assert store.compute_streak({ago(0), ago(-1), ago(-2)}, TODAY) == (1, 1)


def test_active_dates_merges_events_and_log():
    all_events = {
        iso(ago(1)): [{"title": "a", "done": True}],
        iso(ago(2)): [{"title": "b", "done": False}],
        iso(ago(-1)): [{"title": "future", "done": True}],
        "garbage": [{"done": True}],
    }
    dates = store.active_dates(all_events, [iso(ago(3)), "nope"], TODAY)
    assert dates == {ago(1), ago(3)}


def test_record_active_day_dedupes_sorts_and_trims():
    days = store.record_active_day(["2026-09-19", "junk"], TODAY)
    assert days == ["2026-09-19", "2026-09-20"]
    assert store.record_active_day(days, TODAY) == days
    many = [iso(ago(n)) for n in range(1, store.ACTIVE_DAYS_LIMIT + 50)]
    trimmed = store.record_active_day(many, TODAY)
    assert len(trimmed) == store.ACTIVE_DAYS_LIMIT and trimmed[-1] == iso(TODAY)
