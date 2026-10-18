"""Persistence and data-validation helpers for Foci.

Everything in this module is plain Python with no pygame dependency, so it can
be imported and unit-tested without opening a window.  ``main.py`` wraps these
functions with the app's live defaults (theme list, day hours, font paths).
"""

import csv
import datetime
import json
import os
import sys
import uuid

APP_NAME = "Foci"
DATE_FORMAT = "%Y-%m-%d"

DEFAULT_EVENT_COLOR = [181, 234, 215]
MIN_EVENT_MINUTES = 15
MAX_EVENT_MINUTES = 24 * 60

POMODORO_DEFAULTS = {"pomodoro_work": 25, "pomodoro_short_break": 5, "pomodoro_long_break": 15}
POMODORO_LIMITS = {"pomodoro_work": (5, 90), "pomodoro_short_break": (1, 30), "pomodoro_long_break": (5, 60)}


# --- Paths -----------------------------------------------------------------

def app_root():
    """Directory that holds the bundled read-only resources (fonts, icons, music).

    In a PyInstaller build this is the temporary extraction folder; when running
    from source it is the folder containing this file (not the current working
    directory, so ``python path/to/main.py`` works from anywhere).
    """
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        return bundle_dir
    return os.path.dirname(os.path.abspath(__file__))


def is_frozen():
    return bool(getattr(sys, "frozen", False) or getattr(sys, "_MEIPASS", None))


def platform_data_dir(app_name=APP_NAME, platform=None, environ=None):
    """Per-user writable directory for app data on the current OS."""
    platform = platform or sys.platform
    environ = os.environ if environ is None else environ
    home = os.path.expanduser("~")

    if platform.startswith("win"):
        base = environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
    elif platform == "darwin":
        base = os.path.join(home, "Library", "Application Support")
    else:
        base = environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    return os.path.join(base, app_name)


def user_data_dir(environ=None):
    """Where user files (events, todos, settings, coins, OAuth token) live.

    Resolution order:
      1. ``FOCI_DATA_DIR`` environment variable, if set.
      2. The platform data directory when running as a packaged executable
         (the PyInstaller temp folder is deleted on exit, so data must not be
         written there).
      3. ``assets/`` next to the source when running from a checkout, which is
         where Foci has always kept its JSON files.
    """
    environ = os.environ if environ is None else environ
    override = environ.get("FOCI_DATA_DIR")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    if is_frozen():
        return platform_data_dir(environ=environ)
    return os.path.join(app_root(), "assets")


# --- JSON I/O ----------------------------------------------------------------

def write_json_file(path, data, *, indent=2, ensure_ascii=True):
    """Atomically write ``data`` as JSON (write to a temp file, then rename)."""
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=indent, ensure_ascii=ensure_ascii)
    os.replace(temp_path, path)


