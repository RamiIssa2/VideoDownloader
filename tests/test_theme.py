import pytest

from app.infra.settings import Settings


def test_theme_and_text_size_defaults_and_bad_values(tmp_path):
    s = Settings(tmp_path / "s.json")
    assert (s.theme, s.text_size) == ("dark", "normal")
    s.theme, s.text_size = "system", "large"
    assert (s.theme, s.text_size) == ("system", "large")
    s.theme, s.text_size = "pink", "huge"
    assert (s.theme, s.text_size) == ("dark", "normal")


def test_reset_puts_theme_back(tmp_path):
    s = Settings(tmp_path / "s.json")
    s.theme = "light"
    s.reset()
    assert s.theme == "dark"


def test_both_palettes_have_the_same_colours():
    pytest.importorskip("PySide6")
    from app.ui.theme import DARK, LIGHT, SIZES
    assert set(DARK) == set(LIGHT)
    assert set(SIZES) == {"small", "normal", "large"}


def test_new_settings_defaults(tmp_path):
    s = Settings(tmp_path / "s.json")
    assert (s.speed_limit, s.notify, s.detailed_logs, s.after_queue) == (
        0, False, False, "nothing")
    s.speed_limit, s.notify, s.detailed_logs, s.after_queue = 500, True, True, "close"
    assert (s.speed_limit, s.notify, s.detailed_logs) == (500, True, True)
    s.speed_limit = 250            # an old value goes to the nearest step
    assert s.speed_limit == 300
    s.speed_limit = 9999
    assert s.speed_limit == 2000
    s.speed_limit = 0
    assert s.speed_limit == 0
    s.reset()
    assert (s.speed_limit, s.notify, s.detailed_logs, s.after_queue) == (
        0, False, False, "nothing")


def test_parallel_downloads_setting(tmp_path):
    s = Settings(tmp_path / "s.json")
    assert s.parallel_downloads == 1
    s.parallel_downloads = 3
    assert s.parallel_downloads == 3
    s.parallel_downloads = 9
    assert s.parallel_downloads == 3
    s.parallel_downloads = 0
    assert s.parallel_downloads == 1
    s.parallel_downloads = 2
    s.reset()
    assert s.parallel_downloads == 1
