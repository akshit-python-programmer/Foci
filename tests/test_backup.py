import csv
import datetime
import json

import pytest

import foci_store as store

EVENTS = {
    "2026-08-20": [
        {"title": "Write", "hour": 14, "minute": 30, "duration": 90, "done": True},
        {"title": "Gym", "hour": 7, "minute": 0, "duration": 60, "repeat": "daily", "series_id": "s1"},
    ]
}
TODOS = [{"type": "todo", "title": "Call mum", "done": False}]
NOW = datetime.datetime(2026, 8, 23, 19, 0, 0)


def test_backup_round_trip():
    backup = store.build_backup(EVENTS, TODOS, {"theme": "Matcha Latte"}, 42, {"2026-08-20"}, now=NOW)
    restored = store.parse_backup(json.loads(json.dumps(backup)))
    assert backup["exported_at"] == "2026-08-23T19:00:00"
    assert [e["title"] for e in restored["events"]["2026-08-20"]] == ["Write", "Gym"]
    assert restored["events"]["2026-08-20"][1]["repeat"] == "daily"
    assert restored["todos"] == TODOS
    assert restored["settings"] == {"theme": "Matcha Latte"}
    assert restored["coins"] == 42
    assert restored["active_days"] == ["2026-08-20"]


@pytest.mark.parametrize("data", [None, [], {"events": {}}, {"format": "other"}])
def test_rejects_files_that_are_not_backups(data):
    with pytest.raises(ValueError, match="not a Foci backup"):
        store.parse_backup(data)


def test_rejects_newer_and_versionless_backups():
    with pytest.raises(ValueError, match="newer version"):
        store.parse_backup({"format": store.BACKUP_FORMAT, "version": store.BACKUP_VERSION + 1})
    with pytest.raises(ValueError, match="damaged"):
        store.parse_backup({"format": store.BACKUP_FORMAT})


def test_damaged_sections_fall_back_to_empty():
    out = store.parse_backup({
        "format": store.BACKUP_FORMAT, "version": 1,
        "events": "x", "todos": {"a": 1}, "settings": [1],
        "player": {"coins": -5, "active_days": ["2026-01-01", "nope", 3]},
    })
    assert out == {"events": {}, "todos": [], "settings": {}, "coins": 0, "active_days": ["2026-01-01"]}


def test_csv_rows_are_sorted_and_readable(tmp_path):
    rows = store.events_csv_rows(EVENTS)
    assert rows[0] == store.CSV_HEADER
    assert rows[1] == ["2026-08-20", "07:00", "08:00", "Gym", 60, "no", "daily"]
    assert rows[2] == ["2026-08-20", "14:30", "16:00", "Write", 90, "yes", ""]

    path = tmp_path / "events.csv"
    store.write_events_csv(path, EVENTS)
    with open(path, encoding="utf-8-sig", newline="") as f:
        assert list(csv.reader(f))[2][3] == "Write"


def test_backup_filename():
    assert store.backup_filename(datetime.date(2026, 8, 23)) == "foci-backup-2026-08-23.json"