def read_json_file(path, default=None):
    """Read JSON from ``path``; return ``default`` if missing or unreadable."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:  # JSONDecodeError and UnicodeDecodeError are ValueErrors
        print(f"Warning: could not read {os.path.basename(path)} ({e}). Using defaults.")
        return default


# --- Small helpers -----------------------------------------------------------

def safe_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _clamp(val, lo, hi):
    return max(lo, min(val, hi))


# --- Settings ----------------------------------------------------------------

def sanitize_settings(loaded_settings, defaults, theme_names, resolve_font=None):
    """Merge ``loaded_settings`` over ``defaults`` and coerce every field to a valid value."""
    sanitized = dict(defaults)
    if isinstance(loaded_settings, dict):
        sanitized.update(loaded_settings)

    theme = sanitized.get("theme")
    if theme not in theme_names:
        theme = defaults["theme"]

    start_hour = _clamp(safe_int(sanitized.get("start_hour"), defaults["start_hour"]), 0, 12)
    end_hour = _clamp(safe_int(sanitized.get("end_hour"), defaults["end_hour"]), 13, 23)
    if end_hour <= start_hour:
        start_hour, end_hour = defaults["start_hour"], defaults["end_hour"]

    hour_height = _clamp(safe_int(sanitized.get("hour_height"), defaults["hour_height"]), 30, 80)
    font_path = sanitized.get("font_path")
    if resolve_font is not None:
        font_path = resolve_font(font_path)

    pomodoro = {
        key: _clamp(safe_int(sanitized.get(key), defaults.get(key, fallback)), *POMODORO_LIMITS[key])
        for key, fallback in POMODORO_DEFAULTS.items()
    }

    return {
        **pomodoro,
        "theme": theme,
        "start_hour": start_hour,
        "end_hour": end_hour,
        "sounds_on": bool(sanitized.get("sounds_on", defaults["sounds_on"])),
        "hour_height": hour_height,
        "confetti_on": bool(sanitized.get("confetti_on", defaults["confetti_on"])),
        "font_path": font_path,
    }


# --- Events ------------------------------------------------------------------

def sanitize_event(raw_event, default_hour=5):
    """Return a cleaned copy of a calendar event dict, or ``None`` if it is unusable."""
    if not isinstance(raw_event, dict):
        return None

    event = dict(raw_event)
    event["title"] = str(event.get("title") or "Untitled")
    event["hour"] = _clamp(safe_int(event.get("hour", default_hour), default_hour), 0, 23)
    event["minute"] = _clamp(safe_int(event.get("minute", 0), 0), 0, 59)
    event["duration"] = _clamp(
        safe_int(event.get("duration", 60), 60), MIN_EVENT_MINUTES, MAX_EVENT_MINUTES
    )
    event["done"] = bool(event.get("done", False))

    color = event.get("color")
    if not (
        isinstance(color, (list, tuple))
        and len(color) == 3
        and all(isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 255 for c in color)
    ):
        color = DEFAULT_EVENT_COLOR
    event["color"] = list(color)

    event["icon"] = max(0, safe_int(event.get("icon", 0), 0))

    google_id = event.get("google_id")
    if google_id is not None and not isinstance(google_id, str):
        event.pop("google_id", None)

    if event.get("repeat") not in REPEAT_OPTIONS:
        event.pop("repeat", None)
    if not isinstance(event.get("series_id"), str) or not event.get("series_id"):
        event.pop("series_id", None)
        event.pop("repeat", None)  # a repeating event needs a series id
    skips = event.get("skip_dates")
    if isinstance(skips, list):
        event["skip_dates"] = sorted({d for d in skips if isinstance(d, str)})
    else:
        event.pop("skip_dates", None)
    # Runtime-only markers must never survive a load.
    for key in [k for k in event if k.startswith("_")]:
        del event[key]

    return event


def sanitize_events_by_date(raw_events, default_hour=5):
    """Clean the ``{"YYYY-MM-DD": [event, ...]}`` mapping stored in events.json."""
    if not isinstance(raw_events, dict):
        return {}
    cleaned = {}
    for date_key, date_events in raw_events.items():
        if not isinstance(date_key, str):
            continue
        day = []
        if isinstance(date_events, list):
            for raw_event in date_events:
                event = sanitize_event(raw_event, default_hour)
                if event is not None:
                    day.append(event)
        cleaned[date_key] = day
    return cleaned


# --- Recurring events --------------------------------------------------------
# A repeating event is stored once, on the day it starts, with a ``repeat`` rule
# and a ``series_id``.  Other days get *virtual* copies at load time.  A copy
# that the user changes is saved as a normal event carrying the same
# ``series_id`` (an exception for that day); a copy the user deletes adds the
# day to the original's ``skip_dates``.

REPEAT_OPTIONS = ("daily", "weekdays", "weekly")
REPEAT_CYCLE = (None,) + REPEAT_OPTIONS
REPEAT_LABELS = {"daily": "Every day", "weekdays": "Weekdays", "weekly": "Weekly"}


def parse_date(value):
    """``"YYYY-MM-DD"`` -> ``datetime.date``, or ``None`` if it isn't one."""
    try:
        return datetime.datetime.strptime(value, DATE_FORMAT).date()
    except (TypeError, ValueError):
        return None


def new_series_id():
    return uuid.uuid4().hex[:12]


