"""Reading the log for the Logs page."""

from app.infra.log_reader import (
    copy_text, level_of, only_warnings, read_entries, show_text,
)

LINE = "2026-12-06 10:00:0{n},123 {level:<8} app.x: {text}"


def write(folder, name, lines):
    (folder / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_entries_are_read_oldest_first_across_backups(tmp_path):
    write(tmp_path, "app.log.1", [LINE.format(n=1, level="INFO", text="old")])
    write(tmp_path, "app.log", [LINE.format(n=2, level="INFO", text="new")])
    entries = read_entries(tmp_path)
    assert [e.split("app.x: ")[1] for e in entries] == ["old", "new"]
    assert show_text(entries).splitlines()[0].endswith("new")     # newest on top
    assert copy_text(entries).splitlines()[0].endswith("old")     # copy: oldest first


def test_a_traceback_stays_with_its_entry(tmp_path):
    write(tmp_path, "app.log", [
        LINE.format(n=1, level="ERROR", text="boom"),
        "Traceback (most recent call last):", "  File x", "ValueError: no",
        LINE.format(n=2, level="INFO", text="after")])
    entries = read_entries(tmp_path)
    assert len(entries) == 2 and entries[0].count("\n") == 3
    shown = show_text(entries).splitlines()
    assert shown[0].endswith("after") and shown[2] == "Traceback (most recent call last):"


def test_filter_and_limit(tmp_path):
    write(tmp_path, "app.log", [LINE.format(n=i, level=lv, text=f"m{i}") for i, lv in
                                enumerate(["INFO", "WARNING", "DEBUG", "ERROR"])])
    entries = read_entries(tmp_path)
    assert [level_of(e) for e in only_warnings(entries)] == ["WARNING", "ERROR"]
    assert len(read_entries(tmp_path, max_entries=2)) == 2


def test_no_log_file_and_secrets(tmp_path):
    assert read_entries(tmp_path) == []
    write(tmp_path, "app.log", [LINE.format(
        n=1, level="INFO", text="https://www.youtube.com/watch?v=abc&si=SECRET")])
    assert "SECRET" not in read_entries(tmp_path)[0]
