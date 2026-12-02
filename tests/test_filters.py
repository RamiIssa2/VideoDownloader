"""Search and filters for the Downloads list."""

from app.core.filters import (COMPLETE, ERROR, PAUSED, RecordFilter,
                              options, status_group)
from app.core.models import DownloadMode
from tests.test_downloads_list import URL
from tests.test_downloads_list import world  # noqa: F401  (the fixture)
from tests.test_queue import LIMITED, go

YOUTUBE = "https://www.youtube.com/watch?v=abc"


def finished(world, name, url=URL, mode=DownloadMode.VIDEO_AUDIO):
    job = world.add("ok", name=name, url=url, mode=mode)
    return world.manager.finish(job()).record


def shows(world, flt, record):
    return flt.shows(record, world.manager)


def test_nothing_is_hidden_without_a_search_or_filter(world):
    record = finished(world, "one")
    flt = RecordFilter()
    assert not flt.is_active and shows(world, flt, record)


def test_the_search_looks_in_the_name_and_the_website_and_ignores_case(world):
    one = finished(world, "Summer Holiday")
    two = finished(world, "other", url=YOUTUBE)
    flt = RecordFilter(text="  summer ")
    assert shows(world, flt, one) and not shows(world, flt, two)
    flt.text = "YOUTUBE"
    assert shows(world, flt, two) and not shows(world, flt, one)


def test_a_group_lets_through_any_of_its_choices_and_groups_all_apply(world):
    video = finished(world, "a", url=YOUTUBE)
    audio = finished(world, "b", url=YOUTUBE, mode=DownloadMode.AUDIO_ONLY)
    other = finished(world, "c", url=URL, mode=DownloadMode.AUDIO_ONLY)
    flt = RecordFilter(types={"audio only"})
    assert [shows(world, flt, r) for r in (video, audio, other)] == [False, True, True]
    flt.sites = {"YouTube"}
    assert [shows(world, flt, r) for r in (video, audio, other)] == [False, True, False]
    flt.types = {"audio only", "video with audio"}
    assert [shows(world, flt, r) for r in (video, audio, other)] == [True, True, False]
    assert flt.groups_on == 2


def test_the_status_filter_uses_the_status_the_row_shows(world):
    done = finished(world, "a")
    assert status_group(done, world.manager) == COMPLETE
    assert status_group(done, world.manager, missing=True) == "File not found"
    flt = RecordFilter(statuses={COMPLETE}, keep_unfinished=False)
    assert shows(world, flt, done)
    flt.statuses = {PAUSED}
    assert not shows(world, flt, done)


def test_unfinished_rows_stay_unless_the_box_is_off(world):
    running = world.add("stop", name="running", url=URL)
    record = world.manager.get(world.manager.active_id)
    flt = RecordFilter(text="no such thing")
    assert shows(world, flt, record)
    flt.keep_unfinished = False
    assert not shows(world, flt, record)
    assert callable(running)


def test_a_row_that_causes_a_warning_is_always_visible(world):
    failed = world.add("stop", name="limited", url=URL)
    go(world, failed, LIMITED)
    record = world.manager.get(world.manager.records[0].id)
    assert status_group(record, world.manager) == ERROR
    world.add("ok", name="waiting", url=URL, later=False)  # the hold affects it
    assert RecordFilter.causes_warning(record, world.manager)
    flt = RecordFilter(text="no such thing", keep_unfinished=False)
    assert shows(world, flt, record)


def test_an_error_without_waiting_downloads_follows_the_box(world):
    failed = world.add("stop", name="limited", url=URL)
    go(world, failed, LIMITED)
    record = world.manager.records[0]
    assert not RecordFilter.causes_warning(record, world.manager)
    flt = RecordFilter(text="no such thing", keep_unfinished=False)
    assert not shows(world, flt, record)


def test_clear_removes_the_search_and_choices_but_not_the_box(world):
    flt = RecordFilter(text="x", sites={"a"}, statuses={"b"}, keep_unfinished=False)
    flt.clear()
    assert not flt.is_active and flt.keep_unfinished is False


def test_the_choices_offered_exist_in_the_list(world):
    finished(world, "a", url=YOUTUBE)
    finished(world, "b", url=URL, mode=DownloadMode.AUDIO_ONLY)
    found = options(world.manager.records, world.manager, set())
    assert "YouTube" in found["sites"] and len(found["sites"]) == 2
    assert found["statuses"] == [COMPLETE]
    assert found["types"] == ["audio only", "video with audio"]
    assert all(isinstance(f, str) for f in found["formats"])