def next_repeat(rule):
    """The rule after ``rule`` in the R-key cycle: off -> daily -> weekdays -> weekly -> off."""
    index = REPEAT_CYCLE.index(rule) if rule in REPEAT_CYCLE else 0
    return REPEAT_CYCLE[(index + 1) % len(REPEAT_CYCLE)]


def repeat_matches(rule, origin, day):
    """True if an event starting on ``origin`` with ``rule`` repeats on ``day``."""
    if rule not in REPEAT_OPTIONS or day <= origin:
        return False
    if rule == "daily":
        return True
    if rule == "weekdays":
        return day.weekday() < 5
    return day.weekday() == origin.weekday()  # weekly


def expand_recurring(all_events, day):
    """Virtual copies of repeating events that fall on ``day``.

    Each copy is marked ``_virtual`` and remembers the date of its original in
    ``_origin``.  Days that already hold an exception for a series, or that
    are listed in the original's ``skip_dates``, get no copy.
    """
    day_key = day.strftime(DATE_FORMAT)
    taken = {ev.get("series_id") for ev in all_events.get(day_key, []) if ev.get("series_id")}
    copies = []
    for origin_key in sorted(all_events):
        origin = parse_date(origin_key)
        if origin is None:
            continue
        for ev in all_events[origin_key]:
            series_id = ev.get("series_id")
            if not series_id or series_id in taken:
                continue
            if day_key in ev.get("skip_dates", ()):
                continue
            if not repeat_matches(ev.get("repeat"), origin, day):
                continue
            copy = {
                k: v for k, v in ev.items()
                if k not in ("repeat", "skip_dates", "done", "google_id", "todo_id")
            }
            copy["color"] = list(ev.get("color", DEFAULT_EVENT_COLOR))
            copy["done"] = False
            copy["_virtual"] = True
            copy["_origin"] = origin_key
            copy["_repeat"] = ev["repeat"]
            copies.append(copy)
    return copies


_COMPARED_FIELDS = ("title", "hour", "minute", "duration", "done", "color", "icon")


def _same_event(a, b):
    return all(a.get(k) == b.get(k) for k in _COMPARED_FIELDS)


def collapse_virtual_events(day_events, generated, all_events, day_key):
    """Turn a day's on-screen list back into what should be stored for that day.

    ``generated`` is what :func:`expand_recurring` produced when the day was
    loaded.  Virtual copies the user left alone are dropped (they will be
    generated again), changed ones become exceptions, and copies that were
    deleted add ``day_key`` to their original's ``skip_dates`` in
    ``all_events``.
    """
    originals = {gen["series_id"]: gen for gen in generated}
    kept, present = [], set()
    for ev in day_events:
        if not ev.get("_virtual"):
            kept.append(ev)
            continue
        series_id = ev.get("series_id")
        present.add(series_id)
        template = originals.get(series_id)
        if template is not None and _same_event(ev, template):
            continue
        kept.append({k: v for k, v in ev.items() if not k.startswith("_")})

    for series_id, gen in originals.items():
        if series_id not in present:
            skip_day(all_events, gen["_origin"], series_id, day_key)
    return kept


def skip_day(all_events, origin_key, series_id, day_key):
    """Stop a series from appearing on ``day_key``."""
    for ev in all_events.get(origin_key, []):
        if ev.get("series_id") == series_id and ev.get("repeat"):
            skips = set(ev.get("skip_dates", []))
            skips.add(day_key)
            ev["skip_dates"] = sorted(skips)
            return True
    return False


def find_series_origin(all_events, series_id):
    """Date key of the stored original of ``series_id``, or ``None``."""
    for date_key, day in all_events.items():
        for ev in day:
            if ev.get("series_id") == series_id and ev.get("repeat"):
                return date_key
    return None


# --- Streaks -----------------------------------------------------------------
# A day counts towards the streak if the user checked off an event or a to-do,
# or finished a focus session.  Event completions are read from events.json;
# to-dos and focus sessions are logged in player_data.json as "active_days".

ACTIVE_DAYS_LIMIT = 800  # a little over two years of history


