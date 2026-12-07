"""Recent folders and a default folder for each source."""

from pathlib import Path

from app.infra.settings import Settings


def test_a_new_source_starts_in_the_old_single_folder(tmp_path):
    settings = Settings(tmp_path / "s.json")
    settings.download_folder = tmp_path / "old"
    assert settings.folder_for("youtube") == tmp_path / "old"
    assert settings.default_folder("youtube") is None


def test_last_used_is_kept_for_each_source(tmp_path):
    settings = Settings(tmp_path / "s.json")
    settings.remember_folder("youtube", tmp_path / "a")
    settings.remember_folder("video_link", tmp_path / "b")
    assert settings.folder_for("youtube") == tmp_path / "a"
    assert settings.folder_for("video_link") == tmp_path / "b"


def test_a_default_folder_wins_over_the_last_used_one(tmp_path):
    settings = Settings(tmp_path / "s.json")
    settings.remember_folder("youtube", tmp_path / "a")
    settings.set_default_folder("youtube", str(tmp_path / "fixed"))
    assert settings.folder_for("youtube") == tmp_path / "fixed"
    settings.remember_folder("youtube", tmp_path / "c")        # a later download
    assert settings.folder_for("youtube") == tmp_path / "fixed"
    assert settings.folder_for("video_link") != tmp_path / "fixed"
    settings.set_default_folder("youtube", None)               # back to last used
    assert settings.folder_for("youtube") == tmp_path / "c"


def test_the_five_newest_folders_are_kept_without_repeats(tmp_path):
    settings = Settings(tmp_path / "s.json")
    for name in "abcdefg":
        settings.remember_folder("youtube", tmp_path / name)
    settings.add_recent_folder(tmp_path / "E")        # same as e, other letter case
    recent = settings.recent_folders
    assert len(recent) == 5 and recent[0] == str(tmp_path / "E")
    assert [Path(r).name.lower() for r in recent] == ["e", "g", "f", "d", "c"]


def test_missing_folders_are_left_out_of_the_dropdowns(tmp_path):
    settings = Settings(tmp_path / "s.json")
    (tmp_path / "here").mkdir()
    settings.remember_folder("youtube", tmp_path / "gone")
    settings.remember_folder("youtube", tmp_path / "here")
    assert settings.existing_recent_folders() == [str(tmp_path / "here")]


def test_the_folder_key_changes_when_the_start_folder_does(tmp_path):
    settings = Settings(tmp_path / "s.json")
    first = settings.folder_key("youtube")
    settings.remember_folder("youtube", tmp_path / "a")
    second = settings.folder_key("youtube")
    settings.set_default_folder("youtube", str(tmp_path / "d"))
    assert len({first, second, settings.folder_key("youtube")}) == 3


def test_reset_forgets_the_folders(tmp_path):
    settings = Settings(tmp_path / "s.json")
    settings.remember_folder("youtube", tmp_path / "a")
    settings.set_default_folder("youtube", str(tmp_path / "d"))
    settings.reset()
    assert settings.recent_folders == [] and settings.default_folder("youtube") is None
    assert settings.last_folder("youtube") is None


def test_a_folder_has_one_spelling(tmp_path):
    settings = Settings(tmp_path / "s.json")
    chosen = (tmp_path / "x" / "y").as_posix()            # as a folder dialog gives it
    settings.add_recent_folder(Path(chosen))
    settings.set_default_folder("youtube", chosen)
    assert settings.default_folder("youtube") == str(Path(chosen))
    settings.add_recent_folder(Path(chosen))              # again: no second item
    assert settings.recent_folders == [str(Path(chosen))]
