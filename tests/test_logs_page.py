"""Reading the log for the Logs page."""

from app.infra.log_reader import (
    copy_text, filter_entries, page_count, page_of, read_entries, sort_entries,
)

LINE = "2026-12-06 10:00:0{n},123 {level:<8} app.x: {text}"


def write(folder, name, lines):
    (folder / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def texts(entries):
    return [e.first_line for e in entries]


def test_entries_are_read_oldest_first_across_backups(tmp_path):
    write(tmp_path, "app.log.1", [LINE.format(n=1, level="INFO", text="old")])
    write(tmp_path, "app.log", [LINE.format(n=2, level="INFO", text="new")])
    entries = read_entries(tmp_path)
    assert texts(entries) == ["old", "new"]
    assert entries[0].when == "2026-12-06 10:00:01" and entries[0].level == "INFO"
    assert texts(sort_entries(entries, "date_desc")) == ["new", "old"]
    assert texts(sort_entries(entries, "date_asc")) == ["old", "new"]
    assert texts([entries[0]]) == ["old"]
    assert copy_text(entries).splitlines()[0].endswith("old")      # oldest first


def test_a_message_with_several_lines_is_one_entry_with_its_own_date(tmp_path):
    write(tmp_path, "app.log", [
        LINE.format(n=1, level="ERROR", text="yt-dlp failed (exit 1):"),
        "WARNING: [youtube:tab] HTTP Error 404: Not Found. Retrying (1/1)...",
        "ERROR: [youtube:tab] Unable to download API page",
        LINE.format(n=2, level="INFO", text="after")])
    entries = read_entries(tmp_path)
    assert len(entries) == 2
    error = entries[0]
    assert error.group == "error" and error.when == "2026-12-06 10:00:01"
    assert error.first_line == "yt-dlp failed (exit 1):"
    assert error.message.count("\n") == 2 and "Retrying" in error.message
    assert "Retrying" in error.raw and error.raw.startswith("2026-12-06")


def test_filter_and_sort_by_type(tmp_path):
    kinds = ["INFO", "WARNING", "DEBUG", "ERROR", "CRITICAL"]
    write(tmp_path, "app.log", [LINE.format(n=i, level=k, text=k.lower())
                                for i, k in enumerate(kinds)])
    entries = read_entries(tmp_path)
    assert texts(filter_entries(entries, {"warning"})) == ["warning"]
    assert texts(filter_entries(entries, {"info", "error"})) == [
        "info", "error", "critical"]                   # critical is an error
    assert texts(filter_entries(entries, {"debug"})) == ["debug"]
    assert filter_entries(entries, set()) == []
    top = sort_entries(entries, "type_desc")
    assert texts(top) == ["critical", "error", "warning", "info", "debug"]
    low = sort_entries(entries, "type_asc")
    assert texts(low) == ["debug", "info", "warning", "critical", "error"]


def test_pages(tmp_path):
    write(tmp_path, "app.log", [
        f"2026-12-06 10:00:00,{i:03d} INFO     app.x: m{i}" for i in range(12)])
    entries = sort_entries(read_entries(tmp_path), "date_desc")
    assert page_count(12, 5) == 3 and page_count(0, 5) == 1
    assert texts(page_of(entries, 0, 5)) == ["m11", "m10", "m9", "m8", "m7"]
    assert texts(page_of(entries, 2, 5)) == ["m1", "m0"]
    assert texts(page_of(entries, 9, 5)) == ["m1", "m0"]       # past the end: the last


def test_no_log_file_and_secrets(tmp_path):
    assert read_entries(tmp_path) == []
    write(tmp_path, "app.log", [LINE.format(
        n=1, level="INFO", text="https://www.youtube.com/watch?v=abc&si=SECRET")])
    entries = read_entries(tmp_path)
    assert "SECRET" not in copy_text(entries)          # redacted when copied


def test_long_first_lines_are_cut_for_the_table(tmp_path):
    write(tmp_path, "app.log", [LINE.format(n=1, level="INFO", text="x" * 5000)])
    entry = read_entries(tmp_path)[0]
    assert len(entry.first_line) == 301 and len(entry.message) == 5000


def test_the_signature_changes_with_the_files(tmp_path):
    from app.infra.log_reader import signature
    assert signature(tmp_path) == ()
    write(tmp_path, "app.log", [LINE.format(n=1, level="INFO", text="a")])
    first = signature(tmp_path)
    write(tmp_path, "app.log", [LINE.format(n=1, level="INFO", text="a"),
                                LINE.format(n=2, level="INFO", text="b")])
    assert signature(tmp_path) != first