def record_active_day(active_days, day=None):
    """Return ``active_days`` (ISO strings) with ``day`` added, sorted and trimmed."""
    day = day or datetime.date.today()
    days = {d for d in active_days if parse_date(d)}
    days.add(day.strftime(DATE_FORMAT))
    return sorted(days)[-ACTIVE_DAYS_LIMIT:]


def active_dates(all_events, active_days=(), today=None):
    """Set of ``datetime.date`` on which something was completed, up to ``today``."""
    today = today or datetime.date.today()
    dates = {parse_date(d) for d in active_days}
    for date_key, day in all_events.items():
        if any(ev.get("done") and not ev.get("_virtual") for ev in day):
            dates.add(parse_date(date_key))
    return {d for d in dates if d is not None and d <= today}


def compute_streak(dates, today=None):
    """``(current, best)`` streak lengths in days.

    The current streak is still alive if the last active day was yesterday:
    today isn't over yet, so not having done anything *today* doesn't break it.
    """
    today = today or datetime.date.today()
    dates = {d for d in dates if d <= today}
    one_day = datetime.timedelta(days=1)

    current = 0
    cursor = today if today in dates else today - one_day
    while cursor in dates:
        current += 1
        cursor -= one_day

    best = run = 0
    previous = None
    for d in sorted(dates):
        run = run + 1 if previous is not None and d - previous == one_day else 1
        best = max(best, run)
        previous = d
    return current, best


# --- Pomodoro ----------------------------------------------------------------

class PomodoroCycle:
    """Work / break phases: work, short break, ... and a long break every ``rounds`` sessions.

    Pure state machine: call :meth:`tick` with elapsed seconds and it returns
    the phases that finished, so the UI can play a sound or log the session.
    """

    WORK, SHORT_BREAK, LONG_BREAK = "work", "short_break", "long_break"
    LABELS = {WORK: "Focus", SHORT_BREAK: "Short break", LONG_BREAK: "Long break"}

    def __init__(self, work=25, short_break=5, long_break=15, rounds=4):
        self.minutes = {self.WORK: work, self.SHORT_BREAK: short_break, self.LONG_BREAK: long_break}
        self.rounds = max(1, rounds)
        self.completed_work = 0
        self.phase = self.WORK
        self.remaining = self.total

    @classmethod
    def from_settings(cls, settings):
        return cls(
            work=settings.get("pomodoro_work", POMODORO_DEFAULTS["pomodoro_work"]),
            short_break=settings.get("pomodoro_short_break", POMODORO_DEFAULTS["pomodoro_short_break"]),
            long_break=settings.get("pomodoro_long_break", POMODORO_DEFAULTS["pomodoro_long_break"]),
        )

    @property
    def total(self):
        return self.minutes[self.phase] * 60

    @property
    def label(self):
        return self.LABELS[self.phase]

    @property
    def round_number(self):
        """1-based number of the work session in the current set (for "2 / 4")."""
        return self.completed_work % self.rounds + (1 if self.phase == self.WORK else 0) or self.rounds

    def _advance(self):
        if self.phase == self.WORK:
            self.completed_work += 1
            self.phase = self.LONG_BREAK if self.completed_work % self.rounds == 0 else self.SHORT_BREAK
        else:
            self.phase = self.WORK
        self.remaining = self.total

    def tick(self, seconds):
        """Advance the clock; return the list of phases that ended (usually empty)."""
        finished = []
        seconds = max(0.0, seconds)
        while seconds >= self.remaining:
            seconds -= self.remaining
            finished.append(self.phase)
            self._advance()
        self.remaining -= seconds
        return finished

    def skip(self):
        """End the current phase now (counts a skipped work session as done)."""
        ended = self.phase
        self._advance()
        return ended


# --- Backup: export / import --------------------------------------------------

BACKUP_FORMAT = "foci-backup"
BACKUP_VERSION = 1
CSV_HEADER = ["date", "start", "end", "title", "duration_min", "done", "repeat"]


def build_backup(all_events, todos, settings, coins, active_days=(), now=None):
    """Everything a user would miss after reinstalling, as one JSON-ready dict."""
    now = now or datetime.datetime.now()
    return {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "exported_at": now.isoformat(timespec="seconds"),
        "events": {k: [dict(e) for e in v] for k, v in all_events.items()},
        "todos": todos,
        "settings": dict(settings),
        "player": {"coins": max(0, safe_int(coins, 0)), "active_days": sorted(active_days)},
    }


