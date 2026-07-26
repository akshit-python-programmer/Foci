import datetime

import foci_store as store

MON = datetime.date(2026, 7, 13)


def d(offset):
    return MON + datetime.timedelta(days=offset)


def iso(day):
    return day.strftime("%Y-%m-%d")


def gym(rule="daily", **extra):
    ev = {"title": "Gym", "hour": 7, "minute": 0, "duration": 60, "color": [1, 2, 3],
          "icon": 0, "done": True, "repeat": rule, "series_id": "s1"}
    ev.update(extra)
    return ev


def test_repeat_cycle():
    assert store.next_repeat(None) == "daily"
    assert store.next_repeat("daily") == "weekdays"
    assert store.next_repeat("weekdays") == "weekly"
    assert store.next_repeat("weekly") is None
    assert store.next_repeat("bogus") == "daily"


def test_repeat_rules():
    assert store.repeat_matches("daily", MON, d(1))
    assert not store.repeat_matches("daily", MON, MON)  # the original itself
    assert not store.repeat_matches("daily", MON, d(-1))  # never before it starts
    assert store.repeat_matches("weekdays", MON, d(4))  # Friday
    assert not store.repeat_matches("weekdays", MON, d(5))  # Saturday
    assert store.repeat_matches("weekly", MON, d(7))
    assert not store.repeat_matches("weekly", MON, d(3))
    assert not store.repeat_matches(None, MON, d(1))


def test_expand_creates_undone_virtual_copy():
    all_events = {iso(MON): [gym()]}
    (copy,) = store.expand_recurring(all_events, d(2))
    assert copy["title"] == "Gym"
    assert copy["done"] is False
    assert copy["_virtual"] and copy["_origin"] == iso(MON) and copy["_repeat"] == "daily"
    assert "repeat" not in copy
    # The original is untouched.
    assert all_events[iso(MON)][0]["done"] is True


def test_expand_respects_skips_and_exceptions():
    all_events = {iso(MON): [gym(skip_dates=[iso(d(1))])]}
    assert store.expand_recurring(all_events, d(1)) == []
    all_events[iso(d(2))] = [{"title": "Gym (late)", "hour": 9, "series_id": "s1"}]
    assert store.expand_recurring(all_events, d(2)) == []
    assert len(store.expand_recurring(all_events, d(3))) == 1


def test_expand_ignores_bad_dates_and_plain_events():
    all_events = {"not-a-date": [gym()], iso(MON): [{"title": "once", "hour": 9}]}
    assert store.expand_recurring(all_events, d(1)) == []


def test_sanitize_keeps_valid_recurrence_and_drops_junk():
    ev = store.sanitize_event(gym(skip_dates=["2026-07-14", 5, "2026-07-14"]))
    assert ev["repeat"] == "daily" and ev["series_id"] == "s1"
    assert ev["skip_dates"] == ["2026-07-14"]
    assert "repeat" not in store.sanitize_event(gym(rule="hourly"))
    assert "repeat" not in store.sanitize_event({"title": "x", "repeat": "daily"})  # no series id
    assert "_virtual" not in store.sanitize_event({"title": "x", "_virtual": True})


def _load(all_events, day):
    stored = [dict(e) for e in all_events.get(iso(day), [])]
    generated = store.expand_recurring(all_events, day)
    return stored + [dict(g) for g in generated], generated


def test_untouched_copies_are_not_stored():
    all_events = {iso(MON): [gym()]}
    shown, generated = _load(all_events, d(1))
    assert store.collapse_virtual_events(shown, generated, all_events, iso(d(1))) == []


def test_changed_copy_becomes_exception():
    all_events = {iso(MON): [gym()]}
    shown, generated = _load(all_events, d(1))
    shown[0]["done"] = True
    (saved,) = store.collapse_virtual_events(shown, generated, all_events, iso(d(1)))
    assert saved["done"] is True and saved["series_id"] == "s1"
    assert not any(k.startswith("_") for k in saved)
    assert "repeat" not in saved


def test_deleted_copy_is_skipped_on_the_original():
    all_events = {iso(MON): [gym()]}
    shown, generated = _load(all_events, d(1))
    shown.clear()
    assert store.collapse_virtual_events(shown, generated, all_events, iso(d(1))) == []
    assert all_events[iso(MON)][0]["skip_dates"] == [iso(d(1))]
    assert store.expand_recurring(all_events, d(1)) == []


def test_plain_events_pass_through():
    all_events = {iso(MON): [gym()]}
    shown, generated = _load(all_events, d(1))
    shown.append({"title": "Lunch", "hour": 12})
    out = store.collapse_virtual_events(shown, generated, all_events, iso(d(1)))
    assert out == [{"title": "Lunch", "hour": 12}]


def test_find_series_origin():
    all_events = {iso(MON): [gym()], iso(d(1)): [{"title": "x", "series_id": "s1"}]}
    assert store.find_series_origin(all_events, "s1") == iso(MON)
    assert store.find_series_origin(all_events, "nope") is None
