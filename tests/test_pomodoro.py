import foci_store as store
from foci_store import PomodoroCycle

W, S, L = PomodoroCycle.WORK, PomodoroCycle.SHORT_BREAK, PomodoroCycle.LONG_BREAK


def test_starts_with_work():
    p = PomodoroCycle(work=25)
    assert p.phase == W and p.remaining == 25 * 60 and p.label == "Focus"
    assert p.round_number == 1


def test_tick_counts_down_without_finishing():
    p = PomodoroCycle(work=25)
    assert p.tick(60) == []
    assert p.remaining == 24 * 60


def test_full_cycle_with_long_break_every_fourth_session():
    p = PomodoroCycle(work=25, short_break=5, long_break=15, rounds=4)
    phases = []
    for _ in range(8):
        phases += p.tick(p.remaining)
    assert phases == [W, S, W, S, W, S, W, L]
    assert p.phase == W and p.completed_work == 4


def test_large_tick_crosses_several_phases():
    p = PomodoroCycle(work=1, short_break=1)
    assert p.tick(150) == [W, S]
    assert p.phase == W and p.remaining == 30


def test_negative_tick_is_ignored():
    p = PomodoroCycle(work=1)
    assert p.tick(-10) == [] and p.remaining == 60


def test_skip_and_round_number():
    p = PomodoroCycle(rounds=4)
    assert p.skip() == W
    assert p.phase == S and p.round_number == 1  # break after the first session
    p.skip()
    assert p.phase == W and p.round_number == 2


def test_from_settings_and_settings_clamping():
    p = PomodoroCycle.from_settings({"pomodoro_work": 50, "pomodoro_short_break": 10})
    assert p.minutes == {W: 50, S: 10, L: 15}
    defaults = dict(store.POMODORO_DEFAULTS, theme="a", start_hour=5, end_hour=23, sounds_on=True,
                    hour_height=40, confetti_on=True, font_path=None)
    out = store.sanitize_settings({"pomodoro_work": 500, "pomodoro_short_break": "x"}, defaults, {"a"})
    assert out["pomodoro_work"] == 90
    assert out["pomodoro_short_break"] == 5
    assert out["pomodoro_long_break"] == 15