def parse_backup(data, default_hour=5):
    """Validate a loaded backup and return its cleaned contents.

    Raises ``ValueError`` with a user-facing message if ``data`` is not a Foci
    backup or comes from a newer version of the app.
    """
    if not isinstance(data, dict) or data.get("format") != BACKUP_FORMAT:
        raise ValueError("This file is not a Foci backup.")
    version = safe_int(data.get("version"), 0)
    if version < 1:
        raise ValueError("This Foci backup is damaged (missing version).")
    if version > BACKUP_VERSION:
        raise ValueError("This backup was made by a newer version of Foci.")

    player = data.get("player") if isinstance(data.get("player"), dict) else {}
    days = player.get("active_days")
    return {
        "events": sanitize_events_by_date(data.get("events"), default_hour),
        "todos": sanitize_todos(data.get("todos")),
        "settings": data.get("settings") if isinstance(data.get("settings"), dict) else {},
        "coins": max(0, safe_int(player.get("coins"), 0)),
        "active_days": sorted({d for d in days if parse_date(d)}) if isinstance(days, list) else [],
    }


def _hhmm(total_minutes):
    total_minutes = max(0, min(total_minutes, 24 * 60))
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def events_csv_rows(all_events):
    """Header plus one row per stored event, sorted by date and start time."""
    rows = [CSV_HEADER]
    for date_key in sorted(all_events):
        day = sorted(all_events[date_key], key=lambda e: (e.get("hour", 0), e.get("minute", 0)))
        for ev in day:
            start = ev.get("hour", 0) * 60 + ev.get("minute", 0)
            duration = ev.get("duration", 60)
            rows.append([
                date_key,
                _hhmm(start),
                _hhmm(start + duration),
                ev.get("title", ""),
                duration,
                "yes" if ev.get("done") else "no",
                ev.get("repeat", ""),
            ])
    return rows


def write_events_csv(path, all_events):
    """Write events as a spreadsheet-friendly CSV (UTF-8 with BOM for Excel)."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(events_csv_rows(all_events))


def backup_filename(today=None):
    today = today or datetime.date.today()
    return f"foci-backup-{today.strftime(DATE_FORMAT)}.json"


# --- To-dos ------------------------------------------------------------------

def sanitize_todos(items):
    """Clean the nested to-do tree (todos and folders with ``children``)."""
    if not isinstance(items, list):
        return []

    cleaned = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "folder":
            cleaned.append({
                "type": "folder",
                "name": str(item.get("name") or "Untitled Folder"),
                "is_open": bool(item.get("is_open", False)),
                "children": sanitize_todos(item.get("children", [])),
            })
        else:
            todo_item = {
                "type": "todo",
                "title": str(item.get("title") or "Untitled To-do"),
                "done": bool(item.get("done", False)),
            }
            if isinstance(item.get("tag"), str):
                todo_item["tag"] = item["tag"]
            if isinstance(item.get("date"), str):
                todo_item["date"] = item["date"]
            cleaned.append(todo_item)
    return cleaned


def schedule_todo(todo, when, today=None):
    """Apply a context-menu choice ("today", "tomorrow" or "someday") to a to-do in place."""
    today = today or datetime.date.today()
    if when == "today":
        todo["date"] = today.strftime(DATE_FORMAT)
        todo["tag"] = "today"
    elif when == "tomorrow":
        todo["date"] = (today + datetime.timedelta(days=1)).strftime(DATE_FORMAT)
        todo["tag"] = "tmr"
    elif when == "someday":
        todo.pop("date", None)
        todo.pop("tag", None)
    else:
        raise ValueError(f"unknown schedule option: {when!r}")
    return todo


def roll_todo_tags(items, today=None):
    """Advance relative date tags so they stay truthful as days pass.

    * a "tmr" to-do whose date has arrived becomes "today"
    * a "today"/"tmr" to-do whose date is in the past becomes "on <Weekday>"

    Folders are walked recursively, so to-dos filed inside folders roll over too.
    """
    today = today or datetime.date.today()
    for item in items:
        if item.get("type") == "folder":
            roll_todo_tags(item.get("children", []), today)
            continue

        tag = item.get("tag")
        if tag not in ("today", "tmr") or "date" not in item:
            continue
        try:
            todo_date = datetime.datetime.strptime(item["date"], DATE_FORMAT).date()
        except (TypeError, ValueError):
            continue  # malformed date: leave the item alone

        if todo_date < today:
            item["tag"] = f"on {todo_date.strftime('%a')}"
        elif tag == "tmr" and todo_date == today:
            item["tag"] = "today"
    return items


def has_completed_todos(items):
    """True if any to-do in the tree (folders included) is checked off."""
    for item in items:
        if item.get("type") == "folder":
            if has_completed_todos(item.get("children", [])):
                return True
        elif item.get("done"):
            return True
    return False


def remove_completed_todos(items):
    """Return a copy of the tree without checked-off to-dos; folders are kept."""
    kept = []
    for item in items:
        if item.get("type") == "folder":
            folder = dict(item)
            folder["children"] = remove_completed_todos(item.get("children", []))
            kept.append(folder)
        elif not item.get("done"):
            kept.append(item)
    return kept


def todo_tag_label(item, today=None):
    """Short label shown on a to-do's date pill, or ``None`` if it has no tag.

    Returns ``(label, is_overdue)``.
    """
    tag = item.get("tag")
    if not isinstance(tag, str) or not tag:
        return None
    today = today or datetime.date.today()
    overdue = False
    date_str = item.get("date")
    if isinstance(date_str, str):
        try:
            overdue = (
                datetime.datetime.strptime(date_str, DATE_FORMAT).date() < today
                and not item.get("done")
            )
        except ValueError:
            pass
    labels = {"today": "Today", "tmr": "Tomorrow"}
    return labels.get(tag, tag), overdue


# --- Keyboard navigation of the to-do tree ----------------------------------
# A "path" is a tuple of child indexes, e.g. (2,) is the third top-level item
# and (2, 0) is the first child of that folder.

def visible_todo_paths(items, prefix=()):
    """Paths of every row currently shown in the list, in display order.

    Children are included only when their folder is open, so arrow-key
    navigation matches what the user sees.
    """
    paths = []
    for i, item in enumerate(items):
        path = prefix + (i,)
        paths.append(path)
        if item.get("type") == "folder" and item.get("is_open"):
            paths.extend(visible_todo_paths(item.get("children", []), path))
    return paths


def get_todo_at(items, path):
    """Return the item at ``path`` or ``None`` if the path no longer exists."""
    if not path:
        return None
    current = None
    siblings = items
    for index in path:
        if not isinstance(siblings, list) or not 0 <= index < len(siblings):
            return None
        current = siblings[index]
        siblings = current.get("children") if current.get("type") == "folder" else None
    return current


def remove_todo_at(items, path):
    """Remove and return the item at ``path`` (``None`` if it doesn't exist)."""
    if get_todo_at(items, path) is None:
        return None
    parent = items if len(path) == 1 else get_todo_at(items, path[:-1])["children"]
    return parent.pop(path[-1])


def move_selection(items, current, delta):
    """Move the keyboard selection ``delta`` rows up (-) or down (+).

    With no (or a stale) selection, Down starts at the first row and Up at the
    last. The selection stops at the ends instead of wrapping.
    """
    paths = visible_todo_paths(items)
    if not paths:
        return None
    if current not in paths:
        return paths[0] if delta > 0 else paths[-1]
    index = max(0, min(len(paths) - 1, paths.index(current) + delta))
    return paths[index]


def clamp_selection(items, current):
    """Keep a selection valid after the list changes (e.g. a delete)."""
    if current is None:
        return None
    paths = visible_todo_paths(items)
    if not paths:
        return None
    if current in paths:
        return current
    # Fall back to the nearest row at or before where the old one was.
    earlier = [p for p in paths if p < current]
    return earlier[-1] if earlier else paths[0]
